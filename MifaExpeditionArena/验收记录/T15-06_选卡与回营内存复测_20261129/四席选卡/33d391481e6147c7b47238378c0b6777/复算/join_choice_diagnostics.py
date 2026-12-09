"""Join actual seat-local menu stalls to native callback, window, GC, resource and thread evidence."""
import argparse
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
import csv
import json
from pathlib import Path
import re

FIELDS=re.compile(r'\b(\w+)=([^\s]+)')
def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))
def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))
def subseq(rows,start,end,key):
    return [r for r in rows if start<=r[key]<=end]
def overlap(a,b,c,d):
    return max(0.,min(b,d)-max(a,c))
def timed_markers(path,run,seat):
    out={'callbacks':[],'gc':[],'native_dimensions':[],'measured_phases':set()}
    with path.open(encoding='utf-8-sig',errors='replace') as f:
        for line in f:
            if not any(s in line for s in ('event=FRAME_PROFILE ','[MIFA_CHOICE_GC]','action=native_dimensions ')):continue
            fields=dict(FIELDS.findall(line))
            if fields.get('run')!=run:continue
            if 'client' in fields and fields['client']!=seat:raise ValueError('foreign seat in native log')
            if 'event=FRAME_PROFILE ' in line:
                if fields['phase'] not in ('choice_graphics','choice_display_study'):continue
                out['measured_phases'].add(fields['phase'])
                entry={'start':int(fields['start_ns'])/1e9,'stop':int(fields['stop_ns'])/1e9,
                       'tick':fields['sample_tick'],'callback':fields['callback'],'spans': []}
                raw=fields.get('spans','')
                if raw.startswith('run='):raw=''
                parts=raw.split(',') if raw else []
                for label,delay_ns,duration_ns in zip(parts[::3],parts[1::3],parts[2::3]):
                    entry['spans'].append((label,int(delay_ns)/1e9,int(duration_ns)/1e9))
                out['callbacks'].append(entry)
            elif '[MIFA_CHOICE_GC]' in line:
                out['gc'].append({k:int(fields[n])/1e9 for k,n in [('start','begin_ns'),('gc_end','gc_end_ns'),('stop','end_ns')]})
            elif 'action=native_dimensions ' in line:
                out['native_dimensions'].append(dict(qpc=int(fields['counter_ns'])/1e9,tick=fields['tick'],**{
                    k:fields.get(k) for k in ('screen_w','screen_h','engine_initial_w','engine_initial_h','ui_w','ui_h')}))
    return out
def window_samples(path,start,end):
    if not path.exists():return None
    windows=read_csv(path)
    times=[float(w['qpc_s']) for w in windows]
    a=max(0,bisect_right(times,start)-1);b=min(len(windows),bisect_left(times,end)+1)
    return [{k:r[k] for k in ('qpc_s','client_w','client_h','foreground','minimized','window_observed')} for r in windows[a:b]]
def callback_overlap(log,start,end):
    result=[]
    for r in log:
        shared=overlap(start,end,r['start'],r['stop'])
        if shared<=0:continue
        spans=[]
        for name,offset,duration in r['spans']:
            cross=overlap(start,end,r['start']+offset,r['start']+offset+duration)
            if cross>0:
                spans.append([name,round(duration*1000,4),round(cross*1000,4)])
        result.append({'callback':r['callback'],'tick':r['tick'],'start':r['start'],'stop':r['stop'],
                       'whole_callback_ms':round((r['stop']-r['start'])*1000,4),'overlap_ms':round(shared*1000,4),
                       'subsections_with_overlap':spans})
    return result
def select_resources(d3d,rows,pid,seat,start,end):
    if not d3d:return None
    if str(pid) not in d3d['pids'] or str(d3d['pids'][str(pid)])!=seat:
        raise ValueError('D3D PID/seat binding mismatch')
    first,last=d3d['start_qpc_s'],d3d['end_qpc_s']
    result={'capture_qpc':[first,last],'stop_reason':d3d.get('stop_reason'),
            'errors_or_loss':bool(d3d.get('events_lost') or d3d.get('buffers_lost')),
            'seat_first_and_last_observed':d3d.get('first_last_event_qpc_by_pid',{}).get(str(pid)),
            'instrument_observed_intersection_ms':round(overlap(start,end,first,last)*1000,3),'periods':{}}
    for name,left,right in [('before_100ms',start-.100,start),('long_frame',start,end),('after_100ms',end,end+.100)]:
        matches=[r for r in rows if int(r['pid'])==pid and left<=float(r['qpc_s'])<right]
        by_type=Counter(r['task'] for r in matches)
        by_shape=Counter((r['width'],r['height'],r['format']) for r in matches if r['width'] and r['height'])
        result['periods'][name]={'selected_events':len(matches),'task':dict(by_type),
            'top_shapes':[[*v,n] for v,n in by_shape.most_common(12)],'threads':dict(Counter(r['tid'] for r in matches)),
            'records_with_stack':sum(bool(r['source_stack']) for r in matches)}
    return result
def build(args):
    run=args.room.name
    perf=args.room/'performance'
    meta=read_json(perf/'seat_processes.json')
    assert meta['run']==run and meta['players']==4
    frame=read_json(args.analysis/'choice_frames.json')
    assert frame['run']==run and frame['source']=='frameview'
    peaks=[r for r in read_csv(args.analysis/'slow_choice_presents.csv') if float(r['ms'])>250]
    logs={seat:timed_markers(args.room/info['log'],run,seat) for seat,info in meta['seats'].items()}
    d3d=read_json(args.resources/'receipt.json') if args.resources else None
    if d3d and d3d['run']!=run:raise ValueError('D3D run mismatch')
    resources=read_csv(args.resources/'events.csv') if d3d else []
    cpu=read_json(args.cpu) if args.cpu else {}
    identities=read_csv(args.identities) if args.identities else []
    dims=read_csv(args.surfaces) if args.surfaces else []
    hertz=read_json(perf/'frame_capture.json')['clock_start']['frequency_hz']
    report={'run':run,'native_callback_count_by_seat':{s:len(r['callbacks']) for s,r in logs.items()},
            'probe_phases_by_seat':{s:sorted(r['measured_phases']) for s,r in logs.items()},
            'native_slow_gc_reports_by_seat':{s:len(r['gc']) for s,r in logs.items()},'peaks':[]}
    for p in peaks:
        seat,tick=p['seat'],p['tick']
        info=meta['seats'][seat]
        pid=info['pid']
        a,b=float(p['from_qpc']),float(p['to_qpc'])
        points=logs[seat]
        callbacks=callback_overlap(points['callbacks'],a,b)
        gc=[{**r,'overlap_ms':round(1000*overlap(a,b,r['start'],r['stop']),4)} for r in points['gc'] if overlap(a,b,r['start'],r['stop'])>0]
        thread_result=None
        if cpu:
            match=next((row for row in cpu['menu_peaks_at_least_250ms'] if str(row['pid'])==str(pid)
                        and row['choice_tick']==tick and abs(float(row['begin_qpc_s'])-a)<.001),None)
            if match:
                thread_result=[]
                for hit in match['most_cpu_threads'][:4]:
                    candidates=[r for r in identities if r['pid']==str(pid) and r['tid']==str(hit['tid']) and float(r['first_qpc'])<=b]
                    name=max(candidates,key=lambda r:float(r['first_qpc']),default=None)
                    thread_result.append(dict(tid=hit['tid'],outer_cpu_ms=hit['cpu_ms'],
                        identity=None if not name else {k:name[k] for k in ('description_status','description','win32_query','win32_start_module','win32_start_rva','win32_mapping')},
                        creation_ids_seen=len(candidates)))
        native=[r for r in points['native_dimensions'] if r['tick']==tick and r['qpc']<=b]
        chain=int(frame['seats'][seat]['swapchain'],16)
        history=[r for r in dims if int(r['pid'])==pid and r['swap_chain'] and int(r['swap_chain'],16)==chain and int(r['qpc'])/hertz<=b]
        report['peaks'].append(dict(seat=seat,pid=pid,tick=tick,ms=float(p['ms']),from_qpc=a,to_qpc=b,
            world_open_to_start_ms=p['start_after_open_ms'],layout_to_start_ms=p['start_after_layout_ms'],
            callbacks=callbacks,native_slow_gc=gc,window=window_samples(perf/('P'+seat)/'process.csv',a,b),
            game_dimension_at_this_menu=native,latest_native_dxgi_dimensions=history[-1] if history else None,
            d3d_events=select_resources(d3d,resources,pid,seat,a,b),busiest_threads=thread_result))
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('room','analysis','output'):parser.add_argument(name,type=Path)
    for name in ('resources','cpu','identities','surfaces'):parser.add_argument('--'+name,type=Path)
    args=parser.parse_args()
    report=build(args)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('verified',report['run'],'peaks',len(report['peaks']),'callbacks',report['native_callback_count_by_seat'])

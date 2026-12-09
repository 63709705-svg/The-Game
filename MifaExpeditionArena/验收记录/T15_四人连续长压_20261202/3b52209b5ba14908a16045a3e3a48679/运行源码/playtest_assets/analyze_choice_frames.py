"""Compare native choice lifecycle and original FrameView intervals in complete natural expeditions."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re

from summarize_present import percentile

FIELDS = re.compile(r'\b(\w+)=([^\s]+)')
PROBES = (('rebuild_begin','rebuild_end'),('layout_begin','layout_end'),('probe_begin','touch_begin'),
          ('touch_begin','touch_end'),('request_begin','request_end'),('prepare_begin','prepare_end'),
          ('image_begin','image_end'))
def load_seat(path,run,seat):
    opened=None
    result=[]
    streams=defaultdict(list)
    offers=[]
    for line in path.open(encoding='utf-8-sig',errors='replace'):
        if ' event=CHOICE_OFFER ' in line or ' event=CHOICE_APPLIED ' in line:
            f=dict(FIELDS.findall(line))
            if f.get('player')==str(seat):
                offers.append([f['tick'],f.get('batch'),f.get('kind'),f.get('options'),f.get('option')])
        if not (' event=NATURAL_MARK ' in line or ' event=NATURAL_CARD_TRACE ' in line or
                ' event=NATURAL_CARD_PULSE ' in line): continue
        f=dict(FIELDS.findall(line))
        if f['run']!=run or int(f['client'])!=int(seat): raise ValueError('foreign event')
        t=int(f['counter_ns'])/1e9
        tick=int(f['tick'])
        if f.get('source_event')=='CHOICE_WORLD':
            if f['paused']=='1':
                if opened: raise ValueError('duplicate open')
                opened=(tick,t)
            elif opened:
                if opened[0]!=tick: raise ValueError('combat clock advanced while frozen')
                result.append((tick,opened[1],t));opened=None
        if f['event'] in ('NATURAL_CARD_TRACE','NATURAL_CARD_PULSE'):
            streams[tick].append((t,f.get('action','pulse'),f))
    return result,streams,offers

def stats(windows):
    ms=sorted(v for w in windows for v in w['values'])
    elapsed=sum(w['end']-w['begin'] for w in windows)
    coverage=[sum(w['values'])/(10*(w['end']-w['begin'])) for w in windows if w['end']>w['begin']]
    return dict(menus=len(windows),menus_with_frames=sum(bool(w['values']) for w in windows),
                min_menu_coverage_pct=round(min(coverage,default=0),3),seconds=round(elapsed,4),frames=len(ms),
                coverage_pct=round(sum(ms)/(10*elapsed),4) if elapsed else None,
                p95_ms=percentile(ms,.95) if ms else None,p99_ms=percentile(ms,.99) if ms else None,
                max_ms=max(ms,default=None),
                over50=sum(x>50 for x in ms),over200=sum(x>200 for x in ms),
                over100=sum(x>100 for x in ms),over250=sum(x>250 for x in ms),
                over500=sum(x>500 for x in ms),over1000=sum(x>1000 for x in ms),
                menus_over50=sum(max(w['values'],default=0)>50 for w in windows),
                menus_over200=sum(max(w['values'],default=0)>200 for w in windows))

def probe_spans(traces):
    output=[]
    for first,last in PROBES:
        left=None
        for t,k,f in traces:
            if k==first: left=t
            elif k==last and left is not None:
                output.append([first.split('_')[0],left,t])
                left=None
    return output

def exposed_window(frames, times, start, end):
    # A submit ending just outside the menu can contain its final visible milliseconds.
    first=bisect_left(times,start)
    last=bisect_right(times,end)+1
    covered=0
    edge=start
    values=[]
    for timestamp,duration in frames[first:last]:
        left=max(start,timestamp-duration/1000)
        right=min(end,timestamp)
        if right<=left:
            continue
        covered+=max(0,right-max(edge,left))
        edge=max(edge,right)
        values.append(duration)
    return covered, max(values,default=0)

def dxgi_frames(room,destination,hz,seats):
    from dxgi_events import qpc_events
    performance=room/'performance'
    trace=json.loads((performance/'seat-present.json').read_text(encoding='utf-8'))
    if trace['run']!=room.name or set(trace['pids'])!=set(seats):
        raise ValueError('Trace does not belong to these renderers')
    if trace['events_lost'] or trace['log_buffers_lost']:
        raise ValueError('DXGI trace lost events; inter-event gaps cannot stand for frame times')
    pending={}
    calls=defaultdict(list)
    skipped=Counter()
    for t,pid,thread,kind,props in qpc_events(performance/'seat-present.etl'):
        if pid not in seats: raise ValueError('Unrelated PID')
        key=pid,thread,kind if kind in (42,55) else kind-1
        if kind in (42,55):
            if key in pending: raise ValueError('Unpaired DXGI entry inside trace')
            pending[key]=t,int(props['pIDXGISwapChain'],16),props['Flags']
        elif key in pending:
            begin,chain,flags=pending.pop(key)
            if flags&1: skipped['present_test']+=1
            elif int(props['Result'],0)!=0: skipped['unsuccessful_result']+=1
            else: calls[pid,chain].append((begin,t,thread))
        else: skipped['trace_start_without_call']+=1
    skipped['trace_end_without_return']=len(pending)
    path=destination/'dxgi_frames.csv'
    matches=defaultdict(list)
    sdk_path=performance/'present.csv'
    if sdk_path.is_file():
        with sdk_path.open(encoding='utf-8-sig') as f:
            for row in csv.DictReader(f):
                matches[int(row['ProcessId']),int(row['SwapChainAddress'],16)].append((int(row['QpcTime']),float(row['MsBetweenPresents'])))
    quality=defaultdict(lambda:Counter())
    with path.open('w',encoding='utf-8',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['ProcessId','SwapChainAddress','QpcTime','MsBetweenPresents','PreviousPresentCallMs','OutsidePreviousCallMs','PreviousThreadId','ThreadId','MatchedSDKMs','SDKEndResidualUs'])
        for (pid,chain),group in calls.items():
            group.sort()
            sdk=sorted(matches[pid,chain])
            qpcs=[t for t,_ in sdk]
            for (prev,returned,prior_thread),(current,_,thread) in zip(group,group[1:]):
                elapsed=(current-prev)*1000/hz
                inside=(returned-prev)*1000/hz
                j=bisect_left(qpcs,current)
                candidate=min(sdk[max(0,j-1):j+1],key=lambda r:abs(r[0]-current),default=None)
                residual=(current-candidate[0])*1e6/hz if candidate else None
                matched=candidate[1] if residual is not None and abs(residual)<=10 else None
                if matched is not None:
                    quality[pid]['qpc_matches_to_10us']+=1
                    if abs(elapsed-matched)<=.01: quality[pid]['same_interval_to_10us']+=1
                quality[pid]['dxgi_intervals']+=1
                writer.writerow([pid,hex(chain),current,round(elapsed,5),round(inside,5),round(elapsed-inside,5),prior_thread,thread,matched,residual if matched is not None else None])
    (destination/'dxgi_capture_quality.json').write_text(json.dumps({'capture':trace,'skipped':skipped,'qpc_matches_by_pid':quality},indent=2),encoding='utf-8')
    return path

def analyze(room,destination,source="frameview"):
    dest=Path(destination)
    dest.mkdir(parents=True,exist_ok=True)
    performance=room/'performance'
    mp=json.loads((performance/'seat_processes.json').read_text(encoding='utf-8'))
    capture=json.loads((performance/'frame_capture.json').read_text(encoding='utf-8'))
    hs=capture['clock_start']['frequency_hz']
    raw=defaultdict(lambda:defaultdict(list))
    display={}
    if source=='dxgi':
        present_file=dxgi_frames(room,dest,hs,{v['pid'] for v in mp['seats'].values()})
    else:
        present_file=performance/('presentmon.csv' if source=='presentmon' else 'present.csv')
    with present_file.open(encoding='utf-8-sig') as f:
        rows=csv.DictReader(f)
        cols={k.lower():k for k in rows.fieldnames}
        qpc=cols.get('qpctime') or cols.get('cpustartqpc')
        if not qpc: raise ValueError('Cannot align this collector to QPC: '+str(rows.fieldnames))
        for row in rows:
            pid,chain=int(row[cols['processid']]),row[cols['swapchainaddress']]
            t,ms=int(row[qpc])/hs,float(row[cols['msbetweenpresents']])
            raw[pid][chain].append((t,ms))
            if ms>50 and 'msbetweendisplaychange' in cols:
                display[pid,chain,t]=row[cols['msbetweendisplaychange']]
    streams={}
    for seat,entry in sorted(mp['seats'].items()):
        menus,stamps,offers=load_seat(room/entry['log'],room.name,seat)
        if not menus: raise ValueError('no menus in '+seat)
        a,b=menus[0][1],menus[-1][2];choices=raw[entry['pid']]
        main=max(choices,key=lambda key:sum(a<=t<=b for t,_ in choices[key]))
        frames=sorted(choices[main])
        streams[seat]={'menus':menus,'stamps':stamps,'offers':offers,'pid':entry['pid'],'chain':main,'frames':frames,'times':[t for t,_ in frames]}
    summary={'run':room.name,'source':source,'input':present_file.name,'seats':{},'pooled':None}
    records=[];longs=[];calls=[];all_windows=[]
    for seat,s in streams.items():
        data=[]
        exposed=[]
        span_totals=defaultdict(list)
        for tick,a,b in s['menus']:
            spans=probe_spans(s['stamps'][tick])
            trace=s['stamps'][tick]
            for k,left,right in spans:
                span_totals[k].append(1000*(right-left))
                calls.append([seat,tick,k,left,right,round((right-left)*1000,6)])
            last=bisect_right(s['times'],b);first=bisect_left(s['times'],a)
            frames=[(t,v) for t,v in s['frames'][first:last] if v>0 and a<=t-v/1000]
            values=[v for _,v in frames]
            w={'begin':a,'end':b,'values':values}
            item=stats([w])
            data.append(w)
            covered,cross_peak=exposed_window(s['frames'],s['times'],a,b)
            exposed.append((b-a,covered,cross_peak))
            seq='|'.join(str(x[3]) for x in s['offers'] if int(x[0])==tick and x[3])
            picked='|'.join(str(x[4]) for x in s['offers'] if int(x[0])==tick and x[4])
            records.append([seat,tick,seq,picked,a,b,*[item[k] for k in ('seconds','frames','coverage_pct','max_ms','over50','over100','over200','over250','over500','over1000')],round(100*covered/(b-a),3),cross_peak])
            for t,v in frames:
                if v<=50:continue
                left=t-v/1000
                before=[(ct,n) for ct,n,_ in trace if ct<=left]
                inside=[(ct,n) for ct,n,_ in trace if left<ct<t]
                after=[(ct,n) for ct,n,_ in trace if ct>=t]
                touches=[ct for ct,n,_ in trace if n=='touch_begin']
                builds=[ct for ct,n,_ in trace if n=='layout_end' and ct<=t]
                calls_ms=sum(1000*max(0,min(t,j)-max(left,i)) for k,i,j in spans if k=='touch')
                other={o:bisect_right(peer['times'],t)-bisect_left(peer['times'],left) for o,peer in streams.items() if o!=seat}
                longs.append([seat,tick,left,t,v,round(1000*(left-a),3),round(1000*(t-a),3),
                              round(1000*(left-builds[0]),3) if builds else '',
                              round(1000*(touches[0]-left),3) if touches else '',round(calls_ms,3),
                              before[-1][1] if before else '',','.join(n for _,n in inside),
                              after[0][1] if after else '',json.dumps(other),display.get((s['pid'],s['chain'],t),'')])
        all_windows+=data
        summary['seats'][seat]={**stats(data),'pid':s['pid'],'swapchain':s['chain'],
            'menu_with_edge_frames_coverage_pct':round(100*sum(w[1] for w in exposed)/sum(w[0] for w in exposed),3),
            'menus_with_edge_frames_nearly_complete':sum(w[1]>=w[0]*.999 for w in exposed),
            'max_ms_including_crossing_edges':max(w[2] for w in exposed),
            'offer_and_selection_hash':hashlib.sha256(json.dumps(s['offers'],separators=(',',':')).encode()).hexdigest(),
            'api_span_ms':{k:{'calls':len(v),'max':round(max(v),4),'p95':percentile(sorted(v),.95)} for k,v in span_totals.items()}}
        before=[e for e in s['stamps'][0] if e[0]<s['menus'][0][1]]
        jobs=[(k,a,b) for k,a,b in probe_spans(before) if k=='prepare']
        if jobs:
            a,b=jobs[0][1],jobs[-1][2]
            actual=[v for t,v in s['frames'] if v>0 and a<=t-v/1000<=t<=b]
            durations=sorted((y-x)*1000 for _,x,y in jobs)
            summary['seats'][seat]['camp_preparation']={
                **stats([{'begin':a,'end':b,'values':actual}]),
                'steps':len(jobs),'step_p95_ms':percentile(durations,.95),
                'step_max_ms':round(max(durations),4),
                'icons_bound':[f['icon'] for _,act,f in before if act=='image_end']}
            calls.extend([seat,0,k,start,end,round((end-start)*1000,6)] for k,start,end in probe_spans(before))
    summary['pooled']=stats(all_windows)
    for name,headers,rows in (
        ('choice_windows.csv','seat tick offers choices open_qpc close_qpc window_s frames coverage_pct max_ms over50 over100 over200 over250 over500 over1000 edge_coverage_pct peak_including_edges',records),
        ('slow_choice_presents.csv','seat tick from_qpc to_qpc ms start_after_open_ms end_after_open_ms start_after_layout_ms click_after_start_ms inside_touch_ms last_before game_events_during first_after peer_presents ms_between_display_change',longs),
        ('native_calls.csv','seat tick section begin_qpc end_qpc elapsed_ms',calls)):
        with (dest/name).open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.writer(f);writer.writerow(headers.split());writer.writerows(rows)
    (dest/'choice_frames.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('room',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--source',choices=('frameview','presentmon','dxgi'),default='frameview')
    a=p.parse_args()
    print(json.dumps(analyze(a.room,a.output,a.source)['pooled'],ensure_ascii=False))


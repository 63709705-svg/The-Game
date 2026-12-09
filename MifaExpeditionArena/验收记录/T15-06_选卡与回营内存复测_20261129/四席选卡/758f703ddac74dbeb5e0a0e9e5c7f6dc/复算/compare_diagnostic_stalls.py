"""Compare actual long submissions in camp, active battle and menus in one diagnostic process group."""
import argparse
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
import csv,json,re,struct
from pathlib import Path
ROW=struct.Struct('<dIIQQIHH')
FIELDS=re.compile(r'\b(\w+)=([^\s]+)')
def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def get(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def mapper(room,fv):
    m=get(room/'performance/seat_processes.json')
    assert m['run']==room.name and m['players']==4
    result={}
    for seat,entry in m['seats'].items():
        pid=entry['pid'];chain=int(fv['seats'][seat]['swapchain'],16)
        start=end=None
        for line in (room/entry['log']).open(encoding='utf-8-sig',errors='replace'):
            if 'event=NATURAL_MARK ' not in line:continue
            a=dict(FIELDS.findall(line))
            if a['source_event']=='TRAINING_PHASE' and a.get('phase')=='battle':start=int(a['counter_ns'])/1e9
            if a['source_event']=='TRAINING_LOCK':end=int(a['counter_ns'])/1e9
        assert start and end
        result[pid,chain]=(seat,start,end)
    return result
def qualified(a,b,start,end,windows):
    if b<start:return 'camp',None
    if a>end:return 'result',None
    if a<start or b>end:return 'battle_boundary',None
    for w in windows:
        l,h=float(w['open_qpc']),float(w['close_qpc'])
        if l<=a and b<=h:return 'choice',w['tick']
        if a<h and l<b:return 'choice_boundary',w['tick']
    return 'battle',None
def analyze(room,results,cpufolder,dest):
    capture=get(room/'performance/frame_capture.json')
    hz=capture['clock_start']['frequency_hz']
    summaries=get(results/'FrameView/choice_frames.json')
    assert summaries['run']==room.name
    mapping=mapper(room,summaries)
    menus=defaultdict(list)
    for w in read(results/'FrameView/choice_windows.csv'):menus[w['seat']].append(w)
    sdk=defaultdict(list); dx=defaultdict(list)
    for r in read(room/'performance/present.csv'):
        k=int(r['ProcessId']),int(r['SwapChainAddress'],16)
        if k in mapping and float(r['MsBetweenPresents'])>250:
            t=int(r['QpcTime'])/hz;ms=float(r['MsBetweenPresents'])
            sdk[k].append((t,ms))
    for r in read(results/'DXGI/dxgi_frames.csv'):
        k=int(r['ProcessId']),int(r['SwapChainAddress'],16)
        if k in mapping:
            t=int(r['QpcTime'])/hz;ms=float(r['MsBetweenPresents'])
            dx[k].append((t,ms,int(r['ThreadId'])))
    peaks=[]
    for k,(seat,start,end) in mapping.items():
        table=sorted(dx[k]);times=[x[0] for x in table];consumed=set()
        for t,ms in sorted(sdk[k]):
            j=bisect_left(times,t);choices=table[max(0,j-1):j+1]
            nearest=min(choices,key=lambda v:abs(v[0]-t),default=None)
            a=t-ms/1000
            source,match,tid=None,None,None
            if nearest and abs(nearest[0]-t)<=.00008:
                match=nearest[1];tid=nearest[2];consumed.add(nearest[0])
                source='sdk_and_dxgi' if abs(match-ms)<=.1 else 'sdk_duration_differs'
            else:source='sdk_no_matching_dxgi_end'
            zone,tick=qualified(a,t,start,end,menus[seat])
            peaks.append(dict(seat=seat,pid=k[0],source=source,zone=zone,tick=tick,start=a,end=t,ms=ms,dxgi_ms=match,
                end_since_battle_s=round(t-start,5),present_tid=tid,
                dxgi_intervals_ending_inside=max(0,bisect_right(times,t-.00008)-bisect_right(times,a+.00008))))
        for t,ms,tid in table:
            if ms<=250 or t in consumed:continue
            a=t-ms/1000
            zone,tick=qualified(a,t,start,end,menus[seat])
            peaks.append(dict(seat=seat,pid=k[0],source='dxgi_no_sdk_long_interval',zone=zone,tick=tick,
                start=a,end=t,ms=ms,dxgi_ms=ms,end_since_battle_s=round(t-start,5),present_tid=tid))
    proc=defaultdict(list)
    for r in read(cpufolder/'cpu.csv'):proc[int(r['pid'])].append(r)
    labels=defaultdict(list)
    identity_file=cpufolder/'thread-identities.csv'
    for r in (read(identity_file) if identity_file.is_file() else []):labels[int(r['pid']),int(r['tid'])].append(r)
    wanted=defaultdict(set)
    spans=defaultdict(list)
    for i,r in enumerate(peaks):
        tab=proc[r['pid']];times=[float(v['qpc_s']) for v in tab]
        left=bisect_right(times,r['start'])-1;right=bisect_left(times,r['end'])
        if left<0 or right>=len(tab) or right<=left:continue
        a,b=tab[left],tab[right];lo,hi=times[left],times[right]
        r.update(outer_qpc=[lo,hi],proc_kernel_ms=(int(b['kernel_100ns'])-int(a['kernel_100ns']))/1e4,
                 proc_user_ms=(int(b['user_100ns'])-int(a['user_100ns']))/1e4,
                 hard_fault_delta=int(b['hard_faults_cumulative'])-int(a['hard_faults_cumulative']))
        wanted[r['pid']].update([lo,hi]);spans[r['pid']].append((i,lo,hi))
    endpoints=defaultdict(dict);previous={};high=Counter();high_in=Counter()
    with (cpufolder/'threads.bin').open('rb') as f:
        for chunk in iter(lambda:f.read(ROW.size*8192),b''):
            for t,pid,tid,k,u,sw,state,why in ROW.iter_unpack(chunk):
                if pid not in spans:continue
                now=round(t,7);key=pid,tid
                if now in wanted[pid]:endpoints[pid,now][tid]=(k,u)
                prior=previous.get(key)
                if prior and now-prior[0]<.4 and (k+u-prior[1]-prior[2])/1e4>=125:
                    high[key]+=1
                    for i,lo,hi in spans[pid]:
                        if lo<now<=hi:high_in[i,tid]+=1
                previous[key]=(now,k,u)
    for i,r in enumerate(peaks):
        if 'outer_qpc' not in r:continue
        pid=r['pid'];lo,hi=r['outer_qpc'];a,b=endpoints[pid,lo],endpoints[pid,hi]
        threads=[]
        for tid in a.keys() & b.keys():
            k=(b[tid][0]-a[tid][0])/1e4;u=(b[tid][1]-a[tid][1])/1e4
            if k+u<=0:continue
            ids=[q for q in labels[pid,tid] if float(q['first_qpc'])<=hi]
            label=max(ids,key=lambda q:float(q['first_qpc']),default={})
            threads.append(dict(tid=tid,cpu_ms=k+u,kernel_ms=k,user_ms=u,is_present=r['present_tid']==tid,
                description=label.get('description'),entry_module=label.get('win32_start_module'),
                entry_module_rva=label.get('win32_start_rva'),lookup_status=label.get('win32_query'),
                high_bins_in_outer=high_in[i,tid],high_bins_elsewhere=high[pid,tid]-high_in[i,tid]))
        threads.sort(key=lambda x:-x['cpu_ms'])
        r['top_threads']=threads[:4]
        r['present_thread_rank']=next((n+1 for n,t in enumerate(threads) if t['is_present']),None)
    d3d=room/'performance/choice_d3d11'
    if (d3d/'receipt.json').exists() and (d3d/'events.csv').exists():
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        from join_choice_diagnostics import select_resources
        obs=get(d3d/'receipt.json');events=read(d3d/'events.csv')
        if obs['run']!=room.name:raise ValueError('D3D source is from a different run')
        for r in peaks:r['resources']=select_resources(obs,events,r['pid'],r['seat'],r['start'],r['end'])
    gc=[]
    metadata=get(room/'performance/seat_processes.json')
    for seat,owner in metadata['seats'].items():
        for line in (room/owner['log']).open(encoding='utf-8-sig',errors='replace'):
            if '[MIFA_CHOICE_GC]' not in line:continue
            f=dict(FIELDS.findall(line))
            if f['run']!=room.name:raise ValueError('foreign GC cutoff')
            a=int(f['begin_ns'])/1e9;g=int(f['gc_end_ns'])/1e9;b=int(f['end_ns'])/1e9
            gc.append(dict(seat=seat,begin_qpc=a,collect_finished_qpc=g,end_qpc=b,collect_ms=round((g-a)*1e3,5),
                           write_ms=round((b-g)*1e3,5),whole_ms=round((b-a)*1e3,5),lua_heap_KiB=float(f['lua_kib'])))
    for r in peaks:
        r['overlapping_slow_lua_gc']=[]
        for g in gc:
            overlap=max(0,min(g['end_qpc'],r['end'])-max(g['begin_qpc'],r['start']))
            if overlap:r['overlapping_slow_lua_gc'].append(dict(gc_seat=g['seat'],ms=round(overlap*1000,4)))
    dest.write_text(json.dumps({'run':room.name,'threshold_ms':250,'native_slow_gc':gc,'events':sorted(peaks,key=lambda x:x['end'])},ensure_ascii=False,indent=2),encoding='utf-8')
    print('events',len(peaks),Counter((r['zone'],r['source']) for r in peaks))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('room','results','cpufolder','dest'):p.add_argument(name,type=Path)
    args=p.parse_args();analyze(args.room,args.results,args.cpufolder,args.dest)

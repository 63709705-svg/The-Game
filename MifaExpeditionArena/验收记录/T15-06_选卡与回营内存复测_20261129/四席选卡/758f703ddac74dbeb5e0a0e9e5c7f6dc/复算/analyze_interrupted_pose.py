"""Separate the shared four-seat prefix from a seat's persistent loss of Lua ticks and presents."""
from collections import Counter,defaultdict
import csv,datetime,json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from analyze_pose import native,read_csv,write_csv,FIELDS

def readj(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def audit(room,out):
    out.mkdir(parents=True,exist_ok=True)
    seats=readj(room/'performance/seat_processes.json')['seats']
    hz=readj(room/'performance/frame_capture.json')['clock_start']['frequency_hz']
    windows={};last={};gcs={};sdk_slow=[];all_native=[]
    for s,t in seats.items():
        f=room/t['log'];windows[s]=native(f,room.name,int(s))
        all_native.extend(windows[s]);marks=[];population=[];gc=[];slow=[];end=[]
        with f.open(encoding='utf-8-sig',errors='replace') as stream:
            for line in stream:
                if room.name not in line:continue
                kv=dict(FIELDS.findall(line))
                if 'counter_ns' in kv and 'event' in kv:marks.append(kv)
                if kv.get('event')=='NATURAL_POP':population.append(kv)
                if kv.get('event')=='NATURAL_END':end.append(kv)
                if '[MIFA_POSE_GC_COVER]' in line:gc.append(kv)
                if '[MIFA_CHOICE_GC]' in line:slow.append(kv)
        assert gc and all(int(x['stream_open'])==1 for x in gc)
        sdk_slow.extend(dict(seat=s,**v) for v in slow)
        gcs[s]=dict(last_count=int(gc[-1]['seen']),last_qpc_ns=int(gc[-1]['counter_ns']),slow_count=len(slow))
        first_three=next((r for r in population if int(r['online'])==3),None)
        last[s]=dict(last_project_marker=marks[-1],last_population=population[-1],first_three_online=first_three,
                       local_nat_end=end,project_log_bytes=f.stat().st_size)
    groups=defaultdict(list)
    for r in all_native:groups[(r['sequence'],r['tick'],r['arm'])].append(r)
    qualified=[{'sequence':k[0],'tick':k[1],'arm':k[2],'seats':len(g)} for k,g in groups.items() if len(g)==4]
    write_csv(out/'pose_observed_by_seat.csv',all_native)
    p3_last_ns=int(last['3']['last_project_marker']['counter_ns'])
    assert last['3']['last_project_marker']['event']=='NATURAL_POP'
    streams={}
    for src,file,stats in [('dxgi',room/'DXGI/dxgi_frames.csv',room/'DXGI/choice_frames.json'),('frameview',room/'performance/present.csv',room/'FrameView/choice_frames.json')]:
        if src=='dxgi' and not stats.is_file():
            streams[src]={'partial_trace':'performance/p3-stall/未收尾DXGI与四端呈现.json'}
            continue
        info=readj(stats);pids={v['pid']:s for s,v in seats.items()}
        bins=defaultdict(list)
        for r in read_csv(file):
            pid=int(r['ProcessId'])
            if pid not in pids:continue
            s=pids[pid]
            if int(r['SwapChainAddress'],16)!=int(info['seats'][s]['swapchain'],16):continue
            bins[s].append((int(r['QpcTime'])*1_000_000_000//hz, r.get('ThreadId')))
        streams[src]={}
        for s,rr in bins.items():
            rr.sort();q=rr[-1][0]
            streams[src][s]=dict(count=len(rr),first_ns=rr[0][0],last_ns=q,after_last_p3_game_marker=sum(t>p3_last_ns for t,i in rr),
                            render_threads=dict(Counter(i for t,i in rr if i)),last_from_p3_final_tick_ms=(q-p3_last_ns)/1e6)
    receipt=dict(room=room.name,valid_four_seat_batches=qualified,observed_batches_by_seat={s:len(r) for s,r in windows.items()},
            project=last,sdk_collection=gcs,slow_sdk_callbacks=sdk_slow,submits=streams)
    (out/'interrupted_pose.json').write_text(json.dumps(receipt,indent=2,ensure_ascii=False),encoding='utf-8')
    print('qualified world batches',qualified,'observed locally',receipt['observed_batches_by_seat'])
    print('terminal submit and thread counts',streams)
if __name__=='__main__':audit(*(Path(v) for v in sys.argv[1:]))

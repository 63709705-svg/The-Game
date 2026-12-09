"""Join final normal-menu peaks to raw DXGI, FrameView, local pulses, and all four process series."""
import bisect,csv,json,math,re,sys
from pathlib import Path
def csvrows(p):
    with p.open(encoding='utf-8-sig',newline='') as s:return list(csv.DictReader(s))
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def timeseries(points,a,b):
    q=[float(r['qpc_s']) for r in points]
    lo=bisect.bisect_right(q,a)-1;hi=bisect.bisect_left(q,b)
    if lo<0 or hi>=len(points):return {}
    rs=points[lo:hi+1];first=rs[0];last=rs[-1]
    def delta(k):return round((int(last[k])-int(first[k]))/1048576,3)
    return dict(from_qpc=q[lo],to_qpc=q[hi],outer_s=round(q[hi]-q[lo],4),samples=len(rs),private_MiB=delta('private_B'),
                working_set_MiB=delta('working_set_B'),foreground=sorted({r['foreground'] for r in rs if r['window_observed']=='1'}),
                observed_windows=sum(r['window_observed']=='1' for r in rs))
room=Path(sys.argv[1]);out=Path(sys.argv[2]);out.mkdir(exist_ok=True,parents=True)
qf=read(room/'performance/frame_capture.json')['clock_start']['frequency_hz']
seats=read(room/'performance/seat_processes.json')['seats'];sums=read(room/'DXGI/choice_frames.json')['seats']
rows={k:csvrows(room/k/'slow_choice_presents.csv') for k in ('DXGI','FrameView')}
allwins=csvrows(room/'DXGI/choice_windows.csv')
streams={s:[] for s in seats};pids={v['pid']:s for s,v in seats.items()}
for r in csvrows(room/'DXGI/dxgi_frames.csv'):
    seat=pids.get(int(r['ProcessId']))
    if seat and int(r['SwapChainAddress'],16)==int(sums[seat]['swapchain'],16):
        streams[seat].append((int(r['QpcTime'])/qf,r))
for stream in streams.values():stream.sort(key=lambda r:r[0])
processes={s:csvrows(room/'performance'/('P'+s)/'process.csv') for s in seats}
f=re.compile(r'\b(\w+)=([^\s]+)')
pulses={};native_cues={};marks={}
for seat,entry in seats.items():
    local=[];audio=[];all_marks=[]
    for line in (room/entry['log']).open(encoding='utf-8-sig',errors='replace'):
        if 'event=NATURAL_CARD_PULSE ' in line:
            r=dict(f.findall(line));local.append((int(r['counter_ns'])/1e9,int(r['tick'])))
        elif 'event=FEEDBACK_AUDIO ' in line and 'kind=choice_open ' in line:audio.append(dict(f.findall(line)))
        elif 'event=NATURAL_CARD_TRACE ' in line:
            r=dict(f.findall(line));all_marks.append((int(r['counter_ns'])/1e9,r['action'],int(r['tick'])))
    pulses[seat]=local;native_cues[seat]=audio;marks[seat]=all_marks
result=[]
for peak in rows['DXGI']:
    if float(peak['ms'])<=1000:continue
    seat=peak['seat'];tick=int(peak['tick']);a=float(peak['from_qpc']);b=float(peak['to_qpc'])
    sdk=min((q for q in rows['FrameView'] if q['seat']==seat),key=lambda q:abs(float(q['to_qpc'])-b))
    assert abs(float(sdk['to_qpc'])-b)<.00008 and abs(float(sdk['ms'])-float(peak['ms']))<.01
    v=min(streams[seat],key=lambda x:abs(x[0]-b))[1]
    w=next(w for w in allwins if w['seat']==seat and int(w['tick'])==tick and float(w['open_qpc'])<=a<=b<=float(w['close_qpc']))
    other={s:sum(a<t<b for t,_ in stream) for s,stream in streams.items() if s!=seat}
    events=sorted((t,kind) for t,kind,tt in marks[seat] if tt==tick)
    pulses_this=[t for t,tt in pulses[seat] if tt==tick]
    p_within=[round((t-a)*1000,3) for t in pulses_this if a<t<b]
    all_times=sorted(set(pulses_this+[t for t,_ in events]))
    neigh=sorted([(t1,t2) for t1,t2 in zip(all_times,all_times[1:]) if t1<b and t2>a],key=lambda v:v[1]-v[0],reverse=True)
    receipt=[r for r in native_cues[seat] if int(r['tick'])==tick]
    peers=[r for r in allwins if r['offers']==w['offers'] and r['seat']==seat]
    result.append(dict(seat=seat,tick=tick,ms=float(peak['ms']),sdk_ms=float(sdk['ms']),pid=int(v['ProcessId']),tid=int(v['ThreadId']),
        previous_tid=int(v['PreviousThreadId']),previous_call_ms=float(v['PreviousPresentCallMs']),outside_previous_call_ms=float(v['OutsidePreviousCallMs']),
        sdk_end_residual_us=float(v['SDKEndResidualUs']),actual_display_ms=float(sdk['ms_between_display_change'] or 0),
        a=a,b=b,after_open_ms=float(peak['start_after_open_ms']),after_layout_ms=float(peak['start_after_layout_ms']),
        click_after_end_ms=round(float(peak['click_after_start_ms'])-float(peak['ms']),3),
        pulse_times_after_start_ms=p_within,largest_local_card_mark_gap_ms=round((neigh[0][1]-neigh[0][0])*1000,3) if neigh else None,
        offers=w['offers'],selected=w['choices'],this_seat_windows_with_same_offers=len(peers),own_native_playback_receipts=receipt,
        peer_frame_submits=other,outer_process_counts={s:timeseries(p,a,b) for s,p in processes.items()}))
total={}
for seat,stream in streams.items():
    high=[r for _,r in stream if float(r['MsBetweenPresents'])>1000]
    total[seat]=dict(all_over1000=len(high),menu_over1000=sum(q['seat']==seat for q in result))
same=[w for w in allwins if w['offers']=='SP_007,SP_013,SP_003']
output=dict(run=room.name,positive_frames=result,whole_capture_by_seat=total,overall_seat_menus_same_offers=len(same),
    same_offers_without_over250=sum(int(w['over250'])==0 for w in same),
    depth='This table covers only standard frame, local events and ordinary process samples. The targeted WCT and thread CPU receipts for this same room are separate.')
(out/'final_positive_join.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
for r in result:print(r['seat'],r['tick'],r['previous_call_ms'],r['outside_previous_call_ms'],r['peer_frame_submits'],r['outer_process_counts'][r['seat']],r['pulse_times_after_start_ms'],r['largest_local_card_mark_gap_ms'])
print('all capture',total,'same offers',len(same),output['same_offers_without_over250'])

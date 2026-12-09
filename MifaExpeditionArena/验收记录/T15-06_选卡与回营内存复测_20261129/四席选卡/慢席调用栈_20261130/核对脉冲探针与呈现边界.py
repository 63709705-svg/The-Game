"""Cross-check regular/edge Present gaps, input presence and the nominal in-menu pulse detector."""
import bisect
import csv
import importlib.util
import json
from pathlib import Path
import statistics

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('timeline',HERE.parent/'长帧期间四席实际操作/复算四端点击与同步.py')
history=importlib.util.module_from_spec(spec)
spec.loader.exec_module(history)
def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))

def run(folder):
    windows=read(folder/'DXGI/choice_windows.csv')
    data=json.loads((folder/'DXGI/choice_frames.json').read_text(encoding='utf8'))
    freq=json.loads((folder/'performance/frame_capture.json').read_text(encoding='utf8'))['clock_start']['frequency_hz']
    by_seat={int(s):[] for s in data['seats']}
    owners={(str(v['pid']),int(v['swapchain'],16)):int(s) for s,v in data['seats'].items()}
    for frame in read(folder/'DXGI/dxgi_frames.csv'):
        seat=owners.get((frame['ProcessId'],int(frame['SwapChainAddress'],16)))
        if seat:
            end=int(frame['QpcTime'])/freq
            by_seat[seat].append((end-float(frame['MsBetweenPresents'])/1000,end))
    for frames in by_seat.values():frames.sort()
    ticks={int(w['tick']) for w in windows}
    events=history.get_seats(folder,ticks)
    candidate_count=0;false_present=[];edges=[];same_input=0;global_sim={};nominal=[]
    for tick in ticks:
        time_ranges={}
        for seat in range(1,5):
            e=events[(tick,seat)]
            a=[t for t,kind,_,_ in e if kind=='pause'];b=[t for t,kind,_,_ in e if kind=='resume']
            if len(a)==1 and len(b)==1 and a[0]<b[0]:time_ranges[seat]=a[0],b[0]
        if len(time_ranges)==4:
            l=max(a for a,b in time_ranges.values());r=min(b for a,b in time_ranges.values())
            global_sim[tick]=round((r-l)*1000,3)
        for seat in range(1,5):
            e=events[tick,seat]
            accepted={src for _,kind,src,ok in e if kind=='CHOICE_INPUT_SYNC' and ok}
            if any(kind=='CHOICE_INPUT_SENT' and src==seat for _,kind,src,_ in e) and accepted=={1,2,3,4}:same_input+=1
            if seat not in time_ranges:continue
            a,b=time_ranges[seat];frames=by_seat[seat];ends=[end for _,end in frames]
            window=frames[max(0,bisect.bisect_left(ends,a-.5)-1):bisect.bisect_left(ends,b+.5)+1]
            for start,end in window:
                duration=(end-start)*1000
                if duration<185 or end<a-.5 or start>b+.5:continue
                kind=('inside' if a<=start and end<=b else 'crossed_open' if start<a<end else
                      'crossed_close' if start<b<end else 'before' if end<=a else 'after')
                edges.append(dict(seat=seat,tick=tick,phase=kind,ms=round(duration,3),
                                  local_pulses=sum(start<t<end and k=='pulse' for t,k,_,_ in e)))
            marks={n:sorted([t for t,k,_,_ in events[tick,n] if k in ('pause','pulse')]) for n in time_ranges}
            q=a
            while q<b:
                idx=bisect.bisect_right(marks[seat],q)-1
                local=marks[seat][idx] if idx>=0 else None
                possible=[]
                if local is not None and q-local>=.185 and q-a<=4:
                    for n,(na,nb) in time_ranges.items():
                        i=bisect.bisect_right(marks[n],q)-1
                        if n!=seat and na<=q<nb and i>=0 and 0<=q-marks[n][i]<=.15 and marks[n][i]-local>=.1:
                            possible.append(n)
                if possible:
                    candidate_count+=1
                    j=bisect.bisect_right(ends,q)
                    interval=frames[j] if 0<j<len(frames) else None
                    if interval:
                        ms=(interval[1]-interval[0])*1000
                        item=dict(seat=seat,tick=tick,ms=round(ms,3),already_no_present_ms=round((q-interval[0])*1000,3))
                        nominal.append(item)
                        if ms<185:false_present.append(item)
                    break
                q+=.025
    return dict(run=folder.name,seat_windows=len(windows),four_inputs_seen=same_input,shared_open_ticks=len(global_sim),
                shared_open_min_ms=min(global_sim.values()),over185_within_500ms_of_menu=edges,
                nominal_pulse_candidates=candidate_count,matched_frames=nominal,candidates_with_sub185ms_present=false_present)

if __name__=='__main__':
    rooms=[HERE.parent/id for id in history.ROOMS.values()]
    rooms.extend(p for p in sorted(HERE.iterdir()) if (p/'DXGI/choice_frames.json').exists())
    out=[run(folder) for folder in rooms]
    (HERE/'自然菜单脉冲与呈现边界.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
    for r in out:print(r['run'][:6],r['seat_windows'],r['four_inputs_seen'],r['shared_open_ticks'],
                         r['shared_open_min_ms'],r['nominal_pulse_candidates'],len(r['candidates_with_sub185ms_present']),
                         [(p['phase'],p['ms']) for p in r['over185_within_500ms_of_menu']])

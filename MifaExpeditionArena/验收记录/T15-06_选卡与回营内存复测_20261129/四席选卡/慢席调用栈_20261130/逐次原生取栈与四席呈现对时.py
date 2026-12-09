"""Determine whether the immutable context was taken inside a real bound swapchain gap."""
import argparse
from bisect import bisect_left,bisect_right
import csv
import json
from pathlib import Path

def load(room):
    read=lambda f:json.loads(f.read_text(encoding='utf-8-sig'))
    frames=read(room/'DXGI/choice_frames.json')
    owners={(int(v['pid']),int(v['swapchain'],16)):s for s,v in frames['seats'].items()}
    by_seat={s:[] for s in frames['seats']}
    freq=read(room/'performance/frame_capture.json')['clock_start']['frequency_hz']
    with (room/'DXGI/dxgi_frames.csv').open(encoding='utf-8-sig',newline='') as f:
        for v in csv.DictReader(f):
            s=owners.get((int(v['ProcessId']),int(v['SwapChainAddress'],16)))
            if not s:continue
            end=int(v['QpcTime'])/freq
            by_seat[s].append((end,float(v['MsBetweenPresents']),float(v['PreviousPresentCallMs']),int(v['ThreadId'])))
    for x in by_seat.values():x.sort()
    clocks={s:[z[0] for z in v] for s,v in by_seat.items()}
    rows=[]
    for line in (room/'performance/choice-stacks/captures.jsonl').read_text(encoding='utf8').splitlines():
        data=json.loads(line);s=data['seat'];snap=data['sample']
        if 'error' in snap:rows.append(dict(seat=s,tick=data['tick'],error=snap['error']));continue
        events=[('request',data['requested'],data['requested']),('first_context',snap['before_qpc'],snap['after_capture_qpc'])]
        if 'second_begin_qpc' in snap:events.append(('second_context',snap['second_begin_qpc'],snap['second_capture_end_qpc']))
        observed=[]
        for label,a,b in events:
            i=bisect_left(clocks[s],a);e,ms,api,tid=by_seat[s][i];start=e-ms/1000
            observed.append(dict(marker=label,begin=a,end=b,frame_start=start,frame_end=e,frame_duration_ms=ms,
                elapsed_before_ms=round((a-start)*1000,3),remaining_after_ms=round((e-b)*1000,3),
                wholly_inside=(start<=a<=b<=e),prior_present_call_ms=api,present_tid=tid,
                peer_presents_in_interval={n:bisect_left(x,e)-bisect_right(x,start) for n,x in clocks.items() if n!=s}))
        rows.append(dict(seat=s,tick=data['tick'],last_pulse=data['last_pulse'],observed=observed,
                    verified_stacks=sum(i.get('stack_status')=='verified_two_contexts_and_bytes' for i in snap.get('threads',[])),
                    selected_threads=len(snap.get('threads',[])),
                    leaf_only=sum('leaf_only' in i.get('stack_status','') for i in snap.get('threads',[]))))
    return rows

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('room',type=Path)
    room=parser.parse_args().room
    result=load(room)
    (room/'本次快照与四席原生提交对时.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    for row in result: print(row)

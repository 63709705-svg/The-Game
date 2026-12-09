import argparse
import csv
import json
from bisect import bisect_left,bisect_right
from collections import defaultdict
from pathlib import Path

def rows(room,analysis):
    with (analysis/'choice_windows.csv').open(encoding='utf-8-sig',newline='') as f:
        windows={(r['seat'],r['tick']):r for r in csv.DictReader(f)}
    with (analysis/'native_calls.csv').open(encoding='utf-8-sig',newline='') as f:
        calls=list(csv.DictReader(f))
    with (analysis/'slow_choice_presents.csv').open(encoding='utf-8-sig',newline='') as f:
        peaks=[r for r in csv.DictReader(f) if float(r['ms'])>250]
    manifest=json.loads((room/'performance'/'frame_capture.json').read_text(encoding='utf-8'))
    hz=manifest['clock_start']['frequency_hz']
    stats=json.loads((analysis/'choice_frames.json').read_text(encoding='utf-8'))['seats']
    own={(s['pid'],int(s['swapchain'],16)):seat for seat,s in stats.items()}
    stream=defaultdict(list)
    with (room/'performance'/'present.csv').open(encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            seat=own.get((int(r['ProcessId']),int(r['SwapChainAddress'],16)))
            if seat and float(r['MsBetweenPresents'])>0:
                t=int(r['QpcTime'])/hz
                stream[seat].append((t,t-float(r['MsBetweenPresents'])/1000))
    ends={}
    for seat,pairs in stream.items():
        pairs.sort()
        ends[seat]=[t for t,_ in pairs]
    out=[]
    for p in peaks:
        seat,tick=p['seat'],p['tick']
        visible=windows[seat,tick]
        menu=float(visible['open_qpc'])
        begin=float(p['from_qpc']);end=float(p['to_qpc'])
        layout=max((float(r['end_qpc']) for r in calls if r['section']=='layout' and r['seat']==seat and r['tick']==tick and menu<=float(r['end_qpc'])<=begin), default=None)
        i=bisect_left(ends[seat],end-.000001)
        assert i<len(ends[seat]) and abs(ends[seat][i]-end)<=.000001
        prior=stream[seat][:i]
        # Inclusive at the prior submission, but only if the SDK actually supplied its own full interval.
        n_open=sum(a>=menu and t<=begin+.000001 for t,a in prior)
        n_layout=sum(a>=layout and t<=begin+.000001 for t,a in prior) if layout else None
        out.append(dict(run=room.name,seat=seat,tick=tick,peak_ms=p['ms'],from_qpc=begin,to_qpc=end,
                        age_from_world_open_ms=p['start_after_open_ms'],age_from_layout_end_ms=p['start_after_layout_ms'],
                        observed_full_frames_since_world_open=n_open,observed_full_frames_since_layout_end=n_layout,
                        edge_coverage_pct=visible['edge_coverage_pct'],options=visible['offers']))
    return out

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('output',type=Path);p.add_argument('sources',nargs='+',type=Path)
    a=p.parse_args()
    if len(a.sources)%2:p.error('room and analysis directories must be specified as pairs')
    records=[]
    for room,analysis in zip(a.sources[::2],a.sources[1::2]):records.extend(rows(room,analysis))
    with a.output.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=records[0]);w.writeheader();w.writerows(records)
    for r in records:print(r['run'][:4],r['seat'],r['tick'],r['peak_ms'],r['age_from_world_open_ms'],r['observed_full_frames_since_world_open'],r['observed_full_frames_since_layout_end'])

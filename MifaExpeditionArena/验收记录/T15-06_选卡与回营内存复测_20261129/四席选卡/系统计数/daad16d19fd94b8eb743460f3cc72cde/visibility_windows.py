"""Classify whole SDK long intervals and boundary samples against real per-seat visibility changes."""
from collections import defaultdict,Counter
import csv,json,re,sys
from pathlib import Path
src=Path(sys.argv[1]); target=Path(sys.argv[2]); fb=src/'performance'; meta=json.loads((fb/'seat_processes.json').read_text(encoding='utf8')); clock=json.loads((fb/'frame_capture.json').read_text(encoding='utf8'))['clock_start']['frequency_hz']; pids={str(v['pid']):s for s,v in meta['seats'].items()};frames=defaultdict(list);markers=defaultdict(list)
for s,item in meta['seats'].items():
    opened=None
    with (src/item['log']).open(encoding='utf8',errors='replace') as log:
        for line in log:
            if 'event=CHOICE_VIS_WINDOW ' not in line: continue
            r=dict(re.findall(r'\b(\w+)=([^\s]+)',line)); t=int(r['counter_ns'])*1e-9
            if r['action']=='begin': assert opened is None; opened=(t,int(r['tick']),int(r['stage']),r['shown']=='1')
            if r['action']=='end': assert opened and opened[2]==int(r['previous']);markers[s].append((*opened,t));opened=None
    assert not opened and len(markers[s])==32
with (fb/'present.csv').open(encoding='utf-8-sig') as f:
    for r in csv.DictReader(f):
        seat=pids[r['ProcessId']];frames[seat].append((r['SwapChainAddress'],int(r['QpcTime'])/clock,float(r['MsBetweenPresents']),r['ProcessId']))
with (target/'natural_wall_long_frames.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f);w.writerow(('seat','pid','begin_qpc_s','end_qpc_s','ms','choice_relation','choice_tick','probe_stage'))
    for seat,rows in frames.items():
        first,last=markers[seat][0][0],markers[seat][-1][-1];chain=Counter(c for c,t,_,_ in rows if first<=t<=last).most_common(1)[0][0]
        for c,t,ms,pid in sorted(rows,key=lambda r:r[1]):
            if c!=chain or not first<=t<=last or ms<=50:continue
            a=t-ms/1000
            intersect=[r for r in markers[seat] if a<r[-1] and r[0]<t]
            if not intersect:continue
            start,tick,stage,visible,stop=intersect[0];mode=('probe_shown' if visible else 'probe_hidden') if start<=a and t<=stop else 'probe_crosses_boundary'
            w.writerow([seat,pid,a,t,ms,mode,tick,stage])

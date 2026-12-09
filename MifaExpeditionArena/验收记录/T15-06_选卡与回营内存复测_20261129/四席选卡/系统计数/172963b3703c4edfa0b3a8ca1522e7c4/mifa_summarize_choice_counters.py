"""Join per-seat OS counter samples to long menu Presents. Counter sampling is coarse."""
import argparse
from bisect import bisect_left,bisect_right
from collections import defaultdict
import csv
import json
from pathlib import Path

p=argparse.ArgumentParser();p.add_argument('performance',type=Path);args=p.parse_args(); perf=args.performance
rows=defaultdict(list)
with (perf/'host_choice_counters.csv').open(encoding='utf-8-sig',newline='') as f:
    for r in csv.DictReader(f): rows[r['seat']].append(r)
assert set(rows)=={'1','2','3','4'}
spikes=[]
with (perf/'natural_wall_long_frames.csv').open(encoding='utf-8-sig',newline='') as f:
    for spike in csv.DictReader(f):
        if spike['choice_relation']=='active':continue
        seat=spike['seat']; table=rows[seat]; times=[float(r['qpc_s']) for r in table]; a=float(spike['begin_qpc_s']); b=float(spike['end_qpc_s']); left=bisect_right(times,a)-1; right=bisect_left(times,b)
        item=dict(spike)
        if left>=0 and right<len(times):
            x,y=table[left],table[right]; group=table[left+1:right+1]
            item['counter_window_s']=round(times[right]-times[left],5)
            item['minimum_available_MiB']=round(min(int(r['available_B']) for r in table[left:right+1])/2**20,2)
            for key in ('total_process_page_faults','process_read_bytes','process_read_operations'):
                if x[key] and y[key]:item['delta_'+key]=int(y[key])-int(x[key])
            for key in ('system_page_reads_per_s','system_pages_input_per_s'):
                values=[float(r[key]) for r in group if r.get(key)]
                if values:item['peak_'+key]=max(values)
        spikes.append(item)
info={s:{'samples':len(v),'from_qpc_s':float(v[0]['qpc_s']),'to_qpc_s':float(v[-1]['qpc_s']),'min_available_MiB':round(min(int(r['available_B']) for r in v)/2**20,2),'physical_total_MiB':round(int(v[0]['physical_total_B'])/2**20,2),'max_sample_gap_s':round(max(float(b['qpc_s'])-float(a['qpc_s']) for a,b in zip(v,v[1:])),5)} for s,v in rows.items()}
(perf/'host_choice_join.json').write_text(json.dumps({'seat_summary':info,'long_frames':spikes,'interpretation':'Process page faults include soft faults. Page inputs and page reads are whole-system rates. Counter windows bracket the Present and can include activity on either side.'},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print(info);print('menu_spikes',len(spikes))

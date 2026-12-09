"""Equal-count 250 ms CPU brackets before, around, and after each long SDK interval."""
from pathlib import Path
import csv,json
from bisect import bisect_left,bisect_right
from collections import defaultdict
root=Path(__file__).resolve().parent
seat=defaultdict(list)
with (root/'cpu.csv').open(encoding='utf-8') as f:
    for row in csv.DictReader(f):seat[row['seat']].append(row)
peaks=json.loads((root/'cpu_join.json').read_text(encoding='utf-8'))['menu_peaks_at_least_250ms']
rows=[]
for r in peaks:
    a,b=float(r['begin_qpc_s']),float(r['end_qpc_s']); data=seat[r['seat']]; times=[float(x['qpc_s']) for x in data]; i=bisect_right(times,a)-1; j=bisect_left(times,b); width=j-i
    fields=['kernel_100ns','user_100ns','hard_faults_cumulative']
    for label,l,h in [('before',i-width,i),('peak_bracket',i,j),('after',j,j+width)]:
        if l<0 or h>=len(data): continue
        secs=times[h]-times[l]; d=[(int(data[h][key])-int(data[l][key])) for key in fields]; rows.append([r['seat'],r['choice_tick'],r['ms'],label,times[l],times[h],round(secs,5),round(d[0]/1e4,2),round(d[1]/1e4,2),round(d[0]/1e4/secs,2),round(d[1]/1e4/secs,2),d[2]])
with (root/'cpu_context.csv').open('w',encoding='utf-8-sig',newline='') as stream:
    w=csv.writer(stream);w.writerow(['seat','choice_tick','present_ms','part','from_qpc','to_qpc','wall_s','kernel_cpu_ms','user_cpu_ms','kernel_cpu_ms_per_s','user_cpu_ms_per_s','hard_fault_delta']);w.writerows(rows)
for r in rows: print(r[0],r[3],r[-3:])

from pathlib import Path
from collections import defaultdict
from datetime import datetime
from statistics import median
import csv
root=Path(__file__).resolve().parent
p,=(root.parent/'11_西北预放单位修正后十局/第二轮中断_第十局野外').glob('lua_player01_*.log')
rows=[];deaths={};retired={}
for line in p.open(encoding='utf-8',errors='replace'):
 if not any(n in line for n in ['event=UNIT_ACTION','event=ACTOR_REMOVED','event=ENEMY_CREATED']):continue
 f=dict(s.split('=',1) for s in line.split() if '=' in s)
 n=int(f['round'])
 if n>9:continue
 if f['event']=='UNIT_ACTION' and f.get('action')=='death' and f.get('kind') in ('EN_001','EN_005'):
  deaths[n,f['unit']]=(int(f['tick']),datetime.strptime(line[1:19],'%m-%d %H:%M:%S.%f'),f['actor'])
 elif f['event']=='ACTOR_REMOVED' and f.get('retained')=='1':
  retired[n,f['unit']]=(int(f['tick']),datetime.strptime(line[1:19],'%m-%d %H:%M:%S.%f'),f['target'])
 elif f['event']=='ENEMY_CREATED' and f['reused']=='1':
  tick=int(f['tick']);t=datetime.strptime(line[1:19],'%m-%d %H:%M:%S.%f')
  d=deaths.pop((n,f['unit']));r=retired.pop((n,f['unit']))
  assert d[2]==r[2] and d[2]!=f['target'] and d[0]<=r[0]<=tick
  rows.append((n,(tick-d[0])/20,(t-d[1]).total_seconds(),(t-r[1]).total_seconds()))
assert len(rows)==4639
output=[]
for n in [*range(1,10),0]:
    group=[r for r in rows if r[0]==n] if n else rows
    ordered=sorted(x[2] for x in group)
    output.append(dict(round=n or 'all',reused=len(group),death_to_birth_wall_lt5=sum(r[2]<5 for r in group),
                       death_to_birth_tick_lt5=sum(r[1]<5 for r in group),death_to_birth_wall_lt10=sum(r[2]<10 for r in group),
                       death_to_birth_wall_median_s=median(ordered),death_to_birth_wall_p90_s=ordered[int(.9*len(ordered))],
                       death_to_birth_tick_median_s=median(r[1] for r in group),retire_to_birth_wall_median_s=median(r[3] for r in group)))
with (root/'九局普通怪复用间隔.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(output[0]))
    w.writeheader()
    w.writerows(output)
print(output[-1])


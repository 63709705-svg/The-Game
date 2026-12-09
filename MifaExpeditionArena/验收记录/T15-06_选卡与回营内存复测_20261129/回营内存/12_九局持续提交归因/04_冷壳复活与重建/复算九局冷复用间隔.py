from pathlib import Path
from collections import defaultdict
from datetime import datetime
from statistics import median
import csv
root=Path(__file__).resolve().parent
p,=(root.parent.parent/'11_西北预放单位修正后十局/第二轮中断_第十局野外').glob('lua_player01_*.log')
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
out=[]
for n in [*range(1,10),0]:
    target=[r for r in rows if r[0]==n] if n else rows
    vals=sorted(r[2] for r in target if r[2]>=5)
    out.append(dict(round=n or 'all',total_reuses=len(target),cold_5s_or_longer=len(vals),median_s=median(vals),p25_s=vals[int(len(vals)*.25)],p75_s=vals[int(len(vals)*.75)],p90_s=vals[int(len(vals)*.9)],at_least_9_2s=sum(v>=9.2 for v in vals)))
assert out[-1]['cold_5s_or_longer']==390
with (root/'九局较晚复用间隔.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(out[0]));w.writeheader();w.writerows(out)
print(out[-1])


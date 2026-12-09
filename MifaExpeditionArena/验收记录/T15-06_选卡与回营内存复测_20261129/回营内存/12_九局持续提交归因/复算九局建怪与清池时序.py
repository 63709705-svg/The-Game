"""Reconstruct ordinary native births, real boss-entry pool clearing and neighboring Windows readings."""
from pathlib import Path
from bisect import bisect_left,bisect_right
from collections import defaultdict
from statistics import median
import csv,json
out=Path(__file__).resolve().parent
folder=out.parent/'11_西北预放单位修正后十局/第二轮中断_第十局野外'
identity=json.loads((folder/'performance/target.json').read_text('utf8'))
log,=folder.glob('lua_player01_*.log')
births=defaultdict(list);clear={};anchor=[];phase=[];stages={};rem=defaultdict(int)
for i,line in enumerate(log.open(encoding='utf8')):
    if '[MIFA] ' not in line:continue
    f=dict(s.split('=',1) for s in line.split('[MIFA] ',1)[1].split() if '=' in s)
    assert f['run']==identity['run']
    rd=int(f['round']);e=f['event'];t=int(f['tick'])
    if 'counter_ns' in f:
        q=int(f['counter_ns'])/1e9;anchor.append((i,q))
        if e=='SOAK30_SAMPLE':phase.append((q,f['phase']))
        if e in ('SOAK30_CYCLE_BEGIN','SOAK30_CYCLE_END') or e=='CAMP_MEMORY_END':stages[rd,e]=q
    if e=='ENEMY_CREATED' and f['reused']=='0':
        births[rd].append((i,t,f['unit']))
    if e=='ENEMY_LIFETIME_CLEAR':
        assert rd not in clear
        clear[rd]=(i,t,f)
    if e=='ACTOR_REMOVED' and f.get('team')=='enemy' and f.get('reason')=='boss_entry' and f.get('retained')=='0':
        rem[rd]+=1
ai=[x[0] for x in anchor];pt=[x[0] for x in phase]
with (folder/'performance/process.csv').open(encoding='utf-8-sig',newline='') as f:samples=list(csv.DictReader(f))
assert {int(x['pid']) for x in samples}=={identity['pid']}
st=[float(x['qpc_s']) for x in samples]
def bounds(index):
    i=bisect_left(ai,index)
    assert 0<i<len(ai)
    return anchor[i-1][1],anchor[i][1]
def metric(start,end):
    rr=samples[bisect_left(st,start):bisect_right(st,end)]
    assert len(rr)>=2
    return median(int(s['private_B']) for s in rr)/2**20,len(rr)
def around(e):
    lo,hi=bounds(e)
    a,na=metric(lo-4.1,lo-.1)
    b,nb=metric(hi+.1,hi+4.1)
    return lo,hi,a,b,na,nb
def real_field(a,b):
    i=bisect_right(pt,a)-1;j=bisect_left(pt,b)
    return i>=0 and a-pt[i]<1.6 and set(v for _,v in phase[i:j])=={'field'}
def ends(lo,hi):
    # Choose the first and last four-second windows with field-only native samples.
    candidates=[t for t in st[bisect_left(st,lo):bisect_right(st,hi-4)] if real_field(t,t+4)]
    if not candidates or candidates[-1]-candidates[0]<4:return None
    a,b=candidates[0],candidates[-1]
    return a,b+4,metric(a,a+4)[0],metric(b,b+4)[0]
def write(name,rows):
    with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
results=[];quiet=[]
for n in range(1,10):
    rr=births[n]
    ci,ct,c=clear[n];clo,chi,cp,cq,cn,cm=around(ci)
    ni,nt,_=births[n+1][0];nlo,nhi,np,nq,nn,nm=around(ni)
    birth_bounds=[bounds(i) for i,_,_ in births[n+1]]
    full_births=sum(l>=nlo-4.1 and h<=nhi+4.1 for l,h in birth_bounds)
    possible_births=sum(h>=nlo-4.1 and l<=nhi+4.1 for l,h in birth_bounds)
    inputs=[(i,t) for i,t,_ in rr]+[(ci,ct)]
    assert int(c['created'])==len(rr) and c['reason']=='boss_entry' and int(c['remaining'])==0 and ct==9600 and ci<ni
    results.append(dict(round=n,native_births=len(rr),first_birth_tick=rr[0][1],last_birth_tick=rr[-1][1],
        minute_0_2=sum(t<2400 for _,t,_ in rr),minute_2_4=sum(2400<=t<4800 for _,t,_ in rr),
        minute_4_6=sum(4800<=t<7200 for _,t,_ in rr),minute_6_8=sum(7200<=t<9600 for _,t,_ in rr),
        real_clear_reason=c['reason'],clear_tick=ct,inactive_removed=int(c['inactive_removed']),active_unretained_boss_entry=rem[n],
        clear_before_qpc=clo,clear_after_qpc=chi,clear_marker_gap_s=chi-clo,private_before_clear_MiB=cp,private_after_clear_MiB=cq,
        clear_neighborhood_delta_MiB=cq-cp,clear_pre_samples=cn,clear_post_samples=cm,
        next_round=n+1,next_round_completed=int(n<9),next_first_birth_tick=nt,next_first_before_qpc=nlo,next_first_after_qpc=nhi,
        min_clear_to_next_native_birth_s=nlo-chi,max_clear_to_next_native_birth_s=nhi-clo,
        private_before_next_first_MiB=np,private_after_next_first_MiB=nq,next_first_neighborhood_delta_MiB=nq-np,
        next_pre_samples=nn,next_post_samples=nm,guaranteed_births_in_next_window=full_births,possibly_births_in_next_window=possible_births,clear_to_result_end_min_s=stages[n,'SOAK30_CYCLE_END']-chi,
        clear_to_result_end_max_s=stages[n,'SOAK30_CYCLE_END']-clo))
    gaps=[]
    for (i1,t1),(i2,t2) in zip(inputs,inputs[1:]):
        lo=bounds(i1)[1];hi=bounds(i2)[0]
        if hi-lo>=25:gaps.append((hi-lo,lo,hi,t1,t2))
    for delta,lo,hi,t1,t2 in sorted(gaps,reverse=True):
        ss=ends(lo,hi)
        if ss:
            a,b,x,y=ss
            quiet.append(dict(round=n,from_tick=t1,to_tick=t2,guaranteed_no_new_s=delta,
                first_window_start_qpc=a,last_window_end_qpc=b,first_window_MiB=x,last_window_MiB=y,
                field_private_delta_MiB=y-x))
            break
assert len(results)==len(quiet)==9
write('九局出生分布与清池前后.csv',results)
write('九局最长无新建区间.csv',quiet)
print('new by period',*[sum(r[k] for r in results) for k in ('minute_0_2','minute_2_4','minute_4_6','minute_6_8')])
for r,q in zip(results,quiet):
    print(r['round'],r['native_births'],round(r['clear_neighborhood_delta_MiB'],3),round(r['min_clear_to_next_native_birth_s'],1),
          round(r['next_first_neighborhood_delta_MiB'],3),q['from_tick'],q['to_tick'],round(q['guaranteed_no_new_s'],2),round(q['field_private_delta_MiB'],3))


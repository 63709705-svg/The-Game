from pathlib import Path
from collections import Counter,defaultdict
from statistics import median
from bisect import bisect_left,bisect_right
import csv,json,sys,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from sources import source
TMP=Path(__file__).parent
ids=['1f9492ffb41f4697b1bdc22b1060ed8d','e18454431d8840a6b1b5009453890b49']
field={'UNIT_ACTION':['kind','model','action','clip','socket','fx'],'CAST_COMMITTED':['spell','fx','recipe','generation','shot','shots'],'FEEDBACK_AUDIO':['kind','sound','path'],'ENEMY_CREATED':['kind','template','model','model_path','reused'],'SPIT_WARN':['marks'],'XP_ORB_DROP':['kind','amount'],'HIT_RESOLVED':['kind','spell'],'DAMAGE_APPLIED':['kind','spell'],'ACTOR_REMOVED':['team','reason','retained'],'UNIT_DIED':['kind','team'],'XP_PICKUP':['amount'],'SPIT_END':['reason'],'EXPEDITION_SPAWN':['stage','selected','result'],'ENEMY_SPAWN':['kind','reason']}
rx=re.compile(rb'\[MIFA\] client=1 round=(\d+) mode=\S+ tick=(\d+) event=(\w+) (.*) run='); kvrx=re.compile(rb'(?<!\S)(\w+)=([^\s]+)')
def strings(row):return {a.decode():b.decode() for a,b in kvrx.findall(row)}
def analyze(id,chosen=None):
    dir=source(id); n=next(dir.glob('lua_player01_*.log')); ts={}; sig_hist=Counter(); rc=Counter();first={};events=defaultdict(list); anchors=defaultdict(list);bounds={};offset=0
    with n.open('rb') as ins:
        for ln,s in enumerate(ins,1):
            pos=offset;offset+=len(s);m=rx.search(s)
            if not m:continue
            rnd,tick=int(m[1]),int(m[2]);ev=m[3].decode()
            if rnd>5 or rnd==5 and tick>9300: break
            if rnd==5 and tick>=7309 and 'start' not in bounds:
                bounds['start']=[rc.copy(),sig_hist.copy(),ln,pos]
            if rnd==5 and tick>=7342 and 'end' not in bounds:
                bounds['end']=[rc.copy(),sig_hist.copy(),ln-1,pos]
            kv=strings(m[4]) if ev in field or ev=='SOAK30_SAMPLE' else {}
            if ev=='SOAK30_SAMPLE' and kv.get('phase')=='field':
                anchors[rnd].append((int(kv['counter_ns'])*1e-9,tick))
            if ev in ('SOAK30_SAMPLE','PACE_SAMPLE','PACE_SCREEN'): continue
            sig=(ev,*[kv.get(k,'-') for k in field.get(ev,[])])
            sig_hist[sig]+=1;rc[ev]+=1
            if sig not in first:first[sig]=(rnd,tick)
            if tick>=6000 and tick<9200:events[rnd].append((tick,sig))
    with (dir/'performance/process.csv').open(encoding='utf-8-sig') as stream: counter=[(float(r['qpc_s']),int(r['private_B'])/(2**20)) for r in csv.DictReader(stream) if r.get('private_B')]
    def interp(a,b,x):return a[1]+(x-a[0])/(b[0]-a[0])*(b[1]-a[1])
    def tick_for(r,t):
        pts=anchors[r]
        i=bisect_right(pts,(t,float('inf')))
        if i==0 or i==len(pts):return None
        return interp(pts[i-1],pts[i],t)
    os=defaultdict(list)
    for r,pts in anchors.items():
        idx=bisect_left(counter,(pts[0][0],-1)); upto=bisect_right(counter,(pts[-1][0],float('inf')))
        for j in range(idx+1,upto):
            t0,v0=counter[j-1];t1,v1=counter[j];beg=tick_for(r,t0);end=tick_for(r,t1)
            if beg is not None and end is not None:os[r].append((round(beg,3),round(end,3),round(v1-v0,6),t0,t1))
    def selected_counts(r,t0,t1):
        return Counter(sig for t,sig in events[r] if t0<=t<=t1)
    target=selected_counts(5,7309,7341)
    scores=[]
    for r in range(1,6):
        # Derive controls solely from the first run's normalized game events.
        arr=events[r];ticks=[e[0] for e in arr]
        for start in range(6200,9001,4):
            if r==5 and abs(start-7309)<100:continue
            a=bisect_left(ticks,start);b=bisect_right(ticks,start+32)
            counts=Counter(sig for t,sig in arr[a:b])
            sim=sum((counts&target).values())/sum((counts|target).values())
            scores.append((sim,r,start))
    scored=sorted(scores,reverse=True)
    comps=chosen or [max((s for s in scored if s[1]==5 and s[2]<7309)),max((s for s in scored if s[1]==5 and s[2]>7309)),max(s for s in scored if s[1]<5)]
    comps=[[s,r,start] for s,r,start in comps]
    def wins(r,start,end):return [x for x in os[r] if x[0]<=end and x[1]>=start]
    absol={e:[bounds['start'][0][e],bounds['end'][0][e]] for e in sorted({s[0] for s in target})}
    biggest=max(wins(5,7250,7400),key=lambda x:x[2])
    actual=selected_counts(5,round(biggest[0],0),round(biggest[1],0))
    out={'run':id,'target_tick':[7309,7341],'native_text_lines':[bounds['start'][2],bounds['end'][2]],'raw_byte_offsets':[bounds['start'][3],bounds['end'][3]],'largest_private_bracket':biggest,'target_count':sum(target.values()),'event_counts':dict(Counter({e:sum(n for s,n in target.items() if s[0]==e) for e in {s[0] for s in target}})),
         'prior_signature_counts':{'/'.join(s):bounds['start'][1][s] for s in target},'first_seen_in_target':['/'.join(s) for s in target if first[s][0]==5 and 7309<=first[s][1]<=7341],
         'cumulative_event_counts_before_after':absol,'cross_power2':{e:n for e,(a,b) in absol.items() for n in (2**i for i in range(8,19)) if a<n<=b},
         'controls':[{'round':r,'ticks':[st,st+32],'similarity_weighted_multiset_jaccard':score,'os_steps':wins(r,st,st+32)} for score,r,st in comps],
         'os_steps_around_target':wins(5,7240,7400)}
    return out,comps
first,selection=analyze(ids[0]); second,_=analyze(ids[1],selection)
f=Path(sys.argv[1])
for x in (first,second):
    print(x['run'],'bracket',x['largest_private_bracket'],'new',x['first_seen_in_target'],'cross2',x['cross_power2'],'lines',x['native_text_lines'],'bytes',x['raw_byte_offsets'])
    print('control tuples',[(c['round'],c['ticks'],round(c['similarity_weighted_multiset_jaccard'],3),[s[2] for s in c['os_steps']]) for c in x['controls']])
print('target normalized count',first['target_count'],'prior minimum',min(first['prior_signature_counts'].items(),key=lambda x:x[1]));print('cumulative',first['cumulative_event_counts_before_after'])
f.write_text(json.dumps([first,second],ensure_ascii=False,indent=2),encoding='utf-8')


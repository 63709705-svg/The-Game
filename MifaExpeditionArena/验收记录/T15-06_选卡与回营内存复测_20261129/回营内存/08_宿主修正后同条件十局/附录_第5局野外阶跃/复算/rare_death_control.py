from pathlib import Path
from collections import Counter, defaultdict
from statistics import median
from bisect import bisect_left,bisect_right
import csv,json,math,re,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from sources import source
ids=['521d7007e7ea4ac1839f704728271422','1f9492ffb41f4697b1bdc22b1060ed8d','e18454431d8840a6b1b5009453890b49']
tags={b'UNIT_ACTION',b'ENEMY_CREATED',b'ENEMY_SPAWN',b'UNIT_DIED',b'ACTOR_REMOVED',b'XP_ORB_DROP',b'SOAK30_SAMPLE',b'PACE_SAMPLE',b'DAMAGE_APPLIED'}
rx=re.compile(rb'\[MIFA\] client=1 round=(\d+) mode=\S+ tick=(\d+) event=(\w+) (.*) run=');kv=re.compile(rb'(?<!\S)(\w+)=([^\s]+)')
def analyze(id):
    folder=source(id); stored={};physical={}; victims=[]; anchors=defaultdict(list);hero=defaultdict(list);total=Counter(); killed=Counter(); last_round=0
    pf=next(folder.glob('lua_player01_*.log'))
    with pf.open('rb') as f:
        for s in f:
            m=rx.search(s)
            if not m or m[3] not in tags:continue
            r,t=int(m[1]),int(m[2]); ev=m[3]; last_round=max(last_round,r)
            if id==ids[2] and r>5 and '--full-latest' not in sys.argv:break
            if ev==b'UNIT_ACTION' and (b' action=spawn ' not in s or b' kind=EN_' not in s): continue
            d={k.decode():v.decode() for k,v in kv.findall(m[4])}
            if ev==b'SOAK30_SAMPLE':
                if d['phase']=='field':anchors[r].append((t,int(d['counter_ns'])/1e9))
                continue
            if ev==b'PACE_SAMPLE':
                hero[r].append((t,float(d['x']),float(d['y'])));continue
            if ev==b'UNIT_ACTION':
                ent=int(d['actor']);u=int(d['unit']); prev=physical.get((r,u))
                stored[r,ent]=dict(round=r,born=t,unit=u,actor=ent,model=int(d['model']),prev_actor=prev['actor'] if prev else None)
                physical[r,u]=stored[r,ent];continue
            if ev==b'XP_ORB_DROP': uid=int(d['source'])
            elif 'target' in d and d['target'].isdigit():uid=int(d['target'])
            else:continue
            entry=stored.get((r,uid))
            if entry is None:continue
            if ev==b'ENEMY_CREATED':
                entry.update(reused=int(d.get('reused',0)),template=int(d['template']),kind=d['kind'],hp=float(d['hp']));total[r]+=1
            elif ev==b'ENEMY_SPAWN':entry.update(spawn_x=float(d['x']),spawn_y=float(d['y']),spawn_name=d['point'])
            elif ev==b'DAMAGE_APPLIED':
                entry['logged_hits']=entry.get('logged_hits',0)+1
            elif ev==b'UNIT_DIED':
                entry.update(died=t,death_key=d['key'],death_kind=d['kind'],death_hits=int(d['hits']),death_source=int(d['source']));killed[r]+=1
                if d['key']=='native' and d['source']=='0' and d['hits']=='0' and d['team']=='enemy':victims.append(entry)
            elif ev==b'XP_ORB_DROP':
                entry.update(drop=int(d['amount']),death_x=float(d['death_x']),death_y=float(d['death_y']))
            elif ev==b'ACTOR_REMOVED':
                entry.update(removed=t,reason=d['reason'],retained=int(d.get('retained',0)))
    with (folder/'performance/process.csv').open(encoding='utf-8-sig') as stream: counts=[(float(row['qpc_s']),int(row['private_B'])/1048576) for row in csv.DictReader(stream) if row.get('private_B')]
    result=[]
    for entry in victims:
        d=dict(entry);r=d['round'];t=d['died'];sz=anchors[r];i=bisect_right(sz,(t,float('inf')))
        if 0<i<len(sz):
            t1,q1=sz[i-1];t2,q2=sz[i]
            qpc=q1+(t-t1)*(q2-q1)/(t2-t1)
            j=bisect_right(counts,(qpc,float('inf')))
            if 0<j<len(counts):d['os_delta_MiB']=round(counts[j][1]-counts[j-1][1],6)
        ps=hero[r];k=bisect_right(ps,(t,float('inf'),float('inf')))
        if 0<k<len(ps):
            t0,x0,y0=ps[k-1];t1,x1,y1=ps[k];mag=(t-t0)/(t1-t0)
            d['estimated_hero_distance_cm']=round(math.hypot(d['death_x']-x0-mag*(x1-x0),d['death_y']-y0-mag*(y1-y0)),1)
        prev=stored.get((r,d['prev_actor']))
        if prev:
            d['prev']= {k:prev.get(k) for k in ('actor','born','died','death_key','death_hits','death_kind','removed','reason','retained','death_x','death_y','drop')}
        d['age_ticks']=t-d['born'];result.append(d)
    return dict(run=id,victims=result,born=dict(total),died=dict(killed))
groups=[analyze(x) for x in ids]
file=Path(sys.argv[1]);file.write_text(json.dumps(groups,indent=2,ensure_ascii=False),encoding='utf-8')
for g in groups:
    v=g['victims']
    print(g['run'],len(v),Counter(x['round'] for x in v),Counter(x['reused'] for x in v),Counter(x['kind'] for x in v),'ages',min(x['age_ticks'] for x in v),median(x['age_ticks'] for x in v),max(x['age_ticks'] for x in v))
    print('x/y',(min(x['death_x'] for x in v),max(x['death_x'] for x in v)),(min(x['death_y'] for x in v),max(x['death_y'] for x in v)))
    print('grid',Counter((math.floor(x['death_x']/500),math.floor(x['death_y']/500)) for x in v).most_common(5))
    print('hero range',(min(x['estimated_hero_distance_cm'] for x in v if 'estimated_hero_distance_cm' in x),median(x['estimated_hero_distance_cm'] for x in v if 'estimated_hero_distance_cm' in x),max(x['estimated_hero_distance_cm'] for x in v if 'estimated_hero_distance_cm' in x)))
    print('pos16',[(x['round'],x['died'],x['os_delta_MiB']) for x in v if x.get('os_delta_MiB',0)>8],'remaining',min(x['os_delta_MiB'] for x in v if 'os_delta_MiB' in x),max((x['os_delta_MiB'] for x in v if 'os_delta_MiB' in x and x['os_delta_MiB']<8),default=None))
    for x in v:
        if x['round']==5 and x['died']==7317:print('focal',x)


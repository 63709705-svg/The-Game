"""Verify RL_003 from official chest/health receipts, native speed and 20-tick displacement."""
import argparse
import json
from math import hypot
from pathlib import Path

from verify_build import load
from verify_companion import near
from verify_imprint import events, one, ordered, require
from verify_relic_chests import native_pick

THRESHOLDS = (60, 40, 20)
WALK_STAGES = ('baseline','acquired','down60','down40','down20','up20','up40','up60','full')
PERCENT = dict(baseline=0, acquired=0, down60=7, down40=14, down20=21,
               up20=14, up40=7, up60=0, full=0, restart=0)
SHARED = {'RISK_WALK','RISK_HIT','RISK_HEAL','RISK_STRIDE','HERO_REGEN','HIT_RESOLVED',
          'DAMAGE_APPLIED','TRAINING_LOCK','CHEST_END','RELIC_POOL','CHOICE_INPUT_SYNC','RELIC_ACQUIRED'}

def bonus(hp, maximum, held):
    if not held:
        return 0
    return sum(7 for bound in THRESHOLDS if hp*100 <= maximum*bound)

def chest(rows, viewer, size):
    panel = one(rows,'RISK_PANEL',seat=viewer)
    target = 'RL_003' if viewer==1 else 'RL_014'
    reward = panel['reward']
    opened = one(rows,'CHEST_END',round=1,id=panel['chest'],source='natural',outcome='opened')
    pool = one(rows,'RELIC_POOL',round=1,reward=reward,player=viewer,source='natural',chest=panel['chest'])
    click = native_pick(rows,viewer,reward)
    grant = one(rows,'RELIC_ACQUIRED',round=1,reward=reward,player=viewer,option=target,origin='choice')
    require(panel['wanted']==click['option']==target and pool['options']==panel['cards']
            and target in panel['cards'].split(',') and len(events(rows,'RELIC_ACQUIRED'))==size,
            'Incorrect native panel, acquisition or duplicates')
    ordered(opened,pool,panel,click,grant)
    return target

def hits(rows, seat, size):
    marks = events(rows,'RISK_HIT',seat=seat)
    expected_labels = [part+str(t) for t in THRESHOLDS for part in ('above','exact','below')]
    if size==2:
        expected_labels += ['same_prep','same_heal_hit','restart_low']
    require([m['stage'] for m in marks]==expected_labels,'Unexpected sequence of test hits')
    result=[]
    for m in marks:
        rn,key = m['round'],m['key']
        a=one(rows,'HIT_RESOLVED',round=rn,key=key,source=m['enemy'],target=seat,kind='melee')
        h=one(rows,'DAMAGE_APPLIED',round=rn,key=key,source=m['enemy'],target=seat,kind='melee')
        ordered(a,h,m)
        hp0,hp1,cap,raw=(float(m[k]) for k in ('before','after','max','raw'))
        near(h['before'],hp0,.005,'native HP before')
        near(h['actual'],hp1,.005,'native HP after')
        near(hp0-hp1,raw,.0001,'raw unarmored melee')
        held=seat==1 and rn=='1'
        require(int(m['held'])==int(held) and float(m['road'])==0 and hp1>0,'Unexpected owner, road, or death')
        pre,post=bonus(hp0,cap,held),bonus(hp1,cap,held)
        near(m['speed0'],200*(1+pre/100),.006,'pre-hit speed')
        near(m['speed1'],200*(1+post/100),.006,'same-tick post-hit speed')
        result.append(dict(stage=m['stage'],tick=int(m['tick']),hp0=hp0,hp1=hp1,
                           before_pct=pre,after_pct=post,speed=float(m['speed1'])))
    for i,t in enumerate(THRESHOLDS):
        group=result[i*3:i*3+3]
        require([m['hp1'] for m in group]==[t+1,t,t-1] and len({m['tick'] for m in group})==1
                and all(a['hp1']==b['hp0'] for a,b in zip(group,group[1:])),'Missing same-tick threshold contacts')
    return result

def recovery(rows,seat,size):
    baseline=one(rows,'RISK_HIT',stage='below20',seat=seat)
    end=one(rows,'RISK_HIT',stage='same_prep',seat=seat) if size==2 else None
    marks=events(rows,'RISK_HEAL',seat=seat,round=1)
    grants=events(rows,'HERO_REGEN',player=seat,round=1)
    require(len(marks)==len(grants)>0,'Missing production healing receipt')
    out=[]
    previous=float(baseline['after'])
    for h,m in zip(grants,marks):
        ordered(h,m)
        hp0,hp1,cap,speed=(float(v) for v in (h['before'],h['after'],m['max'],m['speed']))
        near(m['hp'],hp1,.0005,'native recovery HP')
        near(hp1,min(hp0+4,cap),.00001,'four HP regen with cap')
        expected=bonus(hp1,cap,seat==1)
        near(speed,200*(1+expected/100),.006,'speed immediately after heal')
        require(h['tick']==m['tick'] and float(m['road'])==0 and int(m['held'])==int(seat==1),'Unverified healing source')
        if end and m['_index']>end['_index']:
            continue
        near(hp0,previous,.0001,'healing must proceed through all prior HP')
        out.append(dict(tick=int(m['tick']),hp0=hp0,hp1=hp1,percent=expected,speed=speed))
        previous=hp1
    require(out[-1]['hp1']==100 and all(b['tick']-a['tick']==20 for a,b in zip(out,out[1:])),'Incomplete healing')
    if size==2:
        same=one(rows,'RISK_HIT',stage='same_heal_hit',seat=seat,before='23.00000000',after='19.00000000')
        m=one(rows,'RISK_HEAL',seat=seat,tick=same['tick'],hp='23.00000000')
        ordered(end,m,same)
    return out

def walking(rows,label,seat):
    samples=events(rows,'RISK_WALK',stage=label,seat=seat)
    require([int(r['n']) for r in samples]==list(range(21)),'Missing movement samples')
    t=int(samples[0]['tick'])
    require([int(r['tick']) for r in samples]==list(range(t,t+21)),'Walk did not cover one full second')
    held=seat==1 and label not in ('baseline','restart')
    pct=PERCENT[label] if held else 0
    sp=200*(1+pct/100)
    for r in samples:
        require(int(r['held'])==int(held) and float(r['road'])==0
                and bonus(float(r['hp']),float(r['max']),held)==pct,'Wrong tier/owner inside the window')
        near(r['speed'],sp,.006,'native move speed')
    start,finish=samples[0],samples[-1]
    dx=float(finish['x'])-float(start['x'])
    dy=float(finish['y'])-float(start['y'])
    near(dx,sp,.10,'one second forward distance')
    near(dy,0,.02,'lateral displacement')
    require(all(float(a['x'])<float(b['x']) for a,b in zip(samples,samples[1:])),'Stationary frame in measured walk')
    if label in ('baseline','acquired','full'):
        require(float(start['hp'])==float(start['max'])==100,'Full HP baseline')
    if label=='restart':
        near(start['hp'],19,0,'Reopened low-HP build')
    return dict(hp=float(start['hp']),end_hp=float(finish['hp']),speed=float(start['speed']),
                distance_cm=round(hypot(dx,dy),5),percent=pct,from_tick=t,to_tick=t+20)

def verify(folder,suite):
    folder=Path(folder)
    size={'riskstridesolo':1,'riskstridepair':2}[suite]
    logs=sorted(folder.glob('lua_player??_*.log'))
    require(len(logs)==size,'Missing client log')
    prior=None
    report=dict(passed=True,room=folder.name,suite=suite,choices={},stages={},hits={},heals={})
    for viewer,path in enumerate(logs,1):
        rows=load(path,suite.upper())
        end=one(rows,suite.upper()+'_END',failures=0,owners=size)
        rows=[r for r in rows if r['_index']<=end['_index']]
        require(rows[0]['client']==str(viewer) and rows[0]['run']==folder.name and not events(rows,'CHEST_FIXTURE_POOL'),'Wrong room')
        report['choices'][str(viewer)]=chest(rows,viewer,size)
        for seat in range(1,size+1):
            key=str(seat)
            report['hits'][key]=hits(rows,seat,size)
            report['heals'][key]=recovery(rows,seat,size)
            for label in WALK_STAGES+(('restart',) if size==2 else ()):
                report['stages'].setdefault(label,{})[key]=walking(rows,label,seat)
            if size==2:
                finish=one(rows,'TRAINING_LOCK',round=1,outcome='loss',reason='all_down')
                fresh=one(rows,'RISK_HIT',round=2,stage='restart_low',seat=seat,held=0)
                ordered(finish,fresh,one(rows,'RISK_WALK',round=2,stage='restart',seat=seat,n=0))
        current=[{k:v for k,v in r.items() if k not in ('_index','client')} for r in rows if r['event'] in SHARED]
        require(prior is None or current==prior,'Peers differ on native walk, hits, healing, or receipt')
        prior=current
    report['shared_events']=len(prior)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('suite',choices=('riskstridesolo','riskstridepair'))
    p.add_argument('folder',type=Path)
    p.add_argument('--out',type=Path)
    a=p.parse_args()
    result=json.dumps(verify(a.folder,a.suite),ensure_ascii=False,indent=2)
    if a.out: a.out.write_text(result+'\n',encoding='utf8')
    print(result)
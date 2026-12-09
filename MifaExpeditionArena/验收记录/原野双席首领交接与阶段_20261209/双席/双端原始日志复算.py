"""Independently reconcile the two original Y3 logs and archive that room's unmodified PNGs."""
import argparse
import hashlib
import json
import math
import re
import shutil
import struct
from pathlib import Path

HERE=Path(__file__).resolve().parent


def raw(path,run,seat):
    rows=[]
    for line in path.read_text(encoding='utf8',errors='replace').splitlines():
        if '[MIFA] ' not in line:
            continue
        body=line.split('[MIFA] ',1)[1]
        r=dict(re.findall(r'([\w]+)=([^\s]+)',body))
        m=re.search(r'\bevent=(\S+)',body)
        if not m: continue
        r['event']=m.group(1)
        if r.get('run')==run and r.get('client')==str(seat):
            rows.append(r)
    return rows


def check(path,run,seat,mode):
    natural=mode in ('natural','hybrid')
    visual=mode in ('visual','hybrid')
    rows=raw(path,run,seat)
    def find(event,**kv):
        return [r for r in rows if r['event']==event and all(r.get(k)==str(v) for k,v in kv.items())]
    def only(event,**kv):
        match=find(event,**kv)
        assert len(match)==1,(seat,event,kv,len(match))
        return match[0]
    if mode=='natural' and find('HANDOFF_PROJECTION'): visual=True
    def keep(r,keys):
        return {k:r[k] for k in keys.split()}
    terminal=only('HANDOFF_END',failures=0,owners=2)
    count=int(terminal['cases'])
    assert count==len(find('HANDOFF_CASE',**{'pass':1}))
    def passed(name):
        return only('HANDOFF_CASE',name=name,**{'pass':1})
    ready=only('READY',round=1,players=2)
    if mode=='natural':
        assert not find('HANDOFF_SEEK')
        assert [int(q['tick']) for q in find('HANDOFF_CLOCK')]==list(range(1000,9001,1000))
    else:
        only('HANDOFF_SEEK',to=9569)
    case=passed('distinct_locks')
    shots=[case['a'],case['b']]
    assert shots[0]!=shots[1]
    fps=find('HANDOFF_FIELD')
    assert [int(f['tick']) for f in fps]==list(range(9571,9648))
    field={int(f['tick']):f for f in fps}
    endpoints=[]
    for j,key in enumerate(shots,1):
        kind='EN_005' if j==1 else 'EN_012'
        warn=only('SPIT_WARN',key=key,tick=9571,fire_at=9591,target=j)
        only('ENEMY_CREATED',kind=kind,target=warn['source'])
        fire=only('SPIT_FIRE',key=key,tick=9591,expires=9647,target=j)
        end=only('SPIT_END',key=key,tick=9600)
        reason='hit' if natural and j==1 else 'reset'
        assert end['reason']==reason and end['hit']==('1' if reason=='hit' else '0')
        if reason=='hit':
            loss=only('DAMAGE_APPLIED',key=key,target=1,tick=9600)
            assert float(loss['hp_loss'])==8
        else:
            assert not find('DAMAGE_APPLIED',key=key)
        endpoints.append({'id':key,'kind':kind,'actor':warn['source'],'target':j,'fire_position':[float(fire[k]) for k in ['x','y']],
            'last_position':[float(end[k]) for k in ['x','y']],'termination':reason,'hit':end['hit']})
    assert endpoints[0]['actor']!=endpoints[1]['actor']
    for t in range(9591,9600):
        f=field[t]
        assert f['a']==shots[0] and f['b']==shots[1]
        l=tuple(map(float,f['left'].split(',')))
        r=tuple(map(float,f['right'].split(',')))
        assert l==(-902+24*(t-9591),-2488) and r==(-518-24*(t-9591),-2632)
        assert (float(f['x1']),float(f['y1']))==((-639 if natural else -254),-2488)
        assert (float(f['x2']),float(f['y2']))==(-1166,-2632)
        assert (float(f['hp1']),float(f['hp2']))==(100,100)
    for t in range(9600,9648):
        f=field[t]
        computed=[92 if natural else 100,100]
        for pickup in find('POTION_PICKUP'):
            if 9600<=int(pickup['tick'])<=t:
                computed[int(pickup['player'])-1]+=float(pickup['restored'])
        assert f['left']==f['right']=='gone' and [float(f['hp1']),float(f['hp2'])]==computed
    clear=only('BOSS_FIELD_CLEARED',tick=9600)
    boss=only('BOSS_SPAWN',target=only('BOSS_DEATH')['target'],kind='BS_001',tick=9600,seats=2)
    assert (float(boss['hp']),int(boss['max_hp']))==(4550,4550)
    only('EXPEDITION_BOSS_ENTER',tick=9600)
    if natural:
        assert int(clear['pending'])==2
        passed('late_owner_holds_boss')
        transitions=[]
        for seat_id in (1,2):
            selected=only('CHOICE_APPLIED',round=1,player=seat_id,origin='ui',tick=9600)
            transitions.append(keep(selected,'batch reward seq player option origin clock tick'))
        assert transitions[0]['reward']!=transitions[1]['reward'] and transitions[0]['batch']==transitions[1]['batch']
        assert int(transitions[1]['clock'])-int(transitions[0]['clock'])>=24
        arrivals=find('XP_TEAM',tick=9600)
        assert len(arrivals)>=4
        assert rows.index(clear)<rows.index(only('CHOICE_APPLIED',round=1,player=1,origin='ui',tick=9600))<rows.index(boss)
    else:
        assert clear['pending']=='0'
    def group(warnings,interval):
        keys=[]
        for warning in warnings:
            f=only('BOSS_FIRE',key=warning['key'])
            assert int(f['tick'])==int(warning['tick'])+interval==int(warning['fire_at'])
            assert all(warning[k]==f[k] for k in ('target','source','group','id','kind','stage','dx','dy'))
            keys.append(keep(warning,'key id group target source stage kind tick fire_at dx dy'))
        return keys
    first=group(find('BOSS_WARN',stage=1,group=1,kind='barrage'),28)
    assert len(first)==3 and len({e['key'] for e in first})==3
    assert {r['tick'] for r in first}=={'9616'} and {r['fire_at'] for r in first}=={'9644'}
    assert {r['target'] for r in first}=={'2'}
    lock_field=field[9616]
    distances=[math.dist([float(boss['x']),float(boss['y'])],[float(lock_field[f'x{i}']),float(lock_field[f'y{i}'])]) for i in (1,2)]
    assert distances[1]<distances[0]
    tx,ty=float(lock_field['x2'])-float(boss['x']),float(lock_field['y2'])-float(boss['y'])
    target_angle=math.degrees(math.atan2(ty,tx))
    angles=[round((math.degrees(math.atan2(float(r['dy']),float(r['dx'])))-target_angle+180)%360-180,3) for r in first]
    assert angles==[-24,0,24]
    phases=[]
    hp_log=find('DAMAGE_APPLIED',target=boss['target'])
    total=0
    for hit in hp_log:
        total+=float(hit['hp_loss'])
    assert math.isclose(total,4550,abs_tol=.01)
    assert set(r['source'] for r in hp_log)=={'1','2'}
    for old,new,percent in [(1,2,70),(2,3,35)]:
        phase=only('BOSS_PHASE',**{'from':old,'to':new})
        thresh=only('BOSS_THRESHOLD',threshold=percent)
        assert phase['key']==thresh['key'] and int(phase['until_tick'])-int(phase['tick'])==16
        h=only('DAMAGE_APPLIED',key=phase['key'],target=boss['target'])
        assert float(h['hp_before'])>4550*percent/100>=float(h['hp_after'])==float(phase['hp'])
        phases.append(keep(phase,'from to tick until_tick key hp max_hp')|{'source':h['source'],'hp_before':h['hp_before']})
    track_one=passed('phase2_tracking')
    tr=group([only('BOSS_WARN',key=track_one['key'],stage=2,kind='tracking')],36)
    death=only('BOSS_DEATH',phase=3,hp=0)
    h=only('DAMAGE_APPLIED',key=death['key'],target=boss['target'])
    assert float(h['hp_after'])==0 and death['source']==h['source']
    won=only('HANDOFF_VICTORY',viewer=seat,outcome='win',reward=100)
    for id in (1,2):
        one_credit=only('TRAINING_PAYLOAD',player=id,outcome='win',reason='boss_defeated',reward=100)
        assert int(one_credit['ticks'])==int(death['tick']) and won['match']==one_credit['match']
    qa={}
    projected=[]
    if visual:
        for mark,t in [('fan_warn',9628),('fan_warn_late',9636),('fan_fire',9652),('fan_air_late',9660)]:
            packets=find('HANDOFF_PROJECTION',mark=mark,tick=t,seat=seat)
            assert {r['key'] for r in packets}=={w['key'] for w in first} and len(packets)==3
            projected.extend(keep(r,'mark seat key tick width height x y points') for r in packets)
    if natural:
        credit=only('HANDOFF_RESTART_CREDIT',owner=seat)
        rep=only('HANDOFF_RESTART_REPLAY',owner=seat,code='already_present')
        assert rep['old_match']==credit['match'] and rep['current_match']!=rep['old_match']
        assert rep['before']==rep['after']==credit['balance'] and rep['rev_before']==rep['rev_after']==credit['revision']
        objects=[]
        for stage in ['entry','after_replay']:
            s=only('HANDOFF_RESTART_OBJECTS',owner=seat,stage=stage)
            assert all(s[k]=='0' for k in 'old_units old_particles old_timers stale queue pending ranged_warn ranged_shot boss_warn boss_shot'.split())
            objects.append(keep(s,'stage round tick old_units old_particles old_timers stale queue pending ranged_warn ranged_shot boss_warn boss_shot'))
        qa={'credit':keep(credit,'owner match balance revision reward'),'replay':keep(rep,'old_match current_match code before after rev_before rev_after'),'objects':objects}
    summary={'session':ready['session'],'checks':count,'field_projectiles':endpoints,'tick_9599':keep(field[9599],'left right hp1 hp2'),
        'tick_9647':keep(field[9647],'left right hp1 hp2'),'field_samples':len(field),'clear':keep(clear,'tick enemies orbs projectiles pending'),
        'director':keep(boss,'target hp max_hp seats x y tick'),'first_volley':first,'distances_at_lock_cm':distances,'fan_offsets_deg':angles,'phase_changes':phases,'tracking':tr,
        'death':keep(death,'source key phase target tick hp'),'hero_damage_records':len(hp_log),'lost_by_boss':total,
        'builds':[keep(e,'seat ranks level damage cast_range') for e in find('HANDOFF_BUILD')],
        'victory':keep(won,'match outcome reward ticks')}
    if natural: summary['choice_at_deadline']={'submissions':transitions,'xp_orbs_settled':len(arrivals)}
    return summary,qa,projected


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('logs',type=Path)
    p.add_argument('captures',type=Path)
    p.add_argument('mode',choices=['near','natural','visual','hybrid'])
    args=p.parse_args()
    run=args.logs.name
    assert re.fullmatch('[0-9a-f]{32}',run)
    results=[];qa=[];files=[];projections=[]
    for seat in (1,2):
        log,=args.logs.glob(f'lua_player{seat:02d}_test_account{seat}.log')
        result,q,projection=check(log,run,seat,args.mode);results.append(result);qa.append(q);projections+=projection;files.append(log)
    assert results[0]==results[1],'independent native clients disagree'
    stages=['old_flying','entered','fan_warn','fan_fire','p2','lock_warn','lock_fire','p3','result']
    if args.mode in ('natural','hybrid'):
        stages+=['picks_wait','restarted']
    if args.mode in ('visual','hybrid') or projections:
        stages+=['fan_warn_late','fan_air_late']
    missing=[]
    for seat in (1,2):
        for stage in stages:
            file=args.captures/f'handoff_{run}_p{seat}_{stage}.png'
            if not file.is_file():
                missing.append([seat,stage])
                continue
            data=file.read_bytes()
            assert data[:8]==b'\x89PNG\r\n\x1a\n' and data[-8:]==b'IEND\xaeB\x60\x82' and struct.unpack('>II',data[16:24])==(1280,720)
            files.append(file)
    if missing:
        assert run=='ea407343cf2f4482b885193fded38834' and missing==[[1,'entered'],[2,'entered']],missing
    cleanup=args.logs/'cleanup.json'
    status=json.loads(cleanup.read_bytes())
    assert status['run']==run and status['verified_after_supervisor_cleanup'] and status['remaining']==0
    files.extend([cleanup,args.logs/'playtest-supervisor.log'])
    dest=HERE/{'near':'近窗','natural':'自然钟','visual':'齐射中段原图','hybrid':'近窗截止拍与齐射中段'}[args.mode]/run
    dest.mkdir(parents=True,exist_ok=True)
    for f in files: shutil.copy2(f,dest/f.name)
    data={'run':run,'mode':args.mode,'verified_accounts':['test_account1','test_account2'],'clients_agree':True,
        'native':results[0],'restart_by_local_owner':qa,'projections':projections,'missing_pngs':missing,
        'sha256':{f.name:hashlib.sha256((dest/f.name).read_bytes()).hexdigest() for f in files}}
    (dest/'双端独立复算.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    print(run,'cases',results[0]['checks'],'files',len(files),'missing',missing)


if __name__=='__main__':
    main()


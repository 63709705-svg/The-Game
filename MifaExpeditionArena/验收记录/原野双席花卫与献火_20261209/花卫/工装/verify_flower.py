"""Check both native logs without relying on the in-map PASS marker alone."""
import argparse
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

def events(file, run, seat):
    rows=[]
    for line in file.read_text(encoding='utf-8',errors='replace').splitlines():
        if '[MIFA] ' not in line: continue
        fields=dict(re.findall(r'([\w]+)=([^\s]+)',line.split('[MIFA] ',1)[1]))
        if fields.get('run')==run and fields.get('client')==str(seat): rows.append(fields)
    return rows

def verify(folder,owners=2,quick=False):
    def require(value,msg):
        if not value: raise ValueError(msg)
    run=folder.name
    clients=[]
    assert owners in (1,2)
    for seat in range(1,owners+1):
        file,=folder.glob(f'lua_player{seat:02d}_*.log')
        data=events(file,run,seat)
        def rows(event_name,**kv):
            return [r for r in data if r.get('event')==event_name and all(r.get(k)==str(v) for k,v in kv.items())]
        def one(event_name,**kv):
            matches=rows(event_name,**kv)
            require(len(matches)==1,(seat,event_name,kv,len(matches)))
            return matches[0]
        case=lambda n:one('FLOWER_CASE',name=n,**{'pass':1})
        end=one('FLOWER_END',failures=0,owners=owners)
        require(int(end['cases'])==len(rows('FLOWER_CASE',**{'pass':1})),'end case count')
        for st,at in ((1,0),(2,2400),(3,4800)):
            record=one('EXPEDITION_STAGE',stage=st)
            require(int(record['from'])==at and (st==1 or quick and st==2 or int(record['tick'])==at),'director stage')
        clock=one('FLOWER_CLOCK',seek=int(quick),director='ordinary')
        if quick:
            one('FLOWER_DIAGNOSTIC_SEEK',to=4790)
        else:
            require(not rows('FLOWER_DIAGNOSTIC_SEEK'),'unexpected clock seek')
        src=case('real_stage_three');actor=src['actor']
        created=one('ENEMY_CREATED',target=actor,kind='EN_012')
        require(float(created['hp'])==40,'native flower health')
        for participant in range(1,owners+1):
            require(rows('ENEMY_TARGET',enemy=actor,player=participant,kind='EN_012'),'actual owner target change')
        spawn=one('EXPEDITION_SPAWN',actor=actor,selected='EN_012',stage=3,sentry_alive=0)
        require(int(spawn['ranged_alive'])<int(spawn['ranged_cap']) and int(spawn['tick'])>=4800,'ranged slot')
        require(any(int(x['tick'])>int(spawn['tick']) and int(x['actor'])>0 for x in rows('EXPEDITION_SPAWN',sentry_alive=1,selected='EN_005')),'single at next ranged slot')
        case('explicit_second_rejected');case('director_sentry_cap')
        selected=one('FLOWER_BOUNDARY_SELECTED')
        require(float(selected['abs_error_cm'])<.000002,'representable inner edge')
        edge_samples=rows('FLOWER_BOUNDARY',axis=selected['axis'],frame=5)
        for d,expect in [(759.999,1),(760.001,0),(760.999,0),(761.000,0),(761.001,0)]:
            s=[r for r in edge_samples if abs(float(r['requested'])-d)<1e-8]
            require(s and all(int(r['aim'])==expect and (float(r['square_delta'])<=0)==bool(expect) for r in s),'physical edge '+str(d))
        if not quick:
            for d,yes in [('759.999',1),('760.000',1),('760.001',0),('761.000',0)]:
                one('FLOWER_EXACT_GEOMETRY',distance=d,aim=yes)
        position={}
        tests=[('lock1',760,'clear'),('range_761',761,'clear'),('relock1',760,'clear'),('rock_cancel',None,'rock'),('far1',761,'clear')]
        if owners==2:
            tests += [('far2',960,None),('edge2',761,'clear'),('lock2',760,'clear'),('p2_range_761',761,'clear'),('p2_rock_cancel',None,'rock')]
        for name,dist,block in tests:
            v=one('FLOWER_PLACE',stage=name)
            require((block is None or v['obstruction']==block) and (float(v['dist'])<760 if dist is None else abs(float(v['dist'])-dist)<.1),('placement',name))
            position[name]=v
        cancel_names=('range_761','rock_cancel') if owners==1 else ('range_761','rock_cancel','p2_range_761','p2_rock_cancel')
        for name in cancel_names:
            cancel=case(name)
            w=one('SPIT_WARN',source=actor,key=cancel['key'],target=2 if name.startswith('p2_') else 1)
            c=one('SPIT_WARN_CANCEL',source=actor,key=w['key'],reason='out_of_sight')
            require(int(c['tick'])-int(w['tick'])==30 and not rows('SPIT_FIRE',key=w['key']),'cancel edge')
        far=case('both_outside' if owners==2 else 'sole_outside');a,b=int(far['from']),int(far['until_tick'])
        require(b-a>=110 and not any(a<int(v['tick'])<=b for k in ('SPIT_WARN','SPIT_FIRE') for v in rows(k,source=actor)),'both outside')
        def projectile(key,target,expected_loss=8):
            w=one('SPIT_WARN',source=actor,target=target,key=key);f=one('SPIT_FIRE',source=actor,target=target,key=key)
            h=one('SPIT_END',source=actor,target=target,key=key,reason='hit',hit=target)
            damage=one('DAMAGE_APPLIED',source=actor,target=target,key=key,kind='ranged')
            require(int(f['tick'])-int(w['tick'])==30 and int(f['speed'])==24 and int(f['expires'])==int(f['tick'])+56,'windup and projectile')
            before,after=Decimal(damage['hp_before']),Decimal(damage['hp_after'])
            loss=before-after
            require(Decimal(damage['raw'])==8 and loss>0 and Decimal(damage['hp_loss'])==loss and (expected_loss is None or loss==expected_loss) and damage['tick']==h['tick'],'ticketed native damage')
            return {'key':key,'warn':int(w['tick']),'fire':int(f['tick']),'hit':int(h['tick']),
                    'target_seat':target,'raw':8,'armor':float(damage['armor']),'hp_before':float(before),'hp_after':float(after),'hp_loss':float(loss)}
        shot={}
        for target in range(1,owners+1):
            hit=case('native_hp_p'+str(target));shot[target]=projectile(hit['key'],target)
            require(float(hit['before'])-float(hit['after'])==8,'native health')
        pause=case('paused_shot');res=case('same_shot_resumed');resumed=projectile(res['key'],owners,None)
        require(res['key']==pause['key'] and pause['tick1']==pause['tick2'] and pause['x1']==pause['x2'] and pause['y1']==pause['y2'] and int(pause['frames'])>=50 and resumed['fire']<=int(pause['tick1'])<resumed['hit'],'pause')
        one('CHEST_END',id=pause['chest'],outcome='opened',source='natural')
        batch='r1.chest.'+pause['chest']
        own_button=one('CHOICE_NATIVE_PROBE',source=seat,batch=batch)
        require(own_button['button']==own_button['resolved'],'owner card widget')
        for member in range(1,owners+1):
            one('CHOICE_INPUT_SYNC',source=member,batch=batch,origin='ui',accepted=1)
        root=case('rooted')
        require(int(root['moving'])==0 and float(root['max_cm'])==0 and root['native']==src['native'],'rooted')
        death=case('native_death_once');orb=one('XP_ORB_DROP',source=actor,kind='EN_012',amount=6)
        require(len(rows('XP_ORB_DROP',source=actor))==1 and len(rows('XP_TEAM',id=orb['id']))==1,'exactly one drop and credit')
        killed=one('UNIT_DIED',team='enemy',target=actor,deaths=1)
        require(killed['source']=='1' and killed['tick']==orb['tick'],'flower death before shard')
        xp=one('XP_TEAM',id=orb['id'],base=6,gained=6)
        read=case('unique_six_xp');own=one('FLOWER_OWNER',viewer=seat,actor=actor,orb=orb['id'])
        require(death['id']==orb['id']==read['id'] and int(read['after'])-int(read['before'])==6 and int(own['xp'])==int(read['after']),'unique XP')
        cancellations={name:{field:case(name)[field] for field in ('key','warn','cancel')} for name in cancel_names}
        clients.append(dict(seat=seat,file=file.name,sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
                            game_cases=int(end['cases']),actor=actor,native=src['native'],spawn_tick=spawn['tick'],
                            point=spawn['point'],home=[src['x'],src['y']],cancels=cancellations,far_ticks=b-a,
                            first_hit=shot,pause_tick=int(pause['tick1']),paused_shot=resumed,
                            root_samples=int(root['samples']),max_motion_cm=float(root['max_cm']),orb=orb['id'],xp=int(xp['gained'])))
    if owners==2:
        for key in ('actor','native','spawn_tick','point','home','cancels','first_hit','pause_tick','paused_shot','orb','xp'):
            require(clients[0][key]==clients[1][key],'peer mismatch '+key)
    cleanup=json.loads((folder/'cleanup.json').read_text(encoding='utf-8-sig'))
    require(cleanup.get('verified_after_supervisor_cleanup') is True and cleanup.get('remaining')==0,('cleanup',cleanup))
    return {'passed':True,'native_clients':owners,'uninterrupted_battle_clock':not quick,'run':run,'clients':clients,'cleanup':cleanup}

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('room',type=Path);ap.add_argument('--write',action='store_true');ap.add_argument('--owners',type=int,choices=(1,2),default=2);ap.add_argument('--quick',action='store_true')
    args=ap.parse_args()
    result=verify(args.room,args.owners,args.quick)
    text=json.dumps(result,ensure_ascii=False,indent=2)
    if args.write: (args.room/('flower_diagnostic_verified.json' if args.quick else 'flower_verified.json')).write_text(text,encoding='utf-8')
    print(text)

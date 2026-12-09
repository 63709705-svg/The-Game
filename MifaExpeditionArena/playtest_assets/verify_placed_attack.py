"""Reconcile the preplaced-unit probe with process QPC, native entities and exit receipts."""
from pathlib import Path
from statistics import median
from bisect import bisect_right
import argparse,csv,json,math,sys
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parent),str(Path.cwd()/'MifaExpeditionArena'),str(Path.cwd()/'MifaExpeditionArena/playtest_assets')]
from verify_choices import events,one,read_native,require
PHASES=('camp_idle','camera_only','out_of_range','before_attack','near_1','rest_1','near_2','rest_2','near_3','final_quiet')
def q(row):return int(row['counter_ns'])/1e9
def clean(row):return {k:v for k,v in row.items() if k not in ('client','mode','run','round','_index','tick')}
def verify(folder):
    logfile,=folder.glob('lua_player01_*.log')
    rows=read_native(logfile)
    identity=one(rows,'PLACED_IDENTITY')
    arm=identity['arm']; run=identity['run']
    end=one(rows,'LIFETIME_END',owners=1,failures=0)
    require(run==end['run'] and arm in ('normal','disabled'),'invalid arm or run')
    require(int(identity['source'])==1 and int(identity['key'])==134218426 and int(identity['owner'])==1 and
            int(identity['active_hero'])!=1 and int(identity['common'])==134239426,'wrong source identity')
    target=json.loads((folder/'performance/target.json').read_text(encoding='utf-8'))
    cleanup=json.loads((folder/'cleanup.json').read_text(encoding='utf-8'))
    with (folder/'performance/process.csv').open(encoding='utf-8-sig') as f:samples=list(csv.DictReader(f))
    require(cleanup['run']==target['run']==run and cleanup['pid']==target['pid'] and target['creation_filetime']>0
        and cleanup['remaining']==0 and cleanup['verified_after_supervisor_cleanup'] and {int(x['pid']) for x in samples}=={target['pid']},'process identity or cleanup')
    samples=[(float(x['qpc_s']),int(x['private_B'])/2**20,int(x['working_set_B'])/2**20) for x in samples]
    steps=[dict(start_qpc=a[0],end_qpc=b[0],seconds=b[0]-a[0],private_MiB=b[1]-a[1],working_set_MiB=b[2]-a[2]) for a,b in zip(samples,samples[1:])]
    checkpoints=events(rows,'PLACED_BEGIN')
    entry=events(rows,'PLACED_IN_VIEW')
    visible_probe='in_view' in one(rows,'PLACED_POSE',phase='camp_idle')
    require((len(entry)==1 and entry[0]['phase']=='camera_only') if visible_probe else not entry,'unmatched camera entry')
    require([r['phase'] for r in checkpoints]==list(PHASES) and [r['phase'] for r in events(rows,'PLACED_END')]==list(PHASES),'incomplete stage order')
    trace=[]; events_out=[]; quiet_previous=None
    for r in checkpoints:
        phase=r['phase'];t0=q(r);t1=q(one(rows,'PLACED_END',phase=phase));pose=one(rows,'PLACED_POSE',phase=phase)
        require(t1-t0+.002>=float(r['seconds']),'wall interval shorter than requested '+phase)
        require(int(pose['camp_panel'])==0 and int(pose['attack_banned'])==(int(identity['original_ban']) or arm=='disabled'),'unexpected visibility or suppression')
        distance=math.hypot(float(pose['focus_x'])-float(identity['x']),float(pose['focus_y'])-float(identity['y']))
        if visible_probe:
            require(pose['hero_banned']=='1' and (pose['in_view']=='1')==(phase!='camp_idle'),'camera carrier or projection '+phase)
            require((distance<170)==(phase!='camp_idle'),'unexpected camera focus in '+phase)
        else:
            require(distance>3000,'legacy probe camera left camp in '+phase)
        all_steps=[s for s in steps if t0<=s['start_qpc'] and s['end_qpc']<=t1]
        tail=[s for s in samples if max(t0,t1-4)<=s[0]<=t1]
        require(all_steps and len(tail)>=2,'insufficient process samples '+phase)
        steady=median(s[1] for s in tail);ws=median(s[2] for s in tail)
        part={'phase':phase,'requested_s':float(r['seconds']),'wall_seconds':t1-t0,'begin_qpc_s':t0,'end_qpc_s':t1,'pose':clean(pose),'tail_samples':len(tail),'tail_private_MiB':steady,'tail_working_set_MiB':ws,
              'tail_delta_from_previous_phase_MiB':None if quiet_previous is None else steady-quiet_previous,
              'largest_contained_private_step':max(all_steps,key=lambda s:s['private_MiB']),'contained_steps':all_steps}
        overlap=[s for s in steps if s['end_qpc']>=t0 and s['start_qpc']<=t1]
        part['largest_intersecting_private_step']=max(overlap,key=lambda sample:sample['private_MiB'])
        part['begin_bracket']=next((s for s in overlap if s['start_qpc']<=t0<s['end_qpc']),None)
        part['end_bracket']=next((s for s in overlap if s['start_qpc']<=t1<s['end_qpc']),None)
        quiet_previous=steady
        created=events(rows,'PLACED_TARGET',phase=phase);removed=events(rows,'PLACED_TARGET_END',phase=phase)
        if phase.startswith('near_') or phase=='out_of_range':
            require(len(created)==len(removed)==2 and {int(x['model']) for x in created}=={203042,101479}
                    and {x['target'] for x in created}=={x['target'] for x in removed} and
                    all(x['model_path']=='direct' for x in created),'actual unit models or counts incorrect '+phase)
        else: require(not created and not removed,'unexpected control target')
        byid={x['target']:x for x in created}
        for x in created:
            dist=math.hypot(float(x['x'])-float(identity['x']),float(x['y'])-float(identity['y']))
            require((phase=='out_of_range' and dist>1900) or (phase.startswith('near_') and 250<dist<600),'unmatched target position')
        part['targets']=[clean(x) for x in created];part['target_end']=[clean(x) for x in removed]
        for name in ('CAST_START','CAST_FIRE','PROJECTILE','HIT','DEATH'):
            for er in events(rows,'PLACED_'+name,phase=phase):
                ep=q(er)
                if name in ('HIT','DEATH'):require(er['watched']==er['target'] and er['target'] in byid,'unbound target callback')
                j=bisect_right(samples,(ep,float('inf'),float('inf')))
                events_out.append(dict(event=name,fields=clean(er),counter_qpc_s=ep,os_bracket=steps[j-1] if 0<j<len(samples) else None))
        trace.append(part)
    fixed_path={}
    if arm=='normal' and identity['original_ban']=='1':
        guard=one(rows,'SCENE_PLACED_ATTACK',placement=1,native=1,template=134218426,owner=1,attack_banned=1)
        hero,=[row for row in events(rows,'LIFETIME_CASE') if row.get('name')=='placed_player_spell_and_pickup']
        require(not events_out and all(target['alive']=='1' for phase in trace for target in phase['target_end']),
                'preplaced actor still fired or a matched target died while guarded')
        require(hero['pass']=='1' and hero['hits']==hero['deaths']=='1' and int(hero['hero_native'])!=1
                and int(hero['xp_after'])-int(hero['xp_before'])==4,'ordinary player spell/XP regression')
        cast=one(rows,'CAST_COMMITTED',key=hero['spell_key'],source=1,spell='SP_003')
        death=one(rows,'UNIT_DIED',key=hero['spell_key'],source=1,team='enemy',hits=1,deaths=1)
        require(death['target']==cast['target'],'ordinary target mismatch')
        fixed_path={'guard':clean(guard),'player_spell':clean(cast),'target_death':clean(death),'collected':clean(hero)}
    return {'run':run,'arm':arm,'camera':'verified_in_view' if visible_probe else 'camp_focus','view_entry':clean(entry[0]) if entry else None,'identity':clean(identity),'pid':target,'exit':cleanup,'phases':trace,'fixed_path':fixed_path,'native_events':sorted(events_out,key=lambda e:e['counter_qpc_s'])}
def pair(normal,disabled):
    a=verify(normal);b=verify(disabled)
    require(a['camera']==b['camera'],'camera protocols differ')
    require(a['arm']=='normal' and b['arm']=='disabled' and a['run']!=b['run'] and a['pid']['creation_filetime']!=b['pid']['creation_filetime'],'not two independent arms')
    for x,y in zip(a['phases'],b['phases']):
        require(x['phase']==y['phase'] and [(t['kind'],t['model'],t['hp'],t['x'],t['y']) for t in x['targets']]==[(t['kind'],t['model'],t['hp'],t['x'],t['y']) for t in y['targets']],'different target dosage')
    return {'normal':a,'disabled':b}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('normal',type=Path);p.add_argument('--disabled',type=Path);p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    result=pair(args.normal,args.disabled) if args.disabled else verify(args.normal)
    args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('verified '+str(args.out))


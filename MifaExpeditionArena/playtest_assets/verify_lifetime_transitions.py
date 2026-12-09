"""Check same-body death, revive, living idle and dead idle against counterbalanced corpse templates."""
import argparse
import json
from pathlib import Path
from statistics import median
import sys

PROJECT=next(p for p in Path(__file__).resolve().parents if (p/'verify_choices.py').is_file() and (p/'playtest_assets').is_dir())
ASSETS=PROJECT/'playtest_assets'
sys.path[:0]=[str(ASSETS),str(ASSETS.parent)]
from verify_choices import events, one, read_native, require
from verify_unit_lifetime import read_point
from verify_soak30 import read_csv
from verify_lifetime_substrates import cohort, CAPACITIES, save_csv

def verify(folder):
    identity=json.loads((folder/'performance/target.json').read_text('utf-8'))
    cleanup=json.loads((folder/'cleanup.json').read_text('utf-8'))
    rows=read_native(next(folder.glob('lua_player01_*.log')))
    samples=read_csv(folder/'performance/process.csv')
    run=one(rows,'LIFETIME_END',owners=1,failures=0)['run']
    require(run==identity['run']==cleanup['run'] and identity['pid']==cleanup['pid'] and cleanup['remaining']==0 and
            {int(r['pid']) for r in samples}=={identity['pid']},'Native room identity / exit mismatch')
    require(not any(events(rows,name) for name in ('XP_PICKUP','XP_ORB_DROP','TRAINING_SAVE_REQUEST','TRAINING_PAYLOAD')),'Unexpected progression or save activity')
    templates=events(rows,'TRANSITION_TEMPLATE')
    require(len(templates)==4 and len({r['key'] for r in templates})==4 and
            {(r['arm'],int(r['model']),float(r['keep']),r['clip']) for r in templates}==
            {(arm,model,5 if arm=='stock' else 1,'die') for arm in ('stock','trial') for model in (203042,101479)},'Native editor template readback mismatch')
    one(rows,'TRANSITION_WARM',deaths=96,credited=96)
    for case in ('all_transitions','original_handles_removed','create_remove_matched','no_account_change'):
        require(sum(e.get('name')==case and e.get('pass')=='1' for e in events(rows,'LIFETIME_CASE'))==1,'Missing case '+case)
    raw=[json.loads(s) for s in (folder/'performance/listener_regions.jsonl').read_text('utf-8').splitlines()]
    by_id={}
    for s in raw:
        key=int(s['block']),s['arm']
        require(key not in by_id and (s['pid'],s['run'],s['creation_filetime'])==(identity['pid'],run,identity['creation_filetime']) and s['stage']=='after','Snapshot identity mismatch')
        by_id[key]=s
    transitions=events(rows,'TRANSITION_STAGE')
    require([int(r['block']) for r in transitions]==list(range(1,37)),'Wrong stage count')
    def boundary(k,arm):
        point=read_point(rows,samples,k,arm,'after')
        s=by_id.get((k,arm))
        require(s is not None,'Missing regional receipt')
        low=int(one(rows,'LISTENER_REGION_BEGIN',block=k,arm=arm,stage='after')['counter_ns'])/1e9
        high=int(one(rows,'LISTENER_REGION_END',block=k,arm=arm,stage='after')['counter_ns'])/1e9
        valid=(s['status']=='sampled' and low<=s['scan_start_qpc_s']<=s['scan_end_qpc_s']<=min(high,point['end_qpc_s']-4))
        point['cap']=cohort(s) if valid else None
        return point

    windows=[]
    result=[]
    total_dead,expected_live=96,96
    for k,op in enumerate([None]+transitions):
        rep=0 if k==0 else (k-1)//6+1
        if op is None:
            arm='baseline'
        else:
            first,second=('stock','trial') if rep%2 else ('trial','stock')
            arm=['idle_alive','kill_'+first,'kill_'+second,'idle_dead','revive_'+second,'revive_'+first][(k-1)%6]
            used=0 if arm.startswith('idle') else 48
            delta=48 if arm.startswith('kill') else 0
            total_dead+=delta
            expected_live+=48 if arm.startswith('revive') else -delta
            require(op['arm']==arm and int(op['rep'])==rep and int(op['used'])==used and int(op['alive'])==expected_live and
                    int(op['dead'])==total_dead==int(op['credited']) and int(op['end_ns'])-int(op['start_ns'])>=5_000_000_000,'Stage workload/timer mismatch')
        point=boundary(k,arm)
        windows.append(point)
        if k:
            prior=windows[-2]
            paired=bool(point['cap'] and prior['cap'])
            item=dict(block=k,rep=rep,arm=arm,used=used,alive=expected_live,dead=total_dead,credited=total_dead,vitals_match=int(op['vitals_match']),
                      before_private_MiB=prior['private_MiB'],after_private_MiB=point['private_MiB'],
                      private_delta_MiB=point['private_MiB']-prior['private_MiB'],before_samples=prior['samples'],after_samples=point['samples'],
                      valid_region_pair=int(paired),work_s=(int(op['end_ns'])-int(op['start_ns']))/1e9)
            for cap in (*CAPACITIES,'all'):
                item[f'cap_{cap}_delta_MiB']=point['cap'][cap]-prior['cap'][cap] if paired else None
            result.append(item)
    differences=[]
    metrics=['private_delta_MiB']+[f'cap_{c}_delta_MiB' for c in (*CAPACITIES,'all')]
    for rep in range(1,7):
        arms={r['arm']:r for r in result if r['rep']==rep}
        for left,right in (('kill_stock','idle_alive'),('kill_trial','idle_alive'),('revive_stock','idle_dead'),('revive_trial','idle_dead'),
                           ('kill_trial','kill_stock'),('revive_trial','revive_stock')):
            row=dict(rep=rep,comparison=left+' - '+right)
            for m in metrics:
                row[m]=arms[left][m]-arms[right][m] if arms[left][m] is not None and arms[right][m] is not None else None
            differences.append(row)
        row=dict(rep=rep,comparison='trial cycle - stock cycle')
        for m in metrics:
            vals=[arms[a][m] for a in ('kill_trial','revive_trial','kill_stock','revive_stock')]
            row[m]=vals[0]+vals[1]-vals[2]-vals[3] if all(x is not None for x in vals) else None
        differences.append(row)
    first=boundary(37,'fresh_baseline')
    fresh=[]
    ops=events(rows,'CREATION_STAGE')
    require([int(r['block']) for r in ops]==list(range(38,62)),'Fresh stage count')
    inventory=events(rows,'INVENTORY_TEMPLATE')
    require(len(inventory)==4 and {(r['arm'],int(r['model']),int(r['enabled'])) for r in inventory}==
            {(arm,model,1 if arm=='stock' else 0) for arm in ('stock','light') for model in (203042,101479)},'Inventory enablement readback')
    require(all(int(r['items'])==0 for r in inventory if r.get('readback')=='pick'),'Native inventory contents')
    require(all(float(r['configured_bag'])==60 and float(r['configured_bar'])==6 for r in inventory),'Inventory template capacities')
    made=removed=0
    for i,r in enumerate(ops):
        k=i+38
        rep=i//6+1
        first_arm='stock' if rep in (1,4) else 'light'
        second_arm='light' if first_arm=='stock' else 'stock'
        order=['idle_empty','make_'+first_arm,'make_'+second_arm,'idle_live','remove_'+second_arm,'remove_'+first_arm]
        arm=order[i%6]
        made+=48 if arm.startswith('make') else 0
        removed+=48 if arm.startswith('remove') else 0
        require(r['arm']==arm and int(r['rep'])==rep and int(r['created'])==made and int(r['removed'])==removed and
                int(r['alive'])==made-removed and int(r['end_ns'])-int(r['start_ns'])>=5_000_000_000,'Fresh unit workload/timer')
        point=boundary(k,arm)
        valid=bool(first['cap'] and point['cap'])
        row=dict(block=k,rep=rep,arm=arm,alive=made-removed,created=made,removed=removed,
                 before_private_MiB=first['private_MiB'],after_private_MiB=point['private_MiB'],private_delta_MiB=point['private_MiB']-first['private_MiB'],
                 before_samples=first['samples'],after_samples=point['samples'],valid_region_pair=int(valid))
        for cap in (*CAPACITIES,'all'):
            row[f'cap_{cap}_delta_MiB']=point['cap'][cap]-first['cap'][cap] if valid else None
        fresh.append(row)
        first=point
    fresh_diffs=[]
    for rep in range(1,5):
        arms={r['arm']:r for r in fresh if r['rep']==rep}
        for left,right in (('make_stock','idle_live'),('make_light','idle_live'),('make_light','make_stock'),
                           ('remove_stock','idle_empty'),('remove_light','idle_empty'),('remove_light','remove_stock')):
            row=dict(rep=rep,comparison=left+' - '+right)
            for m in metrics:
                row[m]=arms[left][m]-arms[right][m] if arms[left][m] is not None and arms[right][m] is not None else None
            fresh_diffs.append(row)
        row=dict(rep=rep,comparison='light creation and removal - stock creation and removal')
        for m in metrics:
            vals=[arms[a][m] for a in ('make_light','remove_light','make_stock','remove_stock')]
            row[m]=vals[0]+vals[1]-vals[2]-vals[3] if all(x is not None for x in vals) else None
        fresh_diffs.append(row)
    return dict(run=run,pid=identity['pid'],exit=cleanup,templates=templates,inventory_templates=inventory,blocks=result,paired_deltas=differences,fresh=fresh,fresh_paired=fresh_diffs)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    result=verify(args.folder)
    args.out.mkdir(parents=True,exist_ok=True)
    save_csv(args.out/'同批单位分阶段.csv',result['blocks'])
    save_csv(args.out/'六轮成对差值.csv',result['paired_deltas'])
    save_csv(args.out/'新建静置撤壳逐阶段.csv',result['fresh'])
    save_csv(args.out/'新建与撤壳成对差值.csv',result['fresh_paired'])
    (args.out/'阶段实机复核.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n','utf-8')
    all_deltas=result['paired_deltas']+result['fresh_paired']
    for label in dict.fromkeys(r['comparison'] for r in all_deltas):
        rr=[r for r in all_deltas if r['comparison']==label]
        vals=[r['cap_16580608_delta_MiB'] for r in rr if r['cap_16580608_delta_MiB'] is not None]
        print(label,'region pairs',len(vals),'capacity median',round(median(vals),5) if vals else '-','data',vals,
              'private median',round(median(r['private_delta_MiB'] for r in rr),4))

if __name__=='__main__':
    main()


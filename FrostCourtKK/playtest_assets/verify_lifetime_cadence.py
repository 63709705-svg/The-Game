"""Check paired 1.5-second enemy reuse and corpse-template evidence in a single native game process."""
import argparse
import json
from pathlib import Path
from statistics import median
import sys
project=next(p for p in Path(__file__).resolve().parents if (p/'verify_choices.py').is_file() and (p/'playtest_assets').is_dir())
assets=project/'playtest_assets'
sys.path[:0]=[str(assets),str(assets.parent)]
from verify_choices import events,one,read_native,require
from verify_soak30 import read_csv
from verify_unit_lifetime import read_point
from verify_lifetime_substrates import cohort,CAPACITIES,save_csv

def verify(folder):
    identity=json.loads((folder/'performance/target.json').read_text('utf8'))
    cleanup=json.loads((folder/'cleanup.json').read_text('utf8'))
    rows=read_native(next(folder.glob('lua_player01_*.log')))
    samples=read_csv(folder/'performance/process.csv')
    run=one(rows,'LIFETIME_END',owners=1,failures=0)['run']
    require(run==cleanup['run']==identity['run'] and identity['pid']==cleanup['pid'] and cleanup['remaining']==0 and
            {int(r['pid']) for r in samples}=={identity['pid']},'Process identity/cleanup')
    for name in ('cadence_four_pairs','no_save'):
        require(sum(e.get('name')==name and e.get('pass')=='1' for e in events(rows,'LIFETIME_CASE'))==1,'Missing case '+name)
    require(not any(events(rows,name) for name in ('XP_PICKUP','TRAINING_SAVE_REQUEST','TRAINING_PAYLOAD')),'Gameplay/save changed')
    templates=events(rows,'CADENCE_TEMPLATE')
    require(len(templates)==4 and {(r['arm'],int(r['model']),float(r['keep']),r['clip']) for r in templates}==
            {(arm,m,5 if arm=='stock' else 1,'die') for arm in ('stock','trial') for m in (203042,101479)},'Corpse templates')
    inv=events(rows,'CADENCE_INVENTORY')
    require(len(inv)==4 and {(r['arm'],int(r['model']),int(r['bag']),int(r['bar']),int(r['items'])) for r in inv}==
            {(arm,m,60 if arm=='stock' else 0,6 if arm=='stock' else 0,0) for arm in ('stock','light') for m in (203042,101479)},'Real native inventory contents or slot counts')
    raw=[json.loads(s) for s in (folder/'performance/listener_regions.jsonl').read_text('utf8').splitlines()]
    region={}
    for s in raw:
        key=int(s['block']),s['arm'],s['stage']
        require(key not in region and (s['pid'],s['run'],s['creation_filetime'])==(identity['pid'],run,identity['creation_filetime']),'Region identity')
        region[key]=s
    xp=events(rows,'XP_ORB_DROP')
    require(len(xp)==1200 and len({r['id'] for r in xp})==1200,'Workload of physical XP drops')
    records=[r for r in events(rows,'CADENCE_BLOCK') if int(r['block'])>0]
    require([r['arm'] for r in records]==['stock','trial','trial','stock','trial','stock','stock','trial'],'Crossover order')
    result=[]
    for block,r in enumerate(records,1):
        arm=r['arm']
        require(int(r['block'])==block and int(r['waves'])==12 and all(int(r[k])==144 for k in ('deaths','credited','revived','drops')) and
                int(r['retirement_ready'])+int(r['prehidden'])==144,'Per-block workload')
        low,mean,high=(float(r[k]) for k in ('age_min_ms','age_mean_ms','age_max_ms'))
        require(1250<=low<=mean<=high and 1400<=mean<=1600,'Measured native death-to-reuse interval')
        late=one(rows,'CADENCE_LATE',block=block,arm=arm)
        start=one(rows,'LIFETIME_WINDOW_END',block=block,arm=arm,stage='before')
        drops=[x for x in xp if start['_index']<x['_index']<r['_index']]
        require(len(drops)==144 and sum(int(x['amount']) for x in drops)==624,'Unique explicit XP cost')
        points=[]
        for stage in ('before','after'):
            q=read_point(rows,samples,block,arm,stage)
            guard=dict(block=block,arm=arm,stage=stage)
            s=region[block,arm,stage]
            a=int(one(rows,'LISTENER_REGION_BEGIN',**guard)['counter_ns'])/1e9
            b=int(one(rows,'LISTENER_REGION_END',**guard)['counter_ns'])/1e9
            valid=s['status']=='sampled' and a<=s['scan_start_qpc_s']<=s['scan_end_qpc_s']<=min(b,q['end_qpc_s']-4)
            q['cap']=cohort(s) if valid else None
            points.append(q)
        a,b=points
        valid=bool(a['cap'] and b['cap'])
        item=dict(block=block,rep=(block-1)//2+1,arm=arm,deaths=144,credited=144,revived=144,dropped=144,
                  retirement_ready=int(r['retirement_ready']),prehidden=int(r['prehidden']),available_095=int(r['available_095']),
                  restored=int(r['restored']),late_visible=int(late['visible']),late_healthy=int(late['healthy']),late_selectable=int(late['selectable']),
                  min_age_ms=low,mean_age_ms=mean,max_age_ms=high,before_private_MiB=a['private_MiB'],
                  after_private_MiB=b['private_MiB'],private_delta_MiB=b['private_MiB']-a['private_MiB'],valid_region_pair=int(valid))
        for cap in (*CAPACITIES,'all'):
            item[f'cap_{cap}_delta_MiB']=b['cap'][cap]-a['cap'][cap] if valid else None
        result.append(item)
    diffs=[]
    for rep in range(1,5):
        arms={r['arm']:r for r in result if r['rep']==rep}
        row=dict(rep=rep,comparison='1 second - 5 seconds')
        for m in ['private_delta_MiB']+[f'cap_{cap}_delta_MiB' for cap in (*CAPACITIES,'all')]:
            l,h=arms['trial'][m],arms['stock'][m]
            row[m]=l-h if l is not None and h is not None else None
        diffs.append(row)
    return dict(run=run,pid=identity['pid'],exit=cleanup,inventory=inv,blocks=result,paired=diffs)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('out',type=Path)
    a=p.parse_args()
    res=verify(a.folder)
    a.out.mkdir(exist_ok=True,parents=True)
    save_csv(a.out/'一点五秒逐块.csv',res['blocks'])
    save_csv(a.out/'一点五秒四组成对.csv',res['paired'])
    (a.out/'自然周转复核.json').write_text(json.dumps(res,ensure_ascii=False,indent=2)+'\n','utf8')
    print('capacity, private',[[r['cap_16580608_delta_MiB'],r['private_delta_MiB']] for r in res['paired']])
if __name__=='__main__':
    main()


"""Verify matched cold ordinary-enemy bodies restarted by revival or replacement after 9.2 seconds."""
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
    for name in ('cold_body_match','no_save'):
        require(sum(e.get('name')==name and e.get('pass')=='1' for e in events(rows,'LIFETIME_CASE'))==1,'Missing case '+name)
    require(not any(events(rows,name) for name in ('XP_PICKUP','TRAINING_SAVE_REQUEST','TRAINING_PAYLOAD')),'Unexpected progression/save')
    raw=[json.loads(s) for s in (folder/'performance/listener_regions.jsonl').read_text('utf8').splitlines()]
    region={}
    for s in raw:
        key=int(s['block']),s['arm'],s['stage']
        require(key not in region and (s['pid'],s['run'],s['creation_filetime'])==(identity['pid'],run,identity['creation_filetime']),'Region identity')
        region[key]=s
    xp=events(rows,'XP_ORB_DROP')
    require(len(xp)==864 and len({r['id'] for r in xp})==864,'Workload of physical XP drops')
    records=[r for r in events(rows,'COLD_RESTART_BLOCK') if int(r['block'])>0]
    require([r['arm'] for r in records]==['reuse','fresh','fresh','reuse','fresh','reuse','reuse','fresh'],'Crossover order')
    result=[]
    for block,r in enumerate(records,1):
        arm=r['arm']
        require(int(r['block'])==block and int(r['waves'])==2 and all(int(r[k])==96 for k in ('deaths','credited','drops','retired')) and
                int(r['amount'])==416 and int(r['reused'])==(96 if arm=='reuse' else 0) and
                int(r['fresh'])==int(r['removed'])==(96 if arm=='fresh' else 0) and int(r['fallback'])==0,'Cold treatment workload')
        low,mean,high=(float(r[k]) for k in ('age_min_ms','age_mean_ms','age_max_ms'))
        require(8800<=low<=mean<=high<=9600,'Cold interval differed from recorded median')
        start=one(rows,'LIFETIME_WINDOW_END',block=block,arm=arm,stage='before')
        drops=[x for x in xp if start['_index']<x['_index']<r['_index']]
        require(len(drops)==96 and sum(int(x['amount']) for x in drops)==416,'Unique explicit XP cost')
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
        item=dict(block=block,rep=(block-1)//2+1,arm=arm,deaths=96,credited=96,drops=96,drop_value=416,retired=96,
                  reused=int(r['reused']),fresh=int(r['fresh']),removed=int(r['removed']),fallback=int(r['fallback']),
                  min_age_ms=low,mean_age_ms=mean,max_age_ms=high,before_private_MiB=a['private_MiB'],
                  after_private_MiB=b['private_MiB'],private_delta_MiB=b['private_MiB']-a['private_MiB'],valid_region_pair=int(valid))
        for cap in (*CAPACITIES,'all'):
            item[f'cap_{cap}_delta_MiB']=b['cap'][cap]-a['cap'][cap] if valid else None
        result.append(item)
    diffs=[]
    for rep in range(1,5):
        arms={r['arm']:r for r in result if r['rep']==rep}
        row=dict(rep=rep,comparison='delete and recreate - revive same corpse')
        for m in ['private_delta_MiB']+[f'cap_{cap}_delta_MiB' for cap in (*CAPACITIES,'all')]:
            l,h=arms['fresh'][m],arms['reuse'][m]
            row[m]=l-h if l is not None and h is not None else None
        diffs.append(row)
    profile=None
    ready=events(rows,'COLD_PROFILE_READY')
    if ready:
        end=events(rows,'COLD_PROFILE_END')
        enable=events(rows,'COLD_PROFILE_ENABLED')
        pulse=events(rows,'COLD_PROFILE_PULSE')
        last=one(rows,'LIFETIME_WINDOW_END',block=8,arm='fresh',stage='after')
        require(len(ready)==1 and ready[0]['_index']>last['_index'] and
                int(ready[0]['counter_ns'])>int(last['counter_ns']),'Profile overlapped a memory window')
        profile=dict(ready=ready[0],enabled=enable[0] if enable else None,end=end[0] if end else None,
                     frames=[int(r['frame']) for r in pulse],
                     complete=bool(len(end)==1 and len(enable)==1 and end[0].get('read_ok')=='1' and len(pulse)==15))
    return dict(run=run,pid=identity['pid'],exit=cleanup,blocks=result,paired=diffs,profile_calibration=profile)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('out',type=Path)
    a=p.parse_args()
    res=verify(a.folder)
    a.out.mkdir(exist_ok=True,parents=True)
    save_csv(a.out/'冷却九点二秒逐块.csv',res['blocks'])
    save_csv(a.out/'冷却九点二秒四组成对.csv',res['paired'])
    (a.out/'冷壳周转复核.json').write_text(json.dumps(res,ensure_ascii=False,indent=2)+'\n','utf8')
    print('capacity, private',[[r['cap_16580608_delta_MiB'],r['private_delta_MiB']] for r in res['paired']])
if __name__=='__main__':
    main()


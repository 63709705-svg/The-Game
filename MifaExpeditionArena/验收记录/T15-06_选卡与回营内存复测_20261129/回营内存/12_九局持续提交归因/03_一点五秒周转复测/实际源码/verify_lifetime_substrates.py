"""Verify ordinary-enemy, native death, XP ground-drop and UI crossovers in one Y3 process."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from statistics import median
import sys

ASSETS=Path(__file__).resolve().parent
sys.path.insert(0,str(ASSETS))
from verify_choices import events, one, read_native, require
from verify_soak30 import read_csv
from verify_unit_lifetime import read_point

SCHEDULE=[
    ['idle','units','deaths','twice','drops','both','paint'],
    ['paint','both','drops','twice','deaths','units','idle'],
    ['drops','idle','paint','units','both','twice','deaths'],
    ['deaths','twice','both','units','paint','idle','drops'],
]
MIB=2**20
CAPACITIES=(16580608,32*MIB,MIB)

def cohort(reg):
    sizes=Counter()
    for values in reg['private_allocations'].values():
        sizes[values['committed_B']+values['reserved_uncommitted_B']]+=values['committed_B']
    return {**{cap:sizes[cap]/MIB for cap in CAPACITIES},'all':sum(sizes.values())/MIB}

def verify(folder):
    identity=json.loads((folder/'performance/target.json').read_text('utf-8'))
    cleanup=json.loads((folder/'cleanup.json').read_text('utf-8'))
    run=identity['run']
    rows=read_native(next(folder.glob('lua_player01_*.log')))
    samples=read_csv(folder/'performance/process.csv')
    require(cleanup['pid']==identity['pid'] and cleanup['remaining']==0 and
            run==cleanup['run']==one(rows,'LIFETIME_END',owners=1,failures=0)['run'] and
            {int(row['pid']) for row in samples}=={identity['pid']},'Incorrect native identity or cleanup')
    require(not events(rows,'XP_PICKUP') and not events(rows,'TRAINING_SAVE_REQUEST') and not events(rows,'TRAINING_PAYLOAD'),
            'Unexpected XP, settlement or save inside a fixed camp')
    region_list=[json.loads(line) for line in (folder/'performance/listener_regions.jsonl').read_text('utf-8').splitlines()]
    selected={}
    for r in region_list:
        key=int(r['block']),r['arm'],r['stage']
        require(key not in selected,'Duplicate snapshot')
        require((r['run'],r['pid'],r['creation_filetime'])==(run,identity['pid'],identity['creation_filetime']),'Region identity mismatch')
        selected[key]=r
    result=[]
    used=set()
    receipts=events(rows,'XP_ORB_DROP')
    blocks=[r for r in events(rows,'SUBSTRATE_BLOCK') if int(r['block'])>0]
    require([int(r['block']) for r in blocks]==list(range(1,29)),'Missing or reordered block')
    for k,receipt in enumerate(blocks,1):
        arm=receipt['arm']
        require(arm==SCHEDULE[(k-1)//7][(k-1)%7], 'Crossover order changed')
        native=arm in ('units','deaths','both','twice')
        killed=arm in ('deaths','both','twice')
        drops=arm in ('drops','both','paint')
        expected=dict(waves=8,made=12*int(native),removed=12*int(native),deaths=96*int(killed),
                      revived=84*int(killed),drop_receipts=96*int(drops),cleared=96*int(drops),regen_sets=192*int(native)+192*int(arm=='twice'),xp=0)
        require(all(int(receipt[key])==value for key,value in expected.items()),f'Block {k} workload mismatch')
        visibility=int(receipt['visible_readbacks'])
        require(0<visibility<=96 if arm=='paint' else visibility==0,'Ground gem render readback mismatch')
        win=one(rows,'LIFETIME_WINDOW',arm=arm,block=k,stage='before')
        block_drops=[r for r in receipts if win['_index']<r['_index']<receipt['_index']]
        ids={r['id'] for r in block_drops}
        expected_ids={f'r1.e{400000+(k+20)*192+i}.l1' for i in range(1,97)} if drops else set()
        require(ids==expected_ids and len(ids)==len(block_drops) and not used.intersection(ids) and
                sum(int(r['amount']) for r in block_drops)==(416 if drops else 0),'XP identity/amount discrepancy')
        used.update(ids)
        points=[read_point(rows,samples,k,arm,stage) for stage in ('before','after')]
        snaps=[]
        for stage,w in zip(('before','after'),points):
            r=selected[k,arm,stage]
            guard={ 'arm':arm,'block':k,'stage':stage }
            low=int(one(rows,'LISTENER_REGION_BEGIN',**guard)['counter_ns'])/1e9
            high=int(one(rows,'LISTENER_REGION_END',**guard)['counter_ns'])/1e9
            valid=(r['status']=='sampled' and low<=r['scan_start_qpc_s']<=r['scan_end_qpc_s']<=min(high,w['end_qpc_s']-4))
            snaps.append(cohort(r) if valid else None)
        a,b=points
        row=dict(block=k,rep=(k-1)//7+1,arm=arm,work_s=(int(receipt['end_ns'])-int(receipt['start_ns']))/1e9,
                 visible_readbacks=visibility,**expected,before_private_MiB=a['private_MiB'],after_private_MiB=b['private_MiB'],
                 private_delta_MiB=b['private_MiB']-a['private_MiB'],before_samples=a['samples'],after_samples=b['samples'],
                 regional_pair_valid=int(all(snaps)))
        for cap in (*CAPACITIES,'all'):
            row[f'cap_{cap}_delta_MiB']=snaps[1][cap]-snaps[0][cap] if all(snaps) else None
        result.append(row)
    metrics=('private_delta_MiB','cap_16580608_delta_MiB','cap_33554432_delta_MiB','cap_1048576_delta_MiB','cap_all_delta_MiB')
    variants=[('units','idle'),('deaths','units'),('twice','deaths'),('drops','idle'),('both','deaths'),('paint','drops'),('deaths','idle'),('both','idle')]
    differences=[]
    for left,right in variants:
        for rep in range(1,5):
            c={r['arm']:r for r in result if r['rep']==rep}
            row={'comparison':left+' - '+right,'rep':rep}
            for m in metrics:
                row[m]=c[left][m]-c[right][m] if c[left][m] is not None and c[right][m] is not None else None
            differences.append(row)
    return dict(run=run,pid=identity['pid'],exit=cleanup,blocks=result,paired_deltas=differences)

def save_csv(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    result=verify(args.folder)
    args.out.mkdir(parents=True,exist_ok=True)
    save_csv(args.out/'七臂逐块读数.csv',result['blocks'])
    save_csv(args.out/'同批成对差值.csv',result['paired_deltas'])
    (args.out/'实机复核.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n','utf-8')
    for comparison in dict.fromkeys(row['comparison'] for row in result['paired_deltas']):
        rows=[r for r in result['paired_deltas'] if r['comparison']==comparison]
        vals=[r['cap_16580608_delta_MiB'] for r in rows if r['cap_16580608_delta_MiB'] is not None]
        print(comparison, 'valid',len(vals),'capacity median',round(median(vals),5) if vals else '-',
              'values',vals, 'private median',round(median(r['private_delta_MiB'] for r in rows),5))

if __name__=='__main__':
    main()


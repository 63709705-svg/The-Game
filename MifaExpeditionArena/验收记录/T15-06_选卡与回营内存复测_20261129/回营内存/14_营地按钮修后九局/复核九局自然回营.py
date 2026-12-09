"""Seal the nine natural rounds, verify game/account/Windows evidence, compare camps 6 through 9."""
import argparse
import csv
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import shutil
import sys

here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'header.project').exists())
sys.path.insert(0,str(project/'playtest_assets'))
import verify_camp_regions as regions
from test_profile_storage import field_for_run,packed,raw_seats
from verify_account_storage import contents

def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def dump(p,obj):p.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
def get_module(name,file):
    spec=importlib.util.spec_from_file_location(name,file)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
def file_hash(p):
    import hashlib
    with p.open('rb') as s:return hashlib.file_digest(s,'sha256').hexdigest()
def normalized(opt):
    return {k:sorted(re.sub(r'[0-9a-f]{32}','RUN',s) for s in v) if k=='lua_options' else v for k,v in opt.items() if k!='run'}
def csv_rows(p):
    with p.open(encoding='utf-8-sig') as s:return list(csv.DictReader(s))

def progress(stage):
    """Read the supervisor's existing files without collecting anything in the game process."""
    from statistics import median
    folder=stage/project.name/'maps/EntryMap/script/.log'
    rooms=[p for p in folder.glob('*') if p.is_dir() and len(p.name)==32]
    if not rooms:print('waiting for room');return
    room,=rooms
    log=next(room.glob('lua_player01_*.log'),None)
    if not log:print(room.name,'waiting for native client');return
    camp=[];latest={};end=None
    regex=re.compile(r'\b(\w+)=([^\s]+)')
    with log.open(encoding='utf8',errors='replace') as stream:
        for line in stream:
            if 'event=CAMP_MEMORY_END ' in line:camp.append(dict(regex.findall(line)))
            elif 'event=SOAK30_SAMPLE ' in line:latest=dict(regex.findall(line))
            elif 'event=SOAK30_END ' in line:end=dict(regex.findall(line)).get('failures')
    proc=room/'performance/process.csv'
    tail=csv_rows(proc) if proc.exists() else []
    measured=[]
    for row in camp:
        t=int(row['counter_ns'])/1e9
        samples=[r for r in tail if r.get('private_B') and t-4<=float(r['qpc_s'])<=t]
        measured.append((int(row['cycle']),int(row['balance']),round(median(int(r['private_B']) for r in samples)/1048576,3) if len(samples)>=3 else None))
    print(room.name,'round',latest.get('round'),'tick',latest.get('tick'),'phase',latest.get('phase'),'finished_failures',end)
    print('camp, balance, last-four-second private MiB',measured)

def main(stage):
    clone=stage/project.name
    room,=[p for p in (clone/'maps/EntryMap/script/.log').iterdir() if p.is_dir() and len(p.name)==32]
    assert load(room/'cleanup.json')['remaining']==0
    record=here/room.name
    if not record.exists():shutil.copytree(room,record)
    h={p.relative_to(room).as_posix():file_hash(p) for p in room.rglob('*') if p.is_file()}
    assert all(file_hash(record/key)==digest for key,digest in h.items())
    dump(record/'原始房间SHA256.json',h)
    checklist=get_module('nine_camp_validation',here/'verify_camp_memory.py')
    report=checklist.verify(record)
    assert report['run']==room.name and len(report['camp_windows'])==10
    departures=[]
    for line in next(record.glob('lua_player01_*.log')).open(encoding='utf8'):
        if 'event=SOAK30_CYCLE_BEGIN ' in line:
            departures.append(int(re.search(r'\bround=(\d+)',line).group(1)))
    assert departures==list(range(1,10))
    region_report=regions.verify(record,report)
    dump(here/'九局自然负载与十次营地采样.json',report)
    dump(here/'营地区域复核.json',region_report)

    old=here.parent/'11_西北预放单位修正后十局/第二轮中断_第十局野外'
    assert normalized(load(record/'performance/camp_options.json'))==normalized(load(old/'performance/camp_options.json'))
    staged=load(here/'九局复测入场与运行源.json')
    assert all(file_hash(clone/path)==digest for path,digest in staged['source_manifest'].items())
    archive=Path('archive/archive_storage.json')
    final=raw_seats(clone/archive); real=raw_seats(project/archive)
    keys={k:v for k,v in final[1].items() if field_for_run(k,room.name)}
    assert not any(field_for_run(k,room.name) for k in real[1])
    snapshot=record/'本轮隔离账户.json'
    dump(snapshot,dict(seat=1,slot=2,namespace='T'+room.name,fields=keys))
    foreign_hashes={str(n):sha256(packed({k:v for k,v in t.items() if not field_for_run(k,room.name)})).hexdigest() for n,t in final.items()}
    assert foreign_hashes==staged['reconstructed_key_sets_sha256']
    root='A33NT'+room.name
    head=contents(keys,root+'H')[0]
    cycles=report['gameplay']['cycles']
    assert set(k for k in keys if k.startswith(root))=={root+'H',*(root+'M'+room.name+'Zdr'+str(i) for i in range(1,9))}
    receipts=[contents(keys,root+'M'+room.name+'Zdr'+str(i))[0] for i in range(1,9)]+[head['last_op']]
    for cycle,op in zip(cycles,receipts):
        payload=op['receipt']
        assert op['kind']=='settle' and op['id']==cycle['match']==payload['match_id']
        assert payload['total']==cycle['reward'] and payload['outcome']==cycle['outcome']
    assert head['balance']==cycles[-1]['balance'] and head['revision']==9
    dump(here/'独立九局存档与退出.json',dict(run=room.name,clone_final_sha256=file_hash(clone/archive),current_production_sha256=file_hash(project/archive),
        other_existing_fields_by_seat_sha256=foreign_hashes,new_p1_fields=len(keys),p1_after=len(final[1]),original_project_keys_from_run=0,
        balance=head['balance'],revision=head['revision'],matches=[op['id'] for op in receipts],departure_rounds=departures,
        isolated_account_extract_sha256=file_hash(snapshot),
        cleanup=load(room/'cleanup.json')))
    audit=get_module('nine_click',here.parent/'13_已有堆栈与分配来源/结算回营与营地按钮/核对九次回营与按钮.py').audit
    _,old_click=audit(next(old.glob('lua_player01_*.log')))
    _,new_click=audit(next(record.glob('lua_player01_*.log')))
    old_stats=csv_rows(old/'逐营.csv')
    valid={s['cycle'] for s in region_report['camps']}
    cohort={}
    for s in (record/'performance/camp_regions.jsonl').read_text(encoding='utf8').splitlines():
        snap=json.loads(s)
        if snap['cycle'] in valid:
            matching=[r for r in snap['private_allocations'].values() if sum(r.values())==16580608]
            cohort[snap['cycle']]=(len(matching),sum(r['committed_B'] for r in matching))
    combined=[]
    old_traces={}
    for line in next(old.glob('lua_player01_*.log')).open(encoding='utf-8'):
        if 'event=TRAINING_PAYLOAD' not in line:continue
        fields=dict(re.findall(r'\b(\w+)=([^\s]+)',line));old_traces[int(fields['round'])]=fields
    for i,(a,b) in enumerate(zip(old_stats,report['camp_windows'])):
        ar=old_traces[i] if i else {};br=cycles[i-1] if i else {}
        combined.append(dict(cycle=i,before_private_MiB=float(a['private_MiB']),after_private_MiB=b['private_median_B']/1048576,
            before_ws_MiB=float(a['working_set_MiB']),after_ws_MiB=b['working_set_median_B']/1048576,
            before_balance=a['balance'],after_balance=b['balance'],before_outcome=ar.get('outcome'),after_outcome=br.get('outcome'),
            before_kills=ar.get('kills'),after_kills=br.get('kills'),before_ticks=ar.get('ticks'),after_ticks=br.get('battle_ticks'),
            before_tail_samples=a['tail_samples'],after_tail_samples=b['final_four_s_samples'],
            before_15_8125_region_count=a['cohort_count'],after_15_8125_region_count=cohort[i][0] if i in cohort else None,
            before_15_8125_commit_MiB=float(a['cohort_commit_MiB']),
            after_15_8125_commit_MiB=cohort[i][1]/1048576 if i in cohort else None,
            before_settlement_to_camp_MiB=old_click[i-1]['stable_delta_B']/1048576 if i else None,
            after_settlement_to_camp_MiB=new_click[i-1]['stable_delta_B']/1048576 if i else None))
    for i,row in enumerate(combined):
        for arm in ('before','after'):
            key=arm+'_private_MiB'
            row[arm+'_previous_camp_to_settlement_MiB']=row[key]-combined[i-1][key]-row[arm+'_settlement_to_camp_MiB'] if i else None
    with (here/'原九局与修后九局逐营对比.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=combined[0]);w.writeheader();w.writerows(combined)
    print(room.name,len(cycles),'metered seconds',round(report['camp_windows'][-1]['window_qpc_end_s']-report['camp_windows'][0]['window_qpc_end_s'],1))
    for k in ('before_private_MiB','after_private_MiB','after_ws_MiB'):
        print(k,'6..9',round(combined[9][k]-combined[6][k],4),'steps',[round(combined[i][k]-combined[i-1][k],4) for i in range(7,10)])
    print('real archive unchanged fields, revision',len(keys),head['revision'],head['balance'])

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('isolated_stage',type=Path)
    cli.add_argument('--progress',action='store_true')
    args=cli.parse_args()
    if args.progress:progress(args.isolated_stage)
    else:main(args.isolated_stage)

"""Check the immediately following allocation on the same thread and Windows heap."""
from pathlib import Path
import argparse
import csv
import json
import sys
here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'playtest_assets'/'heap_etl_report.py').is_file())
sys.path.insert(0,str(project/'playtest_assets'))
import heap_etl_report as R
p=argparse.ArgumentParser(description=__doc__);p.add_argument('room',type=Path);p.add_argument('out',type=Path)
args=p.parse_args()
pdir=args.room/'performance'; m=json.loads((pdir/'solo-heap.json').read_text(encoding='utf-8-sig'))
with (args.out/'同次Windows堆提交与撤回.csv').open(encoding='utf-8-sig') as f:
    expected={(int(r['qpc']),int(r['tid'])):r for r in csv.DictReader(f) if int(r['capacity_B'])==16580608}
found={};pending={};keys={}
live_requests={}
stable=json.loads((pdir/'vision-regions-stable_end.json').read_text(encoding='utf-8-sig'))
stable_start=stable['scan_start_qpc_s']*m['qpc_frequency_hz']
def visit(e):
    h=e.header
    if not expected or bytes(h.provider)!=R.HEAP or h.pid!=m['pid']:return
    op=h.descriptor_other[3]; identity=h.qpc,h.tid
    if op in (33,34,35,36) and live_requests:
        data=R.payload_fields(e,op)
        heap=data[0]
        if op==35:
            ended=[(k,'heap_destroy') for k in live_requests if k[0]==heap]
        elif op==36:
            ended=[((heap,data[1]),'free')]
        elif op==34 and data[1]:
            ended=[((heap,data[2]),'reallocation')]
        elif op==33:
            ended=[((heap,data[2]),'unexpected_address_reuse')]
        else:
            ended=[]
        for key,reason in ended:
            for row in live_requests.pop(key,()):
                row.update(release_qpc=h.qpc,release_thread=h.tid,release_reason=reason,
                           us_to_release=(h.qpc-row['next_allocation_qpc'])*1e6/m['qpc_frequency_hz'],
                           released_before_stable_scan=h.qpc<stable_start)
    if identity in expected and op in (37,42):
        heap,n,ptr=R.payload_fields(e,op)
        assert n==int(expected[identity]['size_B'])
        row=found[identity]={'commit_qpc':h.qpc,'tid':h.tid,'op':op,'committed_B':n,'commit_address_low_12_bits':ptr%4096}
        pending.setdefault((h.tid,heap),[]).append((ptr,n,row))
    elif op in (33,34,36) and pending:
        data=R.payload_fields(e,op)
        group=pending.get((h.tid,data[0]))
        if not group:return
        if op not in (33,34):
            for _,_,r in group:r['intervening_frees']=r.get('intervening_frees',0)+1
            return
        size,addr=(data[1],data[2]) if op==33 else (data[3],data[1])
        for start,n,r in group:
            r.update(next_allocation_qpc=h.qpc,us_after=(h.qpc-r['commit_qpc'])*1e6/m['qpc_frequency_hz'],
                     requested_B=size,allocation_minus_commit_address_B=addr-start,
                     wholly_inside_reported_extent=start<=addr and addr+size<=start+n,
                     overlap_with_reported_extent_B=max(0,min(start+n,addr+size)-max(start,addr)))
            live_requests.setdefault((data[0],addr),[]).append(r)
        keys[identity]=(size<<6)|op
        pending.pop((h.tid,data[0]))
etl=pdir/'solo-heap.etl'
R.read_etl(etl,visit)
assert set(found)==set(expected) and not pending
for still_live in live_requests.values():
    for row in still_live:
        row.update(release_reason='unobserved_through_trace_end',released_before_stable_scan=False)
raw,occur,_,_,_,_=R.stack_replay(etl,m['pid'],set(keys),{(a<<32)|b:v for (a,b),v in keys.items()})
label=R.module_resolver([r for r in m['modules_before'] if r in m['modules_after']])
for row in found.values():
    key=row['next_allocation_qpc'],row['tid']; candidates=raw[key]
    assert occur[key]==1 and len(candidates)==1
    row['next_allocation_stack']=[label(ip) for ip in next(iter(candidates))]
rows=list(found.values())
(args.out/'扩堆后同线程第一笔申请.json').write_text(json.dumps(rows,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
for r in rows:print(r['committed_B'],r.get('intervening_frees',0),r['us_after'],r['requested_B'],r['allocation_minus_commit_address_B'],r['wholly_inside_reported_extent'],r['next_allocation_stack'][:7])

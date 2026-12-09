"""Join actual camp calls, heap event stacks and stable process readings in one supervised room."""
import argparse
from bisect import bisect_right
from collections import Counter,defaultdict
import csv
import json
import math
from pathlib import Path
import re
import runpy
import sys
from statistics import median

here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'header.project').exists())
sys.path.insert(0,str(project/'playtest_assets'))
import heap_etl_report as heap

def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def run(room,out):
    out.mkdir(exist_ok=True,parents=True)
    perf=room/'performance'
    meta=load(perf/'solo-heap.json')
    assert meta['status']=='stopped' and meta['run']==room.name
    hz=meta['qpc_frequency_hz']
    clock=lambda t:(int(t)*hz+500000000)//1000000000
    log=next(room.glob('lua_player01_*.log'))
    receipts={};native=[];checks={}
    for line in log.open(encoding='utf-8'):
        if 'event=' not in line or f'run={room.name}' not in line:continue
        v=dict(re.findall(r'\b(\w+)=([^\s]+)',line))
        ev=v['event']
        if ev=='CAMP_BINDINGS':receipts[v['stage']]=v
        elif ev=='CAMP_NATIVE_CALL':native.append((clock(v['first_ns']),clock(v['last_ns']),v['name']))
        elif ev=='RESOURCE_CASE': checks[v['name']]=v
        elif ev=='RESOURCE_END':assert v['failures']=='0'
    assert all(k in receipts for k in ('initial','returned','stable','eight_more_opens','finished'))
    assert checks['native_settlement']['pass']==checks['unchanged_archive']['pass']=='1'
    click=clock(receipts['before_return']['counter_ns'])
    finish=clock(receipts['stable']['counter_ns'])
    native=[r for r in native if click<=r[0]<r[1]<=finish]
    native.sort()
    assert all(a[1]<=b[0] for a,b in zip(native,native[1:])),native
    resolve_windows=runpy.run_path(str(here.parent/'提交调用栈与页差/复算扩堆请求调用栈.py'))['run']
    stages=('result_snapshot','returned','stable')
    resolve_windows(room,out/'回营直接扩堆指令栈.json',region_prefix='return-regions-',phases=stages,
                    spans=native+[(click,finish,'between_project_calls')])
    expand_keys={(e['qpc'],e['tid']) for e in load(out/'回营直接扩堆指令栈.json')['events']}
    snaps={s:load(perf/f'return-regions-{s}.json') for s in stages}
    region_deltas={}
    for s,snap in snaps.items():
        assert snap['run']==room.name and snap['pid']==meta['pid'] and snap['creation_filetime']==meta['creation_filetime']
        assert snap['status']=='sampled'
        bins=defaultdict(int)
        for token,v in snap['private_allocations'].items():
            bins[sum(v.values())]+=v['committed_B']
        region_deltas[s]=bins
    sep=snaps['stable']
    cuts=[math.floor(sep['scan_start_qpc_s']*hz),math.ceil(sep['scan_end_qpc_s']*hz)]
    ledger=heap.Ledger([(click,cuts[0],'camp_transition')],meta['pid'])
    images=[row for row in meta['modules_before'] if row in meta['modules_after']]
    names=heap.module_resolver(images)
    during=defaultdict(Counter); samples=[]
    def segment(qpc):
        for lo,hi,label in native:
            if lo<=qpc<hi:return label
        return 'outside_timed_calls'
    def visit(e):
        h=e.header
        if bytes(h.provider)==heap.HEAP and h.pid==meta['pid']:
            while len(samples)<2 and h.qpc>=cuts[len(samples)]:
                samples.append({k:v for k,v in ledger.live.items() if v.phase=='camp_transition'})
            op=h.descriptor_other[3]
            if click<=h.qpc<cuts[0] and op in (33,34):
                vals=heap.payload_fields(e,op)
                key=segment(h.qpc)
                during[key]['events']+=1;during[key]['requested_B']+=vals[1] if op==33 else vals[3]
        ledger.event(e)
    trace=perf/'solo-heap.etl'
    head=heap.read_etl(trace,visit)
    assert not any(v for k,v in head.items() if 'lost' in k)
    assert len(samples)==2 and ledger.first<click<cuts[0]<cuts[1]<ledger.last
    alive=[v for k,v in samples[0].items() if samples[1].get(k)==v]
    wanted={b.key for b in alive}
    raw,counts,*_=heap.stack_replay(trace,meta['pid'],wanted,ledger.allocation_keys)
    signatures=defaultdict(Counter)
    for b in alive:
        label=segment(b.key[0])
        during[label]['live_blocks']+=1;during[label]['live_B']+=b.size
        unique={tuple(names(ip) for ip in frames if 0<ip<1<<63) for frames in raw.get(b.key,[])}
        ambiguous=b.key in expand_keys or counts[b.key]!=1 or ledger.allocation_keys[(b.key[0]<<32)|b.key[1]]<=0 or len(unique)!=1
        sig=('unknown',) if ambiguous else next(iter(unique))
        group=signatures[label,sig]
        group['blocks']+=1;group['bytes']+=b.size
    ranked=[dict(window=label,stack=sig,blocks=v['blocks'],bytes=v['bytes']) for (label,sig),v in
            sorted(signatures.items(),key=lambda item:-item[1]['bytes'])]
    (out/'稳定窗存留分配栈.json').write_text(json.dumps(ranked,ensure_ascii=False,indent=1),encoding='utf-8')
    capacities=sorted(set().union(*[set(bins) for bins in region_deltas.values()]))
    region_rows={str(c):[region_deltas[s][c] for s in stages] for c in capacities
                 if len({region_deltas[s][c] for s in stages})>1}
    with (perf/'process.csv').open(encoding='utf-8-sig') as stream:rows=list(csv.DictReader(stream))
    marks=[int(receipts[s]['counter_ns'])/1e9 for s in ('before_return','stable')]
    medians=[median(int(r['private_B']) for r in rows if t-4<=float(r['qpc_s'])<=t and int(r['pid'])==meta['pid']) for t in marks]
    report=dict(run=meta['run'],pid=meta['pid'],clock_hz=hz,retained_across_scan=len(alive),retained_B=sum(b.size for b in alive),
        native_calls=native,windows=dict(during),scan_QPC=cuts,receipts=receipts,checks=checks,
        region_stages=stages,changed_reservation_classes_B=region_rows,private_bytes_medians=medians,
        median_difference_B=medians[1]-medians[0])
    (out/'实际回营与存留分解.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(report['run'],[(s,receipts[s]['bound'],receipts[s]['live']) for s in ('initial','returned','eight_more_opens')])
    print('click invocations',checks['returned_research'].get('invocations'),checks['reopened_research'].get('invocations'))
    print('private delta',report['median_difference_B'],'retained',report['retained_B'])
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room',type=Path);parser.add_argument('out',type=Path)
    args=parser.parse_args();run(args.room,args.out)

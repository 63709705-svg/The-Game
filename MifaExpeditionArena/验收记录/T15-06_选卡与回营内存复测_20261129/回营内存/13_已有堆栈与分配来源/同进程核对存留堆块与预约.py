"""Match live work-born blocks from the supervised heap ETL to its own VirtualQueryEx regions."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import blake2s, sha256
from pathlib import Path
import csv
import json
import math
import sys

here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'playtest_assets'/'heap_etl_report.py').is_file())
sys.path.insert(0,str(project/'playtest_assets'))
import heap_etl_report as reader

def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))

def csvfile(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('room',type=Path)
    cli.add_argument('out',type=Path)
    cli.add_argument('--natural-late',action='store_true',
                     help='Select the prescribed one-expedition late-wave field_start to field_end scan.')
    args=cli.parse_args()
    room=args.room
    perf=room/'performance'
    m=read(perf/'solo-heap.json')
    identity=(m['run'],m['pid'],m['creation_filetime'])
    assert room.name==identity[0] and m['status'] and m['stop_result']==0
    if args.natural_late:
        assert m['selected'].startswith('round 1 first field sample') and m['stack_opcodes']==[33,34,37,42]
        before=read(perf/'natural-regions-field_start.json')
        stable=read(perf/'natural-regions-field_end.json')
        after=stable
    else:
        before,after,stable=[read(perf/f'vision-regions-{s}.json') for s in ('before','after','stable_end')]
    for q in (before,after,stable):
        assert (q['run'],q['pid'],q['creation_filetime'])==identity and q.get('status')=='sampled',str(q)[:230]
    hz=m['qpc_frequency_hz']
    limits=[math.floor(stable['scan_start_qpc_s']*hz),math.ceil(stable['scan_end_qpc_s']*hz)]
    work='block02_direct_work'
    if args.natural_late:
        work='late_field_between_scans'
        intervals=[(math.ceil(before['scan_end_qpc_s']*hz),limits[0],work)]
        assert intervals[0][0]<limits[0]<limits[1]
    else:
        intervals=reader.native_intervals(next(room.glob('lua_player01_*.log')),identity[0],hz)
    ledger=reader.Ledger(intervals,identity[1])
    cuts=[]
    all_cuts=[]
    page_events=[]
    def collect(event):
        h=event.header
        if bytes(h.provider)==reader.HEAP and h.pid==identity[1]:
            op=h.descriptor_other[3]
            if op in (37,42):
                heap,size,addr=reader.payload_fields(event,op)
                page_events.append((h.qpc,h.tid,op,heap,addr,size))
            while len(cuts)<2 and h.qpc>=limits[len(cuts)]:
                # Keep the address, native heap and particular generation together.
                cuts.append({key:b for key,b in ledger.live.items() if b.phase==work})
                if 'private_commit_ranges' in before and 'private_commit_ranges' in stable:
                    all_cuts.append(ledger.live.copy())
        ledger.event(event)
        if args.natural_late and bytes(h.provider)==reader.HEAP and h.pid==identity[1] and h.descriptor_other[3] in (33,34):
            # Late-wave replay only needs stack keys for observed survivors. Avoid keeping millions
            # of unrelated transient allocation keys while other supervised clients use this host.
            ledger.allocation_keys.pop((h.qpc<<32)|h.tid,None)
    head=reader.read_etl(perf/'solo-heap.etl',collect)
    assert not any(v for k,v in head.items() if 'lost' in k)
    assert len(cuts)==2 and ledger.first<limits[0]<limits[1]<ledger.last
    survivors={k:b for k,b in cuts[0].items() if cuts[1].get(k)==b}
    assert survivors
    wanted={b.key for b in survivors.values()}
    if args.natural_late:
        for b in survivors.values():
            key=(b.key[0]<<32)|b.key[1]
            prior=ledger.allocation_keys.get(key)
            opcode=33 if b.kind in ('alloc','realloc_nested') else 34
            ledger.allocation_keys[key]=(b.size<<6)|opcode if prior is None else -2 if prior>0 else prior-1
    stacks,counts,events,_,quality,_=reader.stack_replay(perf/'solo-heap.etl',identity[1],wanted,ledger.allocation_keys)
    if not args.natural_late:
        assert quality['overall']['exact']==quality['overall']['events']
    commit_keys={(qpc,tid) for qpc,tid,op,heap,addr,size in page_events}
    images=[im for im in m['modules_before'] if im in m['modules_after']]
    label=reader.module_resolver(images)
    regs=stable['private_allocations']
    seed=bytes.fromhex(identity[0])
    gran=stable['allocation_granularity']
    assert gran==65536
    @lru_cache(maxsize=None)
    def token(base):
        return blake2s(base.to_bytes(8,'little'),key=seed,digest_size=12).hexdigest()
    def capacity(r): return r['committed_B']+r['reserved_uncommitted_B']
    largest=max(capacity(r) for r in regs.values())
    @lru_cache(maxsize=None)
    def locate_page(page):
        # Win64 reserves on allocation-granularity boundaries. Same-snapshot regions are disjoint.
        for base in range(page,max(0,page-largest-gran),-gran):
            t=token(base)
            if t in regs: return base,t
        return 0,''
    bins=defaultdict(Counter)
    sites=defaultdict(lambda:defaultdict(Counter))
    per_res=defaultdict(Counter)
    page_size=4096
    page_identity_available=all('private_commit_ranges' in s for s in (before,stable))
    changed_pages={}
    capacities=(16580608,33554432,1048576)
    if page_identity_available:
        assert before['page_size_B']==stable['page_size_B']==page_size
        def pages(snapshot,t):
            ranges=snapshot['private_commit_ranges'].get(t,[])
            offsets=set()
            for start,length in ranges:
                assert start%page_size==length%page_size==0
                offsets.update(range(start,start+length,page_size))
            assert len(offsets)*page_size==snapshot['private_allocations'].get(t,{}).get('committed_B',0)
            return offsets
        for t in set(before['private_commit_ranges'])|set(stable['private_commit_ranges']):
            # A reservation whose capacity moves into or out of this sampled class lacks a comparable map.
            if any(t in s['private_allocations'] and t not in s['private_commit_ranges'] for s in (before,stable)):
                continue
            prior,current=pages(before,t),pages(stable,t)
            if prior!=current:
                changed_pages[t]=(current-prior,prior-current)
    raw_events=[]
    grow_tokens={t for t,r in regs.items() if capacity(r)==16580608 and
                 r['committed_B']>before['private_allocations'].get(t,{}).get('committed_B',0)}
    for tick,tid,op,heap,addr,size in page_events:
        if not before['scan_end_qpc_s']*hz<tick<stable['scan_start_qpc_s']*hz: continue
        base,t=locate_page(addr//gran*gran)
        cap=capacity(regs[t]) if t and addr+size<=base+capacity(regs[t]) else 0
        aligned=addr%page_size==0 and size%page_size==0 and 0<size<=0x80000000
        raw_events.append(dict(qpc=tick,tid=tid,op=op,size_B=size,capacity_B=cap,token=t if cap else '',aligned=aligned))
    def comparable(t):
        return page_identity_available and t in stable['private_commit_ranges'] and (
            t not in before['private_allocations'] or t in before['private_commit_ranges'])
    covered=page_identity_available and all(comparable(t) for t in grow_tokens)
    newpages=sum(len(changed_pages[t][0]) for t in grow_tokens if t in changed_pages)
    lostpages=sum(len(changed_pages[t][1]) for t in grow_tokens if t in changed_pages)
    if covered:
        assert (newpages-lostpages)*page_size==sum(regs[t]['committed_B']-
            before['private_allocations'].get(t,{}).get('committed_B',0) for t in grow_tokens)
    samples=[]
    stack_ids={}
    def inside_new_pages(address,size,base,t):
        if t not in changed_pages:
            return
        offset=address-base
        for page in range(offset//page_size*page_size,offset+size,page_size):
            if page in changed_pages[t][0]:
                yield max(offset,page),min(offset+size,page+page_size)
    for (_,address),b in survivors.items():
        base,t=locate_page(address//gran*gran)
        cap=capacity(regs[t]) if t and address+max(1,b.size)<=base+capacity(regs[t]) else 0
        matched={tuple(label(i) for i in stack if 0<i<(1<<63)) for stack in stacks[b.key]}
        if counts[b.key]==1 and len(matched)==1 and (not args.natural_late or b.key not in commit_keys):
            signature=matched.pop()
        elif args.natural_late:
            signature=('unresolved:ambiguous_native_event_or_stack',) if matched else ('unresolved:missing_stack',)
        else:
            raise AssertionError((b.key,counts[b.key],len(matched)))
        sid=stack_ids.setdefault(signature,len(stack_ids)+1)
        overlap=None
        if cap and comparable(t):
            overlap=sum(stop-start for start,stop in inside_new_pages(address,b.size,base,t))
        samples.append(dict(qpc=b.key[0],tid=b.key[1],size_B=b.size,capacity_B=cap,token=t if cap else '',
                            stack_id=sid,growing_target=int(t in grow_tokens),observed_new_page_B=overlap))
        for c in (bins[cap],sites[cap][signature],per_res[(cap,t if cap else '')]):
            c['blocks']+=1;c['bytes']+=b.size
    def committed(snapshot,cap):
        return sum(r['committed_B'] for r in snapshot['private_allocations'].values() if capacity(r)==cap)
    totals=[{'capacity_B':cap,'work_blocks':bins[cap]['blocks'],'work_requested_B':bins[cap]['bytes'],
             'distinct_stacks':len(sites[cap]),'before_commit_B':committed(before,cap),'after_commit_B':committed(after,cap),
             'stable_end_commit_B':committed(stable,cap),'stable_minus_before_commit_B':committed(stable,cap)-committed(before,cap)}
            for cap in sorted(set(capacities)|set(bins),key=lambda c:-bins[c]['bytes'])]
    ranked=[{'capacity_B':c,'blocks':v['blocks'],'bytes':v['bytes'],'stack':list(st)}
            for c in capacities for st,v in sorted(sites[c].items(),key=lambda kv:-kv[1]['bytes'])[:10]]
    mapped=[{'capacity_B':c,'token':t,'blocks':v['blocks'],'tracked_requested_B':v['bytes'],
             'before_commit_B':before['private_allocations'].get(t,{}).get('committed_B',0),
             'stable_end_commit_B':regs[t]['committed_B'] if t else 0} for (c,t),v in per_res.items() if c in capacities]
    assert sum(r['work_blocks'] for r in totals)==len(survivors)
    digest=sha256()
    with (perf/'solo-heap.etl').open('rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''): digest.update(chunk)
    record={'run':identity[0],'pid':identity[1],'creation_filetime':identity[2],'etl_sha256':digest.hexdigest(),
            'qpc_hz':hz,'etl_qpc':[ledger.first,ledger.last],'stable_scan_qpc':limits,'before_cut_work_blocks':len(cuts[0]),
            'after_cut_work_blocks':len(cuts[1]),'stable_across_scan_blocks':len(survivors),
            'stable_across_scan_bytes':sum(b.size for b in survivors.values()),'unmatched_address_blocks':bins[0]['blocks'],
            'unmatched_address_bytes':bins[0]['bytes'],'stack_quality':quality['overall'],'three_capacity_stacks':ranked,
            'three_capacity_reservations':mapped,
            'growing_target_reservations':sorted(grow_tokens),
            'growing_target_total_expand_contract_events':sum(x['token'] in grow_tokens for x in raw_events),
            'growing_target_valid_expand_contract_events':sum(x['token'] in grow_tokens and x['aligned'] for x in raw_events),
            'page_evidence_available':covered,'page_source':'VirtualQueryEx before/stable relative offsets' if covered else None,
            'growing_target_new_pages':newpages if covered else None,
            'growing_target_removed_pages':lostpages if covered else None,
            'growing_target_observed_new_page_work_bytes':sum(s['observed_new_page_B'] for s in samples
                if s['growing_target']) if covered else None}
    if args.natural_late:
        record['birth_window_qpc']=list(intervals[0][:2])
        record['stack_quality_scope']='ETL-born live instances at both field_end scan edges; raw occurrence and stack checked per instance'
        record['observed_at']='same allocation instance present through the field_end scan, before trace close; later free history not recorded'
        unresolved={i for signature,i in stack_ids.items() if signature[0].startswith('unresolved:')}
        record['stack_unresolved_cohort_blocks']=sum(row['stack_id'] in unresolved for row in samples)
    args.out.mkdir(exist_ok=True,parents=True)
    csvfile(args.out/'同次分配栈按预约容量.csv',totals)
    csvfile(args.out/'同次每笔存留分配.csv',sorted(samples,key=lambda x:x['qpc']))
    if raw_events: csvfile(args.out/'同次Windows堆提交与撤回.csv',raw_events)
    if covered and newpages:
        phase_usage=defaultdict(Counter)
        occupied=defaultdict(list)
        for key,b in all_cuts[0].items():
            if all_cuts[1].get(key)!=b:
                continue
            address=key[1]
            base,t=locate_page(address//gran*gran)
            if t not in grow_tokens or address+b.size>base+capacity(regs[t]):
                continue
            intersects=list(inside_new_pages(address,b.size,base,t))
            if not intersects:
                continue
            phase_usage[b.phase]['blocks']+=1
            phase_usage[b.phase]['bytes']+=sum(right-left for left,right in intersects)
            occupied[t].extend(intersects)
        unique=0
        for spans in occupied.values():
            end=0
            for left,right in sorted(spans):
                unique+=max(0,right-max(left,end))
                end=max(end,right)
        assert phase_usage[work]['bytes']==record['growing_target_observed_new_page_work_bytes']
        record['new_page_coverage_by_birth_phase']=phase_usage
        record['new_page_unique_known_survivor_B']=unique
        record['new_page_other_or_unobserved_B']=newpages*page_size-unique
        assert 0<=unique<=newpages*page_size
    (args.out/'同次每笔分配栈索引.json').write_text(json.dumps({i:s for s,i in stack_ids.items()},ensure_ascii=False,indent=1)+'\n',encoding='utf-8')
    (args.out/'同次三种预约与分配栈.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('matched cohort',len(survivors),record['stable_across_scan_bytes'],'missing',bins[0])
    print([r for r in totals if r['capacity_B'] in capacities])
if __name__=='__main__': main()

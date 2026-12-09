"""Inspect every strict retained P1 page whose creating Commit fell in this short native heap capture."""
from collections import defaultdict
from pathlib import Path
import csv
import json
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/'playtest_assets'))
from analyze_party_boss_heap import extract
from party_boss_va import GRANULARITY, token
support=runpy.run_path(str(HERE/'核对回营控件尺寸与合成缓冲寿命.py'))
read=support['read']


def measure(room):
    perf=room/'performance'
    meta=read(perf/'solo-heap.json')
    source=read(room/'P1暖局提交来源.json')
    anchor=read(perf/'return-heap-coverage.json')['markers']['prepare']
    assert source['pid']==meta['pid'] and room.name==source['run']==meta['run'] and source['full_camp_series_and_loss_free']
    hz=meta['qpc_frequency_hz']
    ms=lambda q:round((q/hz-anchor)*1000,4)
    evs,hdr=support['stream'](perf,meta)
    first,last=evs[0].q,evs[-1].q
    origin=defaultdict(list)
    for t in source['transitions']:
        if t['camps']!=[2,3] or t['following_camp']!=4:continue
        assert not t['source_interval_tail_omissions'] and not t['following_interval_tail_omissions']
        for r in t['rows']:
            if r['status']=='last_observed_commit' and r['following_checkpoint']=='same_position_without_observed_reversal' and first<r['commit_qpc']<last:
                assert r['primary_vm_rows_with_same_QPC_TID_flags']==1
                origin[r['commit_qpc'],r['tid'],r['flags'],r['primary_vm_request_extent_B']].append(r)
    va=defaultdict(list)
    with (perf/'party-boss-va.csv').open(encoding='utf-8-sig',newline='') as file:
        for r in csv.DictReader(file):
            iden=(int(r['qpc_ticks']),int(r['tid']),int(r['flags']),int(r['size_B']))
            if iden in origin and r['op']=='98':
                assert int(r['pid'])==meta['pid']
                va[iden].append(r)
    _,engine,stacks=extract(perf/'solo-heap.etl',meta)
    stack_index={(r['qpc'],r['tid'],r['size_B'],r['_address']):r for r in stacks if r['op']==37}
    key=bytes.fromhex(room.name)
    rows=[]
    for iden,matched in sorted(origin.items()):
        q,tid,flags,n=iden
        row=dict(commit_qpc=q,tid=tid,flags=flags,extent_B=n,after_prepare_ms=ms(q),
                 strict_next_camp_B=sum(r['bytes'] for r in matched),
                 pages=[{k:r[k] for k in ('reservation_tag','capacity_B','pages','bytes','following_checkpoint')} for r in matched])
        if len(va[iden])!=1:
            row.update(signed_va_matches=len(va[iden]),exact_heap_expand_matches=None)
            rows.append(row)
            continue
        v=va[iden][0]
        hits=[]
        for ex in evs:
            if ex.op!=37 or ex.tid!=tid or ex.size!=n or abs(ex.q-q)*1000>50*hz or ex.addr%4096 not in (0,4096-64):
                continue
            base=(ex.addr+4095)//4096*4096
            if token(key,base//GRANULARITY*GRANULARITY)==v['first_block_token'] and token(key,(base+n-1)//GRANULARITY*GRANULARITY)==v['last_block_token'] and base%GRANULARITY==int(v['start_in_block_B']):
                hits.append((ex,base))
        row['exact_heap_expand_matches']=len(hits)
        if len(hits)==1:
            ex,base=hits[0]
            info=stack_index[ex.q,tid,ex.size,ex.addr]
            req=next(r for r in evs[ex.seq+1:] if r.heap==ex.heap and r.tid==tid and r.op in (33,34) and r.addr)
            end=next((r for r in evs[req.seq+1:] if r.heap==req.heap and (r.op==35 or
                (r.op==36 and r.addr==req.addr) or (r.op in (33,34) and r.addr and (r.addr==req.addr or r.prev==req.addr)))),None)
            why=None if end is None else 'HeapFree' if end.op==36 else 'HeapRealloc' if end.op==34 and end.prev==req.addr else 'other'
            row.update(expand_qpc=ex.q,expand_after_prepare_ms=ms(ex.q),stack_coverage=info['coverage'],stack=info['stack'],source_from_prior=info['source'],
                       first_same_heap_request_B=req.size,first_request_qpc=req.q,first_request_after_expand_us=round((req.q-ex.q)*1e6/hz,3),
                       same_request_in_new_extent_B=max(0,min(req.addr+req.size,base+n)-max(req.addr,base)),
                       ended_by=why,first_request_lifetime_ms=round((end.q-req.q)*1000/hz,4) if end and why!='other' else None,
                       first_request_end_qpc=end.q if end else None,first_request_end_tid=end.tid if end else None)
        rows.append(row)
    # A 32,801 B allocation can bracket multiple later allocations. Track the same owning heap and pointer to its free.
    clusters=[]
    for ev in evs:
        if ev.op!=33 or ev.size!=32801:
            continue
        sizes=[]; first_group=[]
        for v in evs[ev.seq+1:]:
            if v.tid!=ev.tid or v.heap!=ev.heap:continue
            if v.op in (33,34) and v.size>=5000:
                sizes.append(v.size)
                first_group.append(dict(qpc=v.q,after_prepare_ms=ms(v.q),request_B=v.size))
            if v.op==36 and v.addr==ev.addr:
                if sizes==[5920,65536,65536,65536,65536]:
                    clusters.append(dict(tid=ev.tid,first_request_qpc=ev.q,first_request_after_prepare_ms=ms(ev.q),first_request_B=ev.size,
                        ending_qpc=v.q,end_after_prepare_ms=ms(v.q),contained_requests_5000B_or_larger=first_group))
                break
    stamps=[]
    with (room/'lua_player01_test_account1.log').open(encoding='utf-8-sig') as native:
        for line in native:
            if 'event=NATURAL_RESULT ' not in line and 'event=NATURAL_ACCOUNT ' not in line:
                continue
            match=re.search(r'event=(NATURAL_RESULT|NATURAL_ACCOUNT) counter_ns=(\d+) seat=1 ',line)
            if match:
                q=(int(match.group(2))*hz+500_000_000)//1_000_000_000
                if first<=q<=last:
                    assert 'run='+room.name in line
                    stamps.append(dict(event=match.group(1),qpc=q,after_prepare_ms=ms(q)))
    for stamp in stamps:
        after=[g for g in clusters if g['first_request_qpc']>=stamp['qpc']]
        if after:
            group=min(after,key=lambda x:x['first_request_qpc'])
            stamp.update(time_until_next_matching_allocation_group_ms=round((group['first_request_qpc']-stamp['qpc'])*1000/hz,4),
                next_matching_group_qpc=group['first_request_qpc'])
    return dict(room=room.name,engine_sha256=engine,PID=meta['pid'],heap_header=hdr,trace_qpc=[first,last],strict_rows=rows,
                total_strict_B=sum(r['strict_next_camp_B'] for r in rows),repeatable_allocation_groups=clusters,native_probe_timestamps=stamps)


if __name__=='__main__':
    room=Path(sys.argv[1])
    data=measure(room)
    (room/'短堆窗所有线程的跨营提交.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('rows',len(data['strict_rows']),'strict B',data['total_strict_B'],'groups',len(data['repeatable_allocation_groups']))

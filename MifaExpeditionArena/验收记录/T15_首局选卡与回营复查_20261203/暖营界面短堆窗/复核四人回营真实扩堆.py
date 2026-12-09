"""Join this P1 camp's UI-sized Commit and HeapExpand by process, address, thread and time."""
from pathlib import Path
from bisect import bisect_right
from collections import defaultdict
import csv
import json
import sys

ASSETS=Path(__file__).resolve().parents[3]/'playtest_assets'
sys.path.insert(0,str(ASSETS))
from analyze_party_boss_heap import extract, mapped_pages, page_sets, read, ranges
from party_boss_va import GRANULARITY, token
import heap_etl_report as etw

PAGE=4096
SIZE=108*1024


def first_allocation_after_expand(etl, pid, hz, measurements):
    expansions={}
    clocks=defaultdict(list)
    for r in measurements:
        if r['exact_heap_matches']==1:
            k=(r['heap_qpc'],r['tid'])
            expansions[k]=r
            clocks[k[1]].append(k[0])
    for ticks in clocks.values():
        ticks.sort()
    raw={}
    def collect(event):
        h=event.header
        if h.pid!=pid or h.tid not in clocks or bytes(h.provider)!=etw.HEAP:
            return
        op=h.descriptor_other[3]
        key=(h.qpc,h.tid)
        if op==37 and key in expansions:
            heap,n,addr=etw.payload_fields(event,op)
            assert n==SIZE and key not in raw
            raw[key]=(heap,(addr+PAGE-1)//PAGE*PAGE)
        if op not in (33,34):
            return
        i=bisect_right(clocks[h.tid],h.qpc)-1
        if i<0:
            return
        key=(clocks[h.tid][i],h.tid)
        if key not in raw or (h.qpc-key[0])*1000>2*hz:
            return
        heap,start=raw[key]
        fields=etw.payload_fields(event,op)
        if fields[0]!=heap:
            return
        addr,n=(fields[2],fields[1]) if op==33 else (fields[1],fields[3])
        if not addr:
            return
        entries=expansions[key].setdefault('first_same_heap_requests_within_2ms',[])
        if entries and entries[0]['qpc']!=h.qpc:
            return
        overlap=max(0,min(addr+n,start+SIZE)-max(addr,start))
        entries.append(dict(qpc=h.qpc,opcode=op,requested_B=n,same_committed_B=overlap,
            delta_us=round((h.qpc-key[0])*1e6/hz,3)))
    if expansions:
        check=etw.read_etl(etl,collect)
        assert check['qpc_frequency_hz']==hz and set(raw)==set(expansions)


def measure(room):
    perf=room/'performance'
    meta=read(perf/'solo-heap.json')
    owner=read(perf/'seat_processes.json')['seats']['1']
    vm=read(perf/'party-soak-vm/receipt.json')
    mark=read(perf/'return-heap-coverage.json')
    assert room.name==meta['run']==vm['run']==mark['run']
    assert meta['pid']==owner['pid'] and meta['creation_filetime']==owner['process_start_filetime']
    assert meta['status']=='stopped' and meta['suite']=='party_return_to_camp' and meta['stack_opcodes']==[37,42]
    assert meta['guard_exit_code']==meta['stop_result']==meta['start_result']==meta['events_lost']==meta['log_buffers_lost']==0
    assert not vm['errors'] and not any(vm[k] for k in ('events_lost','realtime_buffers_lost','consumer_events_lost'))
    hz=meta['qpc_frequency_hz']
    assert hz==vm['frequency_hz']
    snaps=[read(perf/f'party-boss-pages-{stage}.json') for stage in ('before','after','following_camp')]
    assert all(s['pid']==owner['pid'] and s['run']==room.name and s['creation_filetime']==meta['creation_filetime'] for s in snaps)
    lo,hi=snaps[0]['scan_end_qpc_s'],snaps[1]['scan_start_qpc_s']
    anchor=mark['markers']['prepare']
    assert meta['enabled_qpc_s']<=lo<anchor<anchor+.25<hi<=meta['stop_requested_qpc_s']
    blocks={}
    conflicts=set()
    for s in snaps:
        for tag,v in s['capacity_blocks'].items():
            if tag in blocks and blocks[tag]!=v: conflicts.add(tag)
            blocks[tag]=v
    for tag in conflicts: del blocks[tag]
    before,after,following=map(page_sets,snaps)
    header,engine,heap_events=extract(perf/'solo-heap.etl',meta)
    prior=ASSETS.parent/'验收记录/T15-06_选卡与回营内存复测_20261129/回营内存/13_已有堆栈与分配来源/结算回营与营地按钮/两房同栈分配与引擎类型.json'
    old=read(prior)
    image_metadata=read(prior.with_name('回营堆指令与映像元数据.json'))
    assert image_metadata['pe_sha256']==engine
    labels={}
    for arm in old['arms']:
        for stack in arm['direct_commit']:
            for f in stack['mapped_frames']:
                labels.setdefault(f['frame'],set()).update(f['names'])
    key=bytes.fromhex(room.name)
    expansions=[]
    for e in heap_events:
        addr=e.pop('_address')
        if e['op']!=37 or not lo<=e['qpc']/hz<=hi or e['coverage']!='exact' or addr%PAGE not in (0,PAGE-64):
            continue
        n=e['size_B']
        if n!=SIZE: continue
        first=(addr+PAGE-1)//PAGE*PAGE
        pages=mapped_pages(blocks,token(key,first//GRANULARITY*GRANULARITY),first%GRANULARITY,n,
            token(key,(first+n-1)//GRANULARITY*GRANULARITY))
        if len(pages)*PAGE==SIZE:
            expansions.append((e,pages))
    primary=set()
    with (perf/'party-soak-vm/vm.csv').open(encoding='utf-8-sig',newline='') as stream:
        for row in csv.DictReader(stream):
            if (row['seat'],row['flags'],row['op'],int(row['size_B']))==('1','4096','98',SIZE):
                assert int(row['pid'])==owner['pid']
                q=int(row['qpc_ticks'])
                if anchor<=q/hz<anchor+.25: primary.add((q,int(row['tid'])))
    measured=[]
    with (perf/'party-boss-va.csv').open(encoding='utf-8-sig',newline='') as stream:
        for row in csv.DictReader(stream):
            q,tid=int(row['qpc_ticks']),int(row['tid'])
            if (q,tid) not in primary or (row['op'],row['flags'],int(row['size_B']))!=('98','4096',SIZE):
                continue
            assert int(row['pid'])==owner['pid']
            pages=mapped_pages(blocks,row['first_block_token'],int(row['start_in_block_B']),SIZE,row['last_block_token'])
            hits=[e for e,p in expansions if p==pages and e['tid']==tid and abs(e['qpc']-q)*1000/hz<=50]
            record=dict(qpc=q,tid=tid,after_prepare_ms=round((q/hz-anchor)*1000,4),
                exact_heap_matches=len(hits),signed_native_pages=ranges(pages),new_then_in_following_camp_B=len((after-before)&following&pages)*PAGE)
            if len(hits)==1:
                e=hits[0]
                record.update(heap_qpc=e['qpc'],heap_minus_commit_ms=round((e['qpc']-q)*1000/hz,5),
                    stack=e['stack'],named_render_frames={f:sorted(labels[f]) for f in e['stack'] if f in labels},
                    other_native_source=e['source'])
            measured.append(record)
    assert primary=={(a['qpc'],a['tid']) for a in measured} and len(primary)==len(measured)
    first_allocation_after_expand(perf/'solo-heap.etl',owner['pid'],hz,measured)
    return dict(room=room.name,seat=1,pid=owner['pid'],engine_sha256=engine,prepare_qpc_s=anchor,
        scan_window_qpc_s=[lo,hi],signed_108KiB_requests=measured,heap_header=header)


if __name__=='__main__':
    room=Path(sys.argv[1]); result=measure(room)
    Path(sys.argv[2]).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('108 KiB requests',len(result['signed_108KiB_requests']))

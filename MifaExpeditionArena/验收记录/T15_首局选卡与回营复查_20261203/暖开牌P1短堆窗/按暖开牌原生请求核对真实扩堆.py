"""Check selected native requests against actual P1 HeapExpand stack ranges. All addresses remain in memory."""
from collections import defaultdict
import argparse
import csv
import json
from pathlib import Path
import sys


def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))


def collect(room, sizes, calibration=False):
    project=next(p for p in Path(__file__).resolve().parents if (p/'header.project').exists())
    sys.path.insert(0,str(project/'playtest_assets'))
    from analyze_party_boss_heap import extract,va_chunks
    from party_boss_va import GRANULARITY,token
    perf=room/'performance'
    meta=read(perf/'solo-heap.json')
    owner=read(perf/'seat_processes.json')['seats']['1']
    target=read(perf/('party-boss-heap-target.json' if calibration else 'party-menu-heap-target.json'))
    receipt=read(perf/'party-soak-vm/receipt.json')
    assert meta['run']==target['run']==room.name==receipt['run'] and meta['pid']==target['pid']==owner['pid']
    assert meta['creation_filetime']==target['creation_filetime']==owner['process_start_filetime']
    assert meta['stack_opcodes']==[37,42] and meta['status']=='stopped' and meta['guard_exit_code']==0
    assert all(meta[k]==0 for k in ('start_result','stop_result','events_lost','log_buffers_lost'))
    assert all(receipt[k]==0 for k in ('events_lost','realtime_buffers_lost','consumer_events_lost'))
    hz=meta['qpc_frequency_hz'];assert hz==receipt['frequency_hz']
    lo,hi=meta['enabled_qpc_s'],meta['stop_requested_qpc_s']
    traced_menu=None
    if not calibration:
        cov=read(perf/'party-warm-menu-coverage.json')
        assert cov['run']==room.name
        traced_menu=cov['full_menu_inside_trace']
        if not traced_menu:
            return dict(room=room.name,pid=owner['pid'],live_menu_fully_covered=False,
                        coverage=cov,requests=[],status="target_menu_outside_complete_trace")
        lo,hi=cov['rebuild_ns']/1e9,cov['click_ns']/1e9
    header,engine,events=extract(perf/'solo-heap.etl',meta)
    known_blocks={}
    key=bytes.fromhex(room.name)
    for e in events:
        address=e.pop('_address');n=e['size_B']
        e['_segs']={}
        if e['op']!=37 or address%4096 not in (0,4096-64) or n<=0 or n%4096:continue
        a=((address+4095)//4096)*4096
        for block in range(a//GRANULARITY*GRANULARITY,a+n,GRANULARITY):
            tag=token(key,block)
            known_blocks[tag]=block
            e['_segs'][tag]=max(0,a-block),min(GRANULARITY,a+n-block)
    primary=defaultdict(int)
    with (perf/'party-soak-vm/vm.csv').open(encoding='utf-8-sig',newline='') as stream:
        for row in csv.DictReader(stream):
            if row['seat']!='1':continue
            assert int(row['pid'])==owner['pid']
            q,tid,op,flags,n=map(int,(row['qpc_ticks'],row['tid'],row['op'],row['flags'],row['size_B']))
            if op==98 and flags&4096 and n in sizes and lo<=q/hz<=hi:primary[q,tid,n,flags]+=1
    held=defaultdict(list)
    if not calibration:
        origin=read(room/'P1暖局提交来源.json')
        assert origin['run']==room.name and origin['pid']==owner['pid'] and origin['full_camp_series_and_loss_free']
        for tr in origin['transitions']:
            for row in tr['rows']:
                if row['capacity_B']==16580608 and row['status']=='last_observed_commit':
                    held[row['commit_qpc'],row['tid']].append(dict(tag=row['reservation_tag'],pages=row['pages'],bytes=row['bytes'],following=row['following_checkpoint']))
    out=[]
    with (perf/'party-boss-va.csv').open(encoding='utf-8-sig',newline='') as stream:
        for v in csv.DictReader(stream):
            q,tid,flags,n,off=map(int,(v['qpc_ticks'],v['tid'],v['flags'],v['size_B'],v['start_in_block_B']))
            assert int(v['pid'])==owner['pid']
            if int(v['op'])!=98 or (q,tid,n,flags) not in primary:continue
            assert primary.pop((q,tid,n,flags))==1
            chunks,known=va_chunks(v,off,n,key,known_blocks)
            hits=[]
            for e in events:
                if e['op']!=37 or e['tid']!=tid or abs(q-e['qpc'])*1000>50*hz:continue
                overlap=sum(max(0,min(b,e['_segs'][block][1])-max(a,e['_segs'][block][0])) for block,(a,b) in chunks.items() if block in e['_segs'])
                if overlap:
                    hits.append(dict(heap_qpc=e['qpc'],heap_size_B=e['size_B'],covered_B=overlap,dt_ms=(e['qpc']-q)*1000/hz,
                                     stack=e['stack'],source=e['source'],stack_status=e['coverage']))
            exact=known and len(hits)==1 and hits[0]['covered_B']==n and hits[0]['stack_status']=='exact'
            out.append(dict(qpc=q,tid=tid,extent_B=n,flags=flags,signed_bounds_resolved=known,
                            full_request_has_one_real_heap_stack=exact,possible_heap_expands=hits,
                            P1_capacity_pages_attributed_to_this_stack=held[q,tid] if exact else [],
                            P1_capacity_pages_with_only_VA_source=held[q,tid] if not exact else []))
    if primary:raise ValueError('Missing signed target-P1 VA record for an original native request')
    return dict(room=room.name,pid=owner['pid'],engine_sha256=engine,etl_header=header,live_menu_fully_covered=traced_menu,requests=out)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('room',type=Path);ap.add_argument('output',type=Path);ap.add_argument('--c-calibration',action='store_true')
    args=ap.parse_args();d=collect(args.room,{24576} if args.c_calibration else {520*1024,524*1024},args.c_calibration)
    args.output.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('requests',len(d['requests']),'full unique P1 stacks',sum(r['full_request_has_one_real_heap_stack'] for r in d['requests']))


"""Compare all heap extension sizes on the measured camp compositor with signed VM events and following-camp pages."""
import csv
import hashlib
import json
import runpy
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]/'playtest_assets'))
from analyze_party_boss_heap import extract
from party_boss_va import GRANULARITY, token
analysis = runpy.run_path(str(HERE/'核对回营控件尺寸与合成缓冲寿命.py'))
read = analysis['read']


def audit(room):
    perf = room/'performance'
    signature = read(room/'回营控件申请顺序与寿命.json')
    stages = read(room/'P1暖局提交来源.json')
    owner = read(perf/'seat_processes.json')
    vm = read(perf/'party-soak-vm/receipt.json')
    meta = read(perf/'solo-heap.json')
    assert all(v['run']==room.name for v in [stages,owner,vm,meta]) and signature['room']==room.name
    pid = owner['seats']['1']['pid']
    assert signature['p1_pid']==stages['pid']==meta['pid']==pid and meta['creation_filetime']==owner['seats']['1']['process_start_filetime']
    assert stages['full_camp_series_and_loss_free'] and not vm['errors']
    assert not any(vm[k] for k in ('events_lost','realtime_buffers_lost','consumer_events_lost'))
    hz, at, tid = vm['frequency_hz'],signature['prepare_qpc'],signature['render_tid']
    assert hz == meta['qpc_frequency_hz']
    assert signature['source_order_exact']
    draw = {r['qpc']:r for r in signature['matched_allocations']}
    source_at = read(perf/'return-heap-coverage.json')['markers']['prepare']
    assert abs(at/hz-source_at) < 1/hz and meta['enabled_qpc_s']<source_at-.25 and meta['stop_requested_qpc_s']>source_at+.25
    log = defaultdict(list)
    context = defaultdict(Counter)
    with (perf/'party-soak-vm/vm.csv').open(encoding='utf-8-sig',newline='') as file:
        for r in csv.DictReader(file):
            if r['seat']!='1' or r['op']!='98' or r['flags']!='4096':
                continue
            assert int(r['pid'])==pid
            q, who, size = int(r['qpc_ticks']),int(r['tid']),int(r['size_B'])
            if at-hz//4<=q<at+hz//4:
                phase = 'before' if q<at else 'after'
                context[phase+'_all_P1_threads'][size]+=1
                if who==tid:
                    context[phase+'_compositor_TID'][size]+=1
                    log[q,who,size].append(r)
    native_va = defaultdict(list)
    with (perf/'party-boss-va.csv').open(encoding='utf-8-sig',newline='') as file:
        for r in csv.DictReader(file):
            ident = int(r['qpc_ticks']),int(r['tid']),int(r['size_B'])
            if ident in log and (r['op'],r['flags'])==('98','4096'):
                assert int(r['pid'])==pid
                native_va[ident].append(r)
    assert set(log)==set(native_va)
    history = next(t for t in stages['transitions'] if t['camps']==[2,3] and t['following_camp']==4)
    assert not history['source_interval_tail_omissions'] and not history['following_interval_tail_omissions']
    close = defaultdict(list)
    for row in history['rows']:
        if row['status']!='last_observed_commit':
            continue
        ident = row['commit_qpc'], row['tid'], row['primary_vm_request_extent_B']
        if ident in log and row['flags']==4096:
            assert row['primary_vm_rows_with_same_QPC_TID_flags']==1
            close[ident].append({k:row[k] for k in ('capacity_B','reservation_tag','pages','bytes','following_checkpoint')})
    events,_ = analysis['stream'](perf,meta)
    header,engine,all_expands = extract(perf/'solo-heap.etl',meta)
    assert not any(v for k,v in header.items() if 'lost' in k)
    annotated = {(r['qpc'],r['tid'],r['size_B'],r['_address']):r for r in all_expands if r['op']==37}
    extent_rows = []
    ms = lambda tick: round((tick-at)*1000/hz,4)
    key = bytes.fromhex(room.name)
    for ev in events:
        if ev.tid!=tid or ev.op!=37 or not at<=ev.q<at+hz//4:
            continue
        annotation = annotated[ev.q,tid,ev.size,ev.addr]
        raw_base = (ev.addr+4095)//4096*4096
        form_ok = ev.addr%4096 in (0,4096-64) and ev.size%4096==0
        toks = token(key,(raw_base//GRANULARITY)*GRANULARITY),token(key,((raw_base+ev.size-1)//GRANULARITY)*GRANULARITY)
        hits = [(ident,r) for ident,rows in native_va.items()
                if ident[0]>=at and abs(ev.q-ident[0])*1000/hz<=50 and ident[2]==ev.size for r in rows
                if form_ok and r['first_block_token']==toks[0] and r['last_block_token']==toks[1]
                and int(r['start_in_block_B'])==raw_base%GRANULARITY]
        req = next((v for v in events[ev.seq+1:] if v.tid==tid and v.heap==ev.heap and v.op in (33,34) and v.addr),None)
        assert req is not None
        overlap = max(0, min(raw_base+ev.size,req.addr+req.size)-max(raw_base,req.addr))
        out=dict(qpc=ev.q,after_prepare_ms=ms(ev.q),extent_B=ev.size,exact_stack=annotation['coverage']=='exact',
                 engine_source=annotation['source'],stack=annotation['stack'],native_heap_start_page_alignment=ev.addr%4096,
                 exact_VM_matches=len(hits),first_same_heap_request=dict(qpc=req.q, tid=req.tid, bytes=req.size,
                 after_prepare_ms=ms(req.q),after_expand_us=round((req.q-ev.q)*1e6/hz,2),overlap_with_extent_B=overlap),
                 ordered_control=draw[req.q]['field'] if req.q in draw else None)
        if len(hits)==1:
            ident,_ = hits[0]
            assert len(log[ident])==1
            pages = close[ident]
            stable = sum(r['bytes'] for r in pages if r['following_checkpoint']=='same_position_without_observed_reversal')
            assert sum(r['bytes'] for r in pages)<=ev.size
            out.update(vm_qpc=ident[0],vm_after_prepare_ms=ms(ident[0]),signed_first_and_last_block=list(toks),
                       start_in_first_64KiB_B=raw_base%GRANULARITY,
                       captured_new_pages_in_two_capacity_groups=pages,strict_next_camp_B=stable)
        extent_rows.append(out)
    all_draw = [r for r in extent_rows if r['ordered_control'] and r['first_same_heap_request']['overlap_with_extent_B']>0]
    confirmed = [r for r in all_draw if r['exact_stack'] and r['exact_VM_matches']==1]
    return dict(room=room.name,pid=pid,render_tid=tid,engine_sha256=engine,etl_header=header,
                compositor_minus250_to_plus250_context=dict(context),post_250ms_heap_extends=extent_rows,
                ordered_draw_count=len(draw),ordered_draw_request_B=sum(r['bytes'] for r in draw.values()),
                compositor_all_post_direct_commit_B=sum(size*count for size,count in context['after_compositor_TID'].items()),
                all_compositor_post_external_vm_count=sum(context['after_compositor_TID'].values()),
                source_draws_with_positive_overlap_and_unique_stack_and_VM=len(confirmed),
                source_draw_direct_extent_B=sum(r['extent_B'] for r in confirmed),
                source_draw_strict_next_camp_B=sum(r['strict_next_camp_B'] for r in confirmed),
                source_draw_requested_ranges_intersection_with_new_extents_B=sum(r['first_same_heap_request']['overlap_with_extent_B'] for r in confirmed))


if __name__=='__main__':
    room = Path(sys.argv[1])
    data = audit(room)
    path = room/'同次合成各尺寸扩堆与下一营页.json'
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print({k:v for k,v in data.items() if isinstance(v,int)})

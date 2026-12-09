"""Verify whether each 24 KiB P1 native commit in the archived C targeted heap window has a unique same-page stack."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import sys


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def measure(room):
    report = read(room / "暖首领P1堆扩展与跨营页.json")
    perf = room / "performance"
    manifest = read(perf / "seat_processes.json")
    heap = read(perf / "solo-heap.json")
    vm = read(perf / "party-soak-vm/receipt.json")
    assert report['pid'] == manifest['seats']['1']['pid'] == heap['pid']
    assert room.name == report['run'] == vm['run'] == heap['run'] == manifest['run']
    assert not any(heap[k] for k in ('events_lost','log_buffers_lost'))
    assert not any(vm[k] for k in ('events_lost','realtime_buffers_lost','consumer_events_lost'))
    assert report['final_va_receipt_verified']
    freq = vm['frequency_hz']
    groups = defaultdict(list)
    for line in (room / manifest['seats']['1']['log']).read_bytes().splitlines():
        if b'event=NATURAL_MARK ' not in line or b'source_event=BOSS_WARN ' not in line:
            continue
        f = dict(re.findall(rb'\b(\w+)=([^\s]+)',line))
        assert f[b'run'].decode() == room.name and f[b'client'] == b'1'
        q = int(f[b'counter_ns'])
        if heap['enabled_qpc_s'] < q/1e9 < heap['stop_requested_qpc_s']:
            groups[int(f[b'group']),int(f[b'tick']),f[b'kind'].decode()].append(q)
    extents = (24576,532480,536576)
    commits = {}
    with (perf / 'party-soak-vm/vm.csv').open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            q, tid, size = int(row['qpc_ticks']), int(row['tid']), int(row['size_B'])
            if row['seat']=='1' and int(row['op'])==98 and int(row['flags'])==4096 and size in extents and heap['enabled_qpc_s']<=q/freq<=heap['stop_requested_qpc_s']:
                assert int(row['pid']) == report['pid'] and (q,tid,size) not in commits
                commits[q,tid,size] = True
    rows = []
    for evt in report['real_heap_events']:
        if evt['op']!=37 or evt['size_B'] not in extents:
            continue
        size = evt['size_B']
        assert evt['coverage']=='exact' and evt['in_complete_scan_window']
        assert sum(n for ranges in evt['capacity_page_ranges'].values() for _,n in ranges)==size
        matches = evt['same_tid_VA_commits_within_50ms']
        assert len(matches)==1 and matches[0]['flags']==4096 and matches[0]['overlap_B']==size
        key = round(matches[0]['qpc_s']*freq), evt['tid'], size
        assert commits.pop(key)
        assert size == evt['added_at_post_B'] == evt['same_positions_at_camp_B']
        group = min(groups,key=lambda g:abs(max(groups[g])-key[0]*1000000000//freq))
        after = (key[0]*1000000000//freq-max(groups[group]))/1000000
        rows.append(dict(group=group[0],tick=group[1],kind=group[2],warned_lanes=len(groups[group]),
                         vm_qpc=key[0],tid=key[1],bytes=size,ms_after_last_warning=after,expand_qpc=evt['qpc'],
                         heap_minus_va_ms=(evt['qpc']-key[0])*1000/freq,exact_va_and_heap_overlap_B=size,
                         next_observed_camp_B=evt['same_positions_at_camp_B'],callsite=evt['source'],
                         stack=evt['stack'],anonymous_page_offsets_B=evt['capacity_page_ranges']))
    return dict(room=room.name,pid=heap['pid'],engine_sha256=report['engine_sha256'],frequency_hz=freq,
                groups=[dict(group=k[0],tick=k[1],kind=k[2],lanes=len(v),first_ns=min(v),last_ns=max(v)) for k,v in groups.items()],
                matched=len(rows),sizes_B=dict(Counter(r['bytes'] for r in rows)),
                unmatched_native=[dict(qpc=q,tid=t,bytes=n) for q,t,n in commits],matches=rows)


if __name__=='__main__':
    room,out=map(Path,sys.argv[1:])
    result=measure(room)
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(result['matched'],result['sizes_B'],len(result['unmatched_native']))


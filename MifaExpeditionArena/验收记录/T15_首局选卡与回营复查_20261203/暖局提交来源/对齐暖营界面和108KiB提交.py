"""Relate real four-player 108 KiB commits to the new camp and to the next camp's page map."""
from bisect import bisect_left
from collections import defaultdict
import csv
import json
from pathlib import Path
import re
import sys

SIZE = 108 * 1024
CAPACITY = 16580608
FIELD = re.compile(rb'\b(\w+)=([^\s]+)')


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def entries(path, room, seat):
    resets = {}
    accounts = {}
    with path.open('rb') as stream:
        for line in stream:
            if not (b'source_event=TRAINING_PHASE ' in line and b' phase=prepare ' in line
                    or b' event=NATURAL_ACCOUNT ' in line):
                continue
            f = dict(FIELD.findall(line))
            assert f[b'run'].decode() == room and int(f[b'client']) == seat
            target = resets if f[b'event'] == b'NATURAL_MARK' else accounts
            rnd = int(f[b'round'])
            assert rnd not in target
            target[rnd] = int(f[b'counter_ns'])
    return resets, accounts


def measure(room):
    perf = room/'performance'
    owner = read(perf/'seat_processes.json')
    vm = read(perf/'party-soak-vm/receipt.json')
    assert room.name == owner['run'] == vm['run']
    assert not vm['errors'] and not any(vm[k] for k in ('events_lost','realtime_buffers_lost','consumer_events_lost'))
    hz = vm['frequency_hz']
    events = defaultdict(list)
    with (perf/'party-soak-vm/vm.csv').open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            if (row['op'],row['flags'],int(row['size_B'])) != ('98','4096',SIZE):
                continue
            seat = int(row['seat'])
            assert owner['seats'][str(seat)]['pid'] == int(row['pid'])
            events[seat].append((int(row['qpc_ticks']),int(row['tid'])))
    history = read(room/'P1暖局提交来源.json')
    assert history['run'] == room.name and history['pid'] == owner['seats']['1']['pid']
    assert history['full_camp_series_and_loss_free']
    stable = defaultdict(int)
    for tr in history['transitions']:
        if tr['camps'][0] not in (1,2) or tr['following_camp'] is None:
            continue
        for row in tr['rows']:
            if (row['capacity_B']==CAPACITY and row['status']=='last_observed_commit'
                    and row['following_checkpoint']=='same_position_without_observed_reversal'
                    and row['primary_vm_request_extent_B']==SIZE):
                stable[row['commit_qpc'],row['tid']] += row['bytes']
    assert all(0 < count <= SIZE for count in stable.values())
    data = []
    for seat in range(1,5):
        starts, accounts = entries(room/owner['seats'][str(seat)]['log'], room.name, seat)
        assert set(starts) >= {2,3,4,5}
        seq = sorted(events[seat])
        for rnd in (3,4):
            at = starts[rnd]
            assert at <= accounts[rnd]
            lo, mid, hi = [bisect_left(seq,((at+d)*hz//1_000_000_000,0)) for d in (-250_000_000,0,250_000_000)]
            after = []
            for q,tid in seq[mid:hi]:
                elapsed = q*1000/hz - at/1e6
                after.append(dict(qpc=q,tid=tid,ms_after_prepare=round(elapsed,4),
                    stable_bytes=stable.get((q,tid),0) if seat==1 else None))
            data.append(dict(seat=seat,pid=owner['seats'][str(seat)]['pid'],camp_number=rnd-1,
                prepare_ns=at,account_readback_ms=round((accounts[rnd]-at)/1e6,4),
                requests_previous_250ms=len(seq[lo:mid]),requests_following_250ms=len(after),
                same_seat_total_108KiB_requests=len(seq),after=after))
    return dict(room=room.name,rows=data,strict_P1_pages_B=sum(r['stable_bytes'] for row in data if row['seat']==1 for r in row['after']))


if __name__ == '__main__':
    folder = Path(__file__).resolve().parent
    for name in sys.argv[1:]:
        room = folder.parent/name
        result = measure(room)
        (room/'回营后250毫秒的108KiB提交.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(name,sum(r['requests_previous_250ms'] for r in result['rows']),sum(r['requests_following_250ms'] for r in result['rows']),result['strict_P1_pages_B'])

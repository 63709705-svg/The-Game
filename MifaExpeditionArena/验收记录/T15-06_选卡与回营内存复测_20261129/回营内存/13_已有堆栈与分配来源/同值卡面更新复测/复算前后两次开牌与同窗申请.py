"""Compare exactly matching engine stacks around the two real menus in paired one-player traces."""
import argparse
import csv
import json
import re
import runpy
from collections import Counter
from pathlib import Path
from statistics import median

OUT = Path(__file__).resolve().parent
BEFORE = OUT.parent / '单局自然晚潮分配'
LEVELS = (25, 26)


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def cards(room):
    records = {n: {} for n in LEVELS}
    by_tick = {}
    with next(room.glob('lua_player01_*.log')).open('rb') as log:
        for line in log:
            if b'[MIFA] ' not in line:
                continue
            if not any(k in line for k in (b'event=CHOICE_OFFER ', b'event=CHOICE_OPEN ',
                                            b'event=CHOICE_APPLIED ', b'event=SOAK30_SAMPLE ')):
                continue
            row = {k.decode(): v.decode() for k,v in re.findall(rb'(\w+)=([^\s]+)',line.split(b'[MIFA] ',1)[1])}
            assert row['run'] == room.name
            if row['round'] != '1':
                continue
            if row['event'] == 'SOAK30_SAMPLE':
                target = by_tick.get(int(row['tick']))
                if target and row['phase'] == 'choice' and 'first_choice_qpc_s' not in target:
                    target['first_choice_qpc_s'] = int(row['counter_ns']) / 1e9
                continue
            for level, record in records.items():
                if row['batch'] != f'r1.level{level}':
                    continue
                if row['event'] == 'CHOICE_OFFER':
                    record['options'] = row['options']
                elif row['event'] == 'CHOICE_OPEN':
                    record['tick'] = int(row['tick'])
                    by_tick[record['tick']] = record
                else:
                    record['pick'] = row['option']
                    record['click_source'] = row['origin']
    assert all({'first_choice_qpc_s', 'tick', 'pick', 'options', 'click_source'} <= r.keys() for r in records.values())
    return records


def game_suffix(frames):
    start = next((i for i,frame in enumerate(frames) if frame.startswith('Game_x64h.exe+')),None)
    return tuple(frames[start:]) if start is not None else ()


def requests(rows):
    groups = {}
    for tag in ('heap_expand_game_stack_2', 'heap_expand_game_stack_3', 'heap_expand_game_stack_4'):
        used = [r for r in rows if r['kind'] == tag]
        lived = [float(r['observed_lifetime_ms']) for r in used if r['ended_qpc']]
        groups[tag] = dict(count=len(used), bytes=sum(int(r['size_B']) for r in used),
                           sizes_B=sorted(Counter(int(r['size_B']) for r in used).items()),
                           observed_lifetime_ms_min_median_max=[min(lived),median(lived),max(lived)] if lived else [],
                           still_live_at_trace_end_B=sum(int(r['size_B']) for r in used if not r['ended_qpc']))
    return groups


def compare(room, metrics, commit_name, reference, common_duration=None):
    perf = room / 'performance'
    meta = load(perf/'solo-heap.json')
    actual = load(metrics/commit_name)
    assert meta['run'] == actual['run'] == room.name and meta['pid'] == actual['pid']
    assert reference['real_pe_sha256'] == actual['real_pe_sha256']
    assert meta['events_lost'] == meta['log_buffers_lost'] == 0 and meta['status'] == 'stopped'
    hz = meta['qpc_frequency_hz']
    start = load(perf/'natural-regions-field_start.json')
    stop = load(perf/'natural-regions-field_end.json')
    begin,end = start['scan_end_qpc_s'],stop['scan_start_qpc_s']
    assert meta['enabled_qpc_s'] <= begin < end <= meta['stop_requested_qpc_s']
    if common_duration is None:
        return end-begin
    refstacks = {game_suffix(s['frames']):s['id'] for s in reference['stacks'] if game_suffix(s['frames'])}
    labels = {s['id']:refstacks.get(game_suffix(s['frames'])) for s in actual['stacks']}
    with (metrics/'扩堆同栈请求逐笔申请.csv').open(encoding='utf-8-sig',newline='') as f:
        rows = list(csv.DictReader(f))
    def window(lo,hi):
        chosen = [r for r in actual['events'] if lo <= r['qpc']/hz <= hi]
        groups = Counter()
        for r in chosen:
            cap = r.get('reservation_sizes_B',{}).get('field_start')
            key = (r['op'], cap, r.get('stack_id'), labels.get(r.get('stack_id')))
            groups[key] += r['size_B']
        return dict(start_qpc_s=lo,end_qpc_s=hi,requests=requests([r for r in rows if lo<=int(r['qpc'])/hz<=hi]),
                    actual_heap_commits=[dict(op=k[0],capacity_B=k[1],this_stack=k[2],reference_stack=k[3],
                                              bytes=v,count=sum((r['op'], r.get('reservation_sizes_B',{}).get('field_start'),
                                                                r.get('stack_id'))==k[:3] for r in chosen))
                                         for k,v in groups.items()])
    offers = cards(room)
    for record in offers.values():
        qpc = record['first_choice_qpc_s']
        record['within_same_length_window'] = begin <= qpc-.2 and qpc+.2 <= begin+common_duration
        record['fully_in_trace'] = meta['enabled_qpc_s'] <= qpc-.2 and qpc+.2 <= meta['stop_requested_qpc_s']
        record['centered_400ms'] = window(qpc-.2,qpc+.2) if record['fully_in_trace'] else None
    duration = dict(windows_qpc_s=[begin,end],common_duration_s=common_duration,trigger_tick=meta['native_battle_tick'],
                    meta= {k:meta[k] for k in ('enabled_qpc_s','stop_requested_qpc_s','etl_bytes','stop_reason')})
    observe = runpy.run_path(str(BEFORE/'核对九局与新单局晚潮.py'))['obs']
    workload = observe(room,[1])[0]
    return dict(run=room.name,pid=meta['pid'],play=workload,coverage=duration,menus=offers,
                common_window=window(begin,begin+common_duration), measured_windows=window(begin,end))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old',type=Path)
    parser.add_argument('new',type=Path)
    args = parser.parse_args()
    ref_name = '自然晚潮逐笔真实扩堆调用栈.json'
    reference = load(BEFORE/ref_name)
    inputs = [(args.old,BEFORE,ref_name,reference),
              (args.new,OUT,'修后自然晚潮逐笔真实扩堆调用栈.json',reference)]
    duration = min(compare(*v) for v in inputs)
    result = [compare(*v, common_duration=duration) for v in inputs]
    (OUT/'两场同一原生开牌及等长实测窗口.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    for r in result:
        print(r['run'],r['play']['delta_private_MiB'],[(l,c['tick'],c['within_same_length_window'],
              (c['centered_400ms']['requests']['heap_expand_game_stack_2']['count'],
               c['centered_400ms']['requests']['heap_expand_game_stack_2']['bytes']) if c['fully_in_trace'] else None)
              for l,c in r['menus'].items()])


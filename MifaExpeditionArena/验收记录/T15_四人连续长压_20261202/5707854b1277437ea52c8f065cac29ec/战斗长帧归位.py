"""Join C's four outside-menu/outside-heap-probe frames to raw game callbacks, ETW VM and the observer timeline."""
from bisect import bisect_left
from collections import defaultdict
import csv
import json
import mmap
from pathlib import Path
import re
import struct

HERE = Path(__file__).resolve().parent
PERF = HERE / 'performance'
KV = re.compile(rb'(\w+)=([^\s]+)')
ROW = struct.Struct('<dIIQQIHH')


def load(path):
    return json.loads(path.read_text('utf-8-sig'))


def selected(row, keys):
    return {k: row[k] for k in keys if k in row}


def overlap(a, b, left, right):
    return a < right and b > left


def game_log(seat, cases):
    rows, anchors, boundaries = [], [], []
    path = next(HERE.glob(f'lua_player0{seat}_*.log'))
    for line in path.open('rb'):
        if b'round=3 mode=manual' not in line and b'round=4 mode=manual' not in line:
            continue
        fields = {k.decode(): v.decode('utf8', 'replace') for k, v in KV.findall(line)}
        if 'event' not in fields:
            continue
        cycle, tick = int(fields['round']), int(fields['tick'])
        if 'counter_ns' in fields:
            q = int(fields['counter_ns']) / 1e9
            if any(c['cycle'] == cycle and c['start_qpc'] - 1 < q < c['end_qpc'] + 1 for c in cases):
                anchors.append((q, tick, fields))
        if fields['event'] == 'CHOICE_GAME_BOUNDARY':
            for chunk in fields['samples'].split(';'):
                seq, prev, entry, start, end, paused0, paused1 = map(int, chunk.split(','))
                for c in cases:
                    if c['cycle'] == cycle and not (paused0 or paused1) and overlap(start/1e9, end/1e9, c['start_qpc'], c['end_qpc']):
                        boundaries.append(dict(cycle=cycle, tick=tick, seq=seq, entry=entry/1e9,
                                               body_begin=start/1e9, body_end=end/1e9, body_ms=(end-start)/1e6))
        if any(c['tick_range'][0] <= tick <= c['tick_range'][1] and cycle == c['cycle'] for c in cases):
            rows.append((cycle, tick, fields))
    return rows, sorted(anchors, key=lambda x: x[0]), boundaries


def thread_rows(case, pid, presenter, clocks):
    matched = []
    with (PERF / 'choice-cpu/threads.bin').open('rb') as src, mmap.mmap(src.fileno(), 0, access=mmap.ACCESS_READ) as m:
        count = len(m) // ROW.size
        assert count * ROW.size == len(m)
        for clock in clocks:
            first = bisect_left(range(count), clock - .000001, key=lambda i: struct.unpack_from('<d', m, i * ROW.size)[0])
            for i in range(first, count):
                q, owner, tid, k, u, switches, state, wait = ROW.unpack_from(m, i * ROW.size)
                if q > clock + .000001:
                    break
                if owner == pid and tid == presenter:
                    matched.append(dict(q=q, cpu_100ns=k+u, switches=switches, state=state, wait=wait))
                    break
    case['presenter_tid'] = presenter
    case['presenter_nearby_snapshots'] = matched


def casting_controls(seat):
    field_ticks, menu_edge_ticks, flash_ticks, slow_bodies = set(), set(), set(), set()
    patterns = defaultdict(set)
    with next(HERE.glob(f'lua_player0{seat}_*.log')).open('rb') as src:
        for line in src:
            if b'round=3 mode=manual' not in line:
                continue
            if not any(mark in line for mark in (b'event=PERF_OBJECTS ', b'event=CHOICE_OPEN ', b'event=CHOICE_CLOSE ',
                       b'event=UNIT_ACTION ', b'event=AREA_CAST ', b'event=CARDINAL_VOLLEY ', b'event=CHOICE_GAME_BOUNDARY ')):
                continue
            data = {k.decode(): v.decode() for k, v in KV.findall(line)}
            tick, event = int(data['tick']), data['event']
            if event == 'PERF_OBJECTS' and data['phase'] == 'field':
                field_ticks.update(range(int(data['first_tick']), int(data['last_tick'])+1))
            elif event in ('CHOICE_OPEN', 'CHOICE_CLOSE'):
                menu_edge_ticks.add(tick)
            elif event == 'UNIT_ACTION' and data.get('fx') == '134267932' and data.get('action') in ('cast_moving','cast_still'):
                flash_ticks.add(tick)
            elif event == 'AREA_CAST' and data['spell'] == 'SP_007':
                patterns[data['source']+'/SP_007'].add(tick)
            elif event == 'CARDINAL_VOLLEY' and data['spell'] == 'SP_006':
                patterns[data['source']+'/SP_006'].add(tick)
            elif event == 'CHOICE_GAME_BOUNDARY':
                for chunk in data['samples'].split(';'):
                    _,_,_,before,after,pause0,pause1 = map(int, chunk.split(','))
                    if not (pause0 or pause1) and after-before>200000000:
                        slow_bodies.add(tick)
    valid = {t for t in field_ticks-menu_edge_ticks if 1<=t<9600}
    def stats(ticks):
        measured = ticks & valid
        slow = sorted(measured & slow_bodies)
        return dict(ticks=len(measured), above_200ms_ticks=slow, at_most_200ms=len(measured)-len(slow))
    return {'field_ticks_excluding_menu_edges':len(valid), 'field_over_200ms_callback_ticks':sorted(slow_bodies & valid),
            'flash_134267932':stats(flash_ticks),
            'one_or_more_SP_006':stats(set.union(*(v for k,v in patterns.items() if k.endswith('SP_006')))),
            'one_or_more_SP_007':stats(set.union(*(v for k,v in patterns.items() if k.endswith('SP_007')))),
            'P1_SP007_and_P2_SP006':stats(patterns['1/SP_007'] & patterns['2/SP_006']),
            'P4_SP006':stats(patterns['4/SP_006']),
            'P3_SP007_and_P4_SP007':stats(patterns['3/SP_007'] & patterns['4/SP_007'])}


def main():
    native = load(HERE / '逐局逐席原生帧时.json')
    seats = load(PERF / 'seat_processes.json')['seats']
    gates = [(x['source'], x['start'], x['end']) for x in native['excluded_probe_intervals']]
    for path in (PERF / 'party-soak-camp-regions').glob('P*_camp*.json'):
        item = load(path)
        gates.append((path.name, item['start_qpc_s'], item['finish_qpc_s']))
    captures = [json.loads(x) for x in (PERF / 'party-soak-stacks/captures.jsonl').read_text().splitlines()]
    for item in captures:
        s = item['sample']
        gates.append((f"P{item['seat']} {item['batch']} {item['trigger']}", s['before_qpc'], s['after_release_qpc']))
    case_list = []
    for cycle in native['cycles']:
        for seat, stats in cycle['round_seats'].items():
            for row in stats['battle_over_150']:
                c = dict(cycle=cycle['cycle'], seat=seat, **row)
                # Enclosing game-clock anchors, verified below. Only the first three have exact callback instrumentation.
                tick_windows = {428.0706: (2980,2990), 306.965: (3568,3580), 201.1258: (5880,5900), 156.1519: (9610,9616)}
                c['tick_range'] = tick_windows[c['ms']]
                case_list.append(c)
    assert len(case_list) == 4
    gameplay = {s: game_log(s, case_list) for s in seats}
    cpu = list(csv.DictReader((PERF / 'choice-cpu/cpu.csv').open()))
    vm = list(csv.DictReader((PERF / 'party-soak-vm/vm.csv').open()))
    hz = load(PERF / 'party-soak-vm/receipt.json')['frequency_hz']
    memory_polls = list(csv.DictReader((PERF / 'party-soak-stacks/menu-process.csv').open()))
    for c in case_list:
        a, b, seat = c['start_qpc'], c['end_qpc'], c['seat']
        own_rows, anchors, boundaries = gameplay[seat]
        own_anchors = [v for v in anchors if int(v[2]['round']) == c['cycle']]
        left = max((v for v in own_anchors if v[0] <= a), key=lambda v: v[0])
        right = min((v for v in own_anchors if v[0] >= b), key=lambda v: v[0])
        assert c['tick_range'] == (left[1], right[1])
        c['enclosing_anchors'] = [dict(q=q,tick=t,**selected(r, ('event','source_event','phase','enemies','projectiles','particles','areas')))
                                  for q,t,r in (left, right)]
        c['callback'] = [x for x in boundaries if overlap(x['body_begin'], x['body_end'], a,b)]
        target_ticks = [v['tick'] for v in c['callback']] or list(range(left[1]+1, right[1]+1))
        c['game_events'] = []
        event_keys = ('event','kind','source','actor','id','target','cast','spell','action','clip','fx','key','group','before','after')
        for r, tick, values in own_rows:
            if r == c['cycle'] and tick in target_ticks:
                c['game_events'].append(dict(tick=tick, **selected(values, event_keys)))
        focus = ('AREA_CAST','UNIT_ACTION','CARDINAL_VOLLEY','FEEDBACK_AUDIO','FRIENDLY_FIRE','BOSS_WARN')
        c['gameplay_controls'] = {}
        for peer,(rows,_,_) in gameplay.items():
            c['gameplay_controls'][peer] = [dict(tick=t,**selected(v,('event','source','actor','kind','spell','action','clip','key','id','group','fx')))
                                          for r,t,v in rows if r==c['cycle'] and t in target_ticks and v['event'] in focus]
        c['vm_inside'] = [dict(offset_ms=round((int(e['qpc_ticks'])/hz-a)*1000,3),**selected(e,('tid','op','size_B','flags')))
                          for e in vm if e['seat']==seat and a<=int(e['qpc_ticks'])/hz<=b]
        c['active_probe_intervals'] = [g for g in gates if overlap(a,b,g[1],g[2])]
        c['nearest_probe'] = min(gates,key=lambda g:min(abs(a-g[2]),abs(b-g[1])))
        near = [v for v in cpu if v['seat']==seat and a-.26 < float(v['qpc_s']) < b+.26]
        c['cpu_polls_ms_relative'] = [dict(start=round((float(v['qpc_s'])-a)*1000,3),elapsed_to_seat=float(v['sample_cost_ms']),
                                            hard_faults=int(v['hard_faults_cumulative']),threads=int(v['threads'])) for v in near]
        presenters = {item['presenter_tid'] for item in captures if item['seat']==seat}
        assert len(presenters)==1
        thread_rows(c, seats[seat]['pid'], presenters.pop(), [float(v['qpc_s']) for v in near])
        c['native_memory_poll_intervals_ms'] = [round((float(v['qpc_end'])-float(v['qpc_begin']))*1000,4)
             for v in memory_polls if v['seat']==seat and overlap(a,b,float(v['qpc_begin']),float(v['qpc_end']))]
        coarse = list(csv.DictReader((PERF / f'P{seat}/process.csv').open()))
        c['near_process'] = [v for v in coarse if a-1.2 < float(v['qpc_s']) < b+1.2]
    out = {'room': HERE.name, 'cases':case_list, 'widespread_menu_stack_sample_count':len(captures),
           'vm_trace':load(PERF/'party-soak-vm/receipt.json'),
           'round3_field_controls':{s:casting_controls(s) for s in ('3','4')},
           'bytes_2920448_allocations_roomwide':sum(v['op']=='98' and int(v['size_B'])==2852*1024 for v in vm)}
    (HERE/'四个正常战斗长帧归位.json').write_text(json.dumps(out, ensure_ascii=False, indent=2)+'\n','utf8')
    for c in case_list:
        print(c['cycle'], c['seat'], c['ms'], c['callback'], c['vm_inside'], c['active_probe_intervals'],
              c['native_memory_poll_intervals_ms'], c['presenter_nearby_snapshots'])


if __name__=='__main__':
    main()

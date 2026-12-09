"""Recompute four-seat card and late-wave frame intervals from archived native logs and ETW."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
original = runpy.run_path(str(BASE / '四人选卡' / '复算四席选卡.py'))
from natural_party_performance import verify_renderer_exits

SEATS = ('1', '2', '3', '4')


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def flags(path):
    result = {'pickup_births': 0, 'pickup_retirements': 0, 'display': [], 'input': [], 'end': None}
    for line in path.open(encoding='utf-8-sig'):
        if 'event=PICKUP_FX_BORN ' in line:
            result['pickup_births'] += 1
        elif 'event=PICKUP_FX_RETIRE ' in line:
            result['pickup_retirements'] += 1
        elif 'event=PERF_DISPLAY ' in line:
            result['display'].append(line.partition('event=PERF_DISPLAY ')[2].partition(' run=')[0].strip())
        elif 'event=NATURAL_INPUT ' in line:
            result['input'].append(line.partition('event=NATURAL_INPUT ')[2].partition(' run=')[0].split(' ', 1)[-1].strip())
        elif 'event=NATURAL_END ' in line:
            result['end'] = line.partition('event=NATURAL_END ')[2].partition(' run=')[0].strip()
    return result


def write_choice_peaks(result, path):
    fields = ['room', 'seat', 'level', 'batch', 'tick', 'window', 'qpc_start', 'qpc_end', 'ms',
              'previous_present_call_ms', 'outside_previous_present_ms', 'previous_thread', 'end_thread']
    for seat in SEATS:
        fields.extend([f'P{seat}_presents', f'P{seat}_max_overlap_ms'])
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for batch in result['batches']:
            label = batch['batch'].rsplit('.', 1)[-1]
            level = label.removeprefix('level') if label.startswith('level') else ''
            for seat, measures in batch['per_seat'].items():
                for group in ['over_50', 'edge_only_over_50']:
                    for frame in measures[group]:
                        row = {k:v for k,v in frame.items() if k != 'peers'}
                        row.update(room=result['room'], seat=seat, level=level, batch=batch['batch'],
                                   tick=batch['tick'], window='inside' if group == 'over_50' else 'edge')
                        for peer, observation in frame['peers'].items():
                            row[f'P{peer}_presents'] = observation['presents']
                            row[f'P{peer}_max_overlap_ms'] = observation['max_overlap_ms']
                        writer.writerow(row)


def main(room, expected_audit, out):
    source = room / 'performance'
    mapping = read(source / 'seat_processes.json')
    verify_renderer_exits(room, source, mapping)
    pids = {v['pid']: seat for seat, v in mapping['seats'].items()}
    logs = {seat: room / rec['log'] for seat, rec in mapping['seats'].items()}
    games = {seat: original['read_game'](log, room.name, seat) for seat, log in logs.items()}
    configuration = {seat: flags(log) for seat, log in logs.items()}
    for rec in configuration.values():
        assert (rec['pickup_births'] > 0) == expected_audit
        assert rec['pickup_births'] == rec['pickup_retirements']
        assert 'cases=7 failures=0 owners=4' == rec['end']
        assert any('movement=independent' in item for item in rec['input'])
        assert any('pool=expanded size=25' in item for item in rec['input'])
    hz = read(source / 'frame_capture.json')['clock_start']['frequency_hz']
    capture = read(source / 'seat-present.json')
    match = max(g['stages']['battle'] for g in games.values()), min(g['stages']['end'] for g in games.values())
    chains = defaultdict(lambda: defaultdict(list))
    with TemporaryDirectory() as temp:
        csv_path = original['dxgi_frames'](room, Path(temp), hz, pids)
        with csv_path.open(encoding='utf-8', newline='') as fh:
            for row in csv.DictReader(fh):
                pid = int(row['ProcessId'])
                chains[pids[pid]][row['SwapChainAddress']].append((
                    int(row['QpcTime']) / hz, float(row['MsBetweenPresents']),
                    float(row['PreviousPresentCallMs']), float(row['OutsidePreviousCallMs']),
                    int(row['PreviousThreadId']), int(row['ThreadId'])))
    streams, details, selected = {}, {}, {}
    for seat, seat_chains in chains.items():
        counts = {chain: sum(match[0] <= r[0] <= match[1] for r in rows) for chain, rows in seat_chains.items()}
        primary = max(counts, key=counts.get)
        rows = seat_chains[primary]
        selected[seat] = {'pid': mapping['seats'][seat]['pid'], 'primary_chain': primary, 'match_frame_counts': counts}
        streams[seat] = original['FrameStream']([(r[0], r[1]) for r in rows])
        details[seat] = {r[0]: r[2:] for r in rows}

    def long_frame(seat, end, duration):
        start = end - duration / 1000
        previous_ms, outside_ms, previous_thread, thread = details[seat][end]
        peers = {}
        for other in SEATS:
            if other == seat:
                continue
            overlapping = list(streams[other].window(start, end, True))
            peers[other] = {
                'presents': sum(start < qpc <= end for qpc, ms in overlapping),
                'max_overlap_ms': max((ms for qpc, ms in overlapping), default=None)}
        return {'qpc_start': start, 'qpc_end': end, 'ms': duration, 'previous_present_call_ms': previous_ms,
                'outside_previous_present_ms': outside_ms, 'previous_thread': previous_thread, 'end_thread': thread,
                'peers': peers}

    batches, excluded, visible_intervals = [], [], []
    for key in sorted(set.union(*(set(g['choices']) for g in games.values()))):
        data = {seat: g['choices'][key] for seat, g in games.items() if key in g['choices']}
        if len(data) < 4:
            excluded.append([*key, 'fewer_than_4_participants', sorted(data)])
            continue
        a = max(v['visible'] for v in data.values())
        b = min(v['touch'] for v in data.values())
        if a >= b:
            excluded.append([*key, 'no_common_visible_before_touch'])
            continue
        visible_intervals.append((a, b))
        stats = {}
        for seat in SEATS:
            complete = list(streams[seat].window(a, b))
            overlaps = list(streams[seat].window(a, b, True))
            full_ends = {t for t, ms in complete}
            stats[seat] = {'frames': len(complete), 'max_ms': max((ms for t, ms in complete), default=None),
                           'over_50': [long_frame(seat,t,ms) for t,ms in complete if ms > 50],
                           'edge_only_over_50': [long_frame(seat,t,ms) for t,ms in overlaps
                                                if ms > 50 and t not in full_ends]}
        batches.append({'tick': key[0], 'batch': key[1], 'visible_qpc': a, 'first_touch_qpc': b,
                        'window_ms': (b-a)*1000, 'per_seat': stats})
    if not batches:
        raise ValueError('No four-player interactive menus found')

    late, choice = {}, {}
    for seat, g in games.items():
        a, b = g['stages']['stage_4'], g['stages']['boss']
        windows = original['complement']([x[1:] for x in g['pauses']], a, b)
        late[seat] = original['population'](streams[seat], windows)
        late[seat]['long_frames'] = [long_frame(seat, t, ms) for x,y in windows
                                    for t,ms in streams[seat].window(x,y) if ms > 50]
        pops = [(t,pop) for t,pop in g['pops'] if 7200 <= pop['tick'] < 9600]
        assert [p['tick'] for t,p in pops] == list(range(7200, 9600, 20))
        late[seat]['living_histogram'] = dict(Counter(p['living'] for t,p in pops))
        late[seat]['peak_population_sample'] = max(p['mobs'] for t,p in pops)
        for peak in late[seat]['long_frames']:
            before = [(t,p) for t,p in pops if t <= peak['qpc_end']]
            peak['previous_population_sample'] = before[-1][1] if before else None
        choice[seat] = original['population'](streams[seat], visible_intervals)
    raw = sorted(logs.values()) + [source / name for name in (
        'seat_processes.json','seat_exits.json','frame_capture.json','seat-present.json','seat-present.etl')]
    fingerprints = {}
    for p in raw:
        with p.open('rb') as fh:
            fingerprints[p.relative_to(room).as_posix()] = hashlib.file_digest(fh,'sha256').hexdigest()
    result = dict(room=room.name, pickup_audit=expected_audit, qpc_hz=hz,
                  capture_loss=[capture['events_lost'],capture['log_buffers_lost']], configuration=configuration,
                  process_mapping=selected, raw_sha256=fingerprints,
                  excluded_choices=excluded, choice=choice, batches=batches, active_late=late,
                  settlement={s:g['outcome'] for s,g in games.items()})
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    write_choice_peaks(result, out.with_name('选卡长帧.csv'))
    print(room.name, len(batches), 'four-seat windows')
    for seat in SEATS:
        print(seat, choice[seat]['over']['50'], choice[seat]['max_ms'], late[seat]['over']['50'], late[seat]['max_ms'])


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('room', type=Path)
    cli.add_argument('audit', choices=('on','off'))
    cli.add_argument('output', type=Path)
    args = cli.parse_args()
    main(args.room, args.audit == 'on', args.output)


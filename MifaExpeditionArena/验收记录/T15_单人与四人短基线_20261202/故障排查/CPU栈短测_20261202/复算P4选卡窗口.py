"""Reconcile original four-seat card events and successful primary-chain DXGI Present entries."""
import argparse
from bisect import bisect_right
from collections import defaultdict
import csv
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
SHARED = runpy.run_path(str(HERE.parent / '四人关闭拾取审计对照' / '复算选卡和晚潮.py'))
BASE = SHARED['original']
SEATS = ('1', '2', '3', '4')


def collect_room(room):
    perf = room / 'performance'
    mapping = SHARED['read'](perf / 'seat_processes.json')
    SHARED['verify_renderer_exits'](room, perf, mapping)
    frequency = SHARED['read'](perf / 'frame_capture.json')['clock_start']['frequency_hz']
    trace = SHARED['read'](perf / 'seat-present.json')
    exits = SHARED['read'](perf / 'seat_exits.json')
    supervised = (room / 'playtest-supervisor.log').read_text(encoding='utf-8-sig')
    games, events, config = {}, {}, {}
    for seat in SEATS:
        log = room / mapping['seats'][seat]['log']
        games[seat] = BASE['read_game'](log, room.name, seat)
        _, events[seat], _ = BASE['load_seat'](log, room.name, seat)
        config[seat] = SHARED['flags'](log)

    battle = max(game['stages']['battle'] for game in games.values())
    end = min(game['stages']['end'] for game in games.values())
    seats_by_pid = {v['pid']: k for k, v in mapping['seats'].items()}
    chains = defaultdict(lambda: defaultdict(list))
    with TemporaryDirectory() as temp:
        dest = Path(temp)
        csv_path = BASE['dxgi_frames'](room, dest, frequency, seats_by_pid)
        quality = SHARED['read'](dest / 'dxgi_capture_quality.json')
        with csv_path.open(encoding='utf-8', newline='') as src:
            for row in csv.DictReader(src):
                seat = seats_by_pid[int(row['ProcessId'])]
                chains[seat][row['SwapChainAddress']].append((
                    int(row['QpcTime']), float(row['MsBetweenPresents']),
                    float(row['PreviousPresentCallMs']), float(row['OutsidePreviousCallMs']),
                    int(row['PreviousThreadId']), int(row['ThreadId'])))

    streams, clocks, primary = {}, {}, {}
    for seat in SEATS:
        counts = {c: sum(battle <= row[0]/frequency <= end for row in rows)
                  for c, rows in chains[seat].items()}
        chain = max(counts, key=counts.get)
        streams[seat] = sorted(chains[seat][chain])
        clocks[seat] = [row[0]/frequency for row in streams[seat]]
        primary[seat] = {'pid': mapping['seats'][seat]['pid'], 'chain': chain,
                         'battle_interval_counts': counts}

    def window(seat, left, right):
        rows = streams[seat]
        a, b = bisect_right(clocks[seat], left), bisect_right(clocks[seat], right)
        whole, edge = [], []
        # Each endpoint is an actual QPC from the current call. The prior entry is the
        # preceding interval endpoint except for the first row, far before the menus.
        for i in range(max(1, a), min(len(rows), b+1)):
            start, stop = rows[i-1][0]/frequency, rows[i][0]/frequency
            if start < right and stop > left:
                (whole if start >= left and stop <= right else edge).append(i)
        return whole, edge

    def peak(seat, indexes, tick):
        if not indexes:
            return None
        index = max(indexes, key=lambda i: streams[seat][i][1])
        row = streams[seat][index]
        start = streams[seat][index-1][0]/frequency
        stop = row[0]/frequency
        peers = {k: bisect_right(clocks[k], stop)-bisect_right(clocks[k], start)
                 for k in SEATS if k != seat}
        return dict(start_qpc=start, end_qpc=stop, ms=row[1], previous_call_ms=row[2],
                    outside_previous_call_ms=row[3], start_tid=row[4], end_tid=row[5],
                    peer_presents=peers, menu_pulses_inside={
                        k: sum(start < q <= stop and action == 'pulse'
                               for q, action, _ in events[k][tick]) for k in SEATS})

    def summary(seat, left, right, tick):
        whole, edge = window(seat, left, right)
        edges = []
        for index in edge:
            frame = peak(seat, [index], tick)
            frame['crosses_start'] = frame['start_qpc'] < left
            frame['crosses_end'] = frame['end_qpc'] > right
            edges.append(frame)
        return dict(complete_frames=len(whole), over_50=sum(streams[seat][i][1] > 50 for i in whole),
                    peak=peak(seat, whole, tick), edge_frames=edges)

    common, excluded = {}, []
    keys = set.union(*(set(game['choices']) for game in games.values()))
    for key in sorted(keys):
        tick, batch = key
        selected = {k: games[k]['choices'][key] for k in SEATS if key in games[k]['choices']}
        if len(selected) != 4:
            excluded.append(dict(tick=tick, batch=batch, seats=list(selected)))
            continue
        left = max(c['visible'] for c in selected.values())
        right = min(c['touch'] for c in selected.values())
        if not left < right:
            excluded.append(dict(tick=tick, batch=batch, reason='no positive common window'))
            continue
        menu = {}
        for seat, choice in selected.items():
            visible = choice['visible']
            marks = [f for q, action, f in events[seat][tick] if action == 'cards_visible' and q == visible]
            if len(marks) != 1:
                raise ValueError(f'ambiguous first offer at {seat} / {batch}')
            menu[seat] = dict(cards=marks[0]['options'].split(','), visible_qpc=visible,
                              touch_qpc=choice['touch'], sent_qpc=choice['sent'],
                              confirmed_option=choice['option'], common_frames=summary(seat, left, right, tick))
        p4_left = selected['4']['visible']
        common[batch] = dict(tick=tick, start_qpc=left, first_touch_qpc=right,
                             common_window_ms=(right-left)*1000, seats=menu,
                             p4_from_visible_to_first_touch=summary('4', p4_left, right, tick))
        if batch in ('r1.level9', 'r1.level16', 'r1.level17', 'r1.level18'):
            p4_touch = selected['4']['touch']
            whole, edge = window('4', p4_left, p4_touch)
            common[batch]['p4_visible_to_p4_touch_frames'] = [
                peak('4', [i], tick) for i in sorted(whole + edge)]
    return dict(room=room.name, method='Successful non-TEST DXGI primary-chain Present entry to entry. '
                'Windows from presented card payload to first native touch, all QPC in seconds. '
                'Peer counts use (start, end]. Edges reported separately.',
                four_seat_window_count=len(common), excluded=excluded, windows=common, primary=primary,
                qpc_frequency_hz=frequency, capture=trace, decode_quality=quality,
                configuration=config, exits=exits, supervisor_zero_residuals='0 processes in this run' in supervised,
                supervisor_passed='Supervised playtest passed.' in supervised,
                settlement={k: v['outcome'] for k, v in games.items()})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = collect_room(args.room)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    for level in (9, 16, 17, 18):
        row = result['windows'].get(f'r1.level{level}')
        if row:
            print(level, row['tick'], [(s, d['common_frames']['peak']['ms'] if d['common_frames']['peak'] else None)
                                      for s, d in row['seats'].items()])

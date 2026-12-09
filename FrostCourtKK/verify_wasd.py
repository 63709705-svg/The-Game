"""Verify four real clients exercising the WASD handler through locally injected key edges."""

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

sys.dont_write_bytecode = True
from verify_session import EvidenceError, Record, compare_streams, require

PLAYERS = {1, 2, 3, 4}
BITS = {'W': 1, 'A': 2, 'S': 4, 'D': 8}
SHARED = {
    'READY',
    'HERO',
    'PEER',
    'INPUT',
    'CAST',
    'HIT',
    'CANCEL',
    'TARGET',
    'DEATH',
    'WASD_BEGIN',
    'WASD_STAGE',
    'WASD_POS',
    'WASD_END',
}


def vector(mask):
    right = int(bool(mask & BITS['D'])) - int(bool(mask & BITS['A']))
    up = int(bool(mask & BITS['W'])) - int(bool(mask & BITS['S']))
    return right, up


def mask_for(chord):
    if chord == '-':
        return 0
    require(chord and set(chord) <= BITS.keys() and len(set(chord)) == len(chord), f'invalid chord {chord}')
    return sum(BITS[key] for key in chord)


def read_client_log(path, run, round_id):
    shared, edges, clients = [], [], set()
    with path.open('rb') as file:
        for line_number, line in enumerate(file, 1):
            _, found, payload = line.partition(b'[MIFA] ')
            if not found:
                continue
            data = dict(re.findall(r'(\w+)=([^\s]+)', payload.decode('ascii', errors='replace')))
            if data.get('run') != run or data.get('round') != str(round_id) or data.get('mode') != 'manual':
                continue
            record = Record(line_number, data)
            clients.add(record.integer('client'))
            if record.event == 'WASD_EDGE':
                edges.append(record)
            elif record.event in SHARED:
                shared.append(record)
                if record.event == 'WASD_END':
                    break
    require(len(clients) == 1 and clients <= PLAYERS, f'{path}: missing or mixed local client identity')
    require(shared and shared[-1].event == 'WASD_END', f'{path}: selected WASD run has not finished')
    return clients.pop(), shared, edges


def check_edges(player, stages, edges, inputs):
    previous = 0
    expected = []
    for stage in stages:
        mask = mask_for(stage.data[f'p{player}'])
        for down in (0, 1):
            for key, bit in BITS.items():
                if (previous ^ mask) & bit and int(bool(mask & bit)) == down:
                    expected.append((stage.integer('stage'), player, key, down, stage.tick, 'injected'))
        previous = mask
    actual = [
        (
            edge.integer('stage'),
            edge.integer('player'),
            edge.data['key'],
            edge.integer('down'),
            edge.tick,
            edge.data.get('source'),
        )
        for edge in edges
    ]
    require(
        actual == expected and previous == 0,
        f'client {player}: missing, foreign or unreleased local key edges',
    )
    require(
        len(edges) == len(inputs),
        f'player {player}: local key edges and accepted network inputs differ in count',
    )
    mask = 0
    for seq, (edge, received) in enumerate(zip(edges, inputs), 1):
        bit = BITS[edge.data['key']]
        mask = (mask | bit) if edge.integer('down') else (mask & ~bit)
        require(
            received.integer('seq') == seq
            and received.integer('mask') == mask
            and received.tick >= edge.tick,
            f'player {player}: accepted network input {seq} differs from its originating local edge',
        )


def position(record):
    return record.number('x'), record.number('y')


def check_directions(player, stages, positions_by_stage, inputs):
    directions, opposites = set(), set()
    speeds, stops = defaultdict(list), []
    previous_seq = 0
    for intent in inputs:
        seq, mask = intent.integer('seq'), intent.integer('mask')
        require(seq > previous_seq and mask in range(16), f'player {player}: invalid input sequence or mask')
        require(
            intent.data.get('source') == 'injected'
            and (intent.integer('dx'), intent.integer('dy')) == vector(mask),
            f'player {player}: wrong source or vector for accepted input mask {mask}',
        )
        previous_seq = seq
    for stage in stages:
        stage_id, span, kind = stage.integer('stage'), stage.integer('span'), stage.data['kind']
        mask = mask_for(stage.data[f'p{player}'])
        dx, dy = vector(mask)
        samples = positions_by_stage[stage_id]
        require(
            [sample.tick for sample in samples] == list(range(stage.tick, stage.tick + span, 2)),
            f'player {player}, stage {stage_id}: missing or duplicate actor snapshots',
        )
        # Let key transitions reach the client before measuring the settled intent.
        settled = [sample for sample in samples if sample.tick >= stage.tick + 6]
        require(len(settled) >= 3, f'stage {stage_id}: insufficient settled samples')
        first, last = settled[0], settled[-1]
        current = next((e for e in reversed(inputs) if e.tick <= first.tick), None)
        require(
            current and current.integer('mask') == mask,
            f'player {player}, stage {stage_id}: network input did not settle to {mask}',
        )
        require(
            all(e.integer('mask') == mask for e in inputs if first.tick < e.tick <= last.tick),
            f'player {player}, stage {stage_id}: input changed during the measured interval',
        )
        start_x, start_y = position(first)
        end_x, end_y = position(last)
        world_x, world_y = end_x - start_x, end_y - start_y
        # The fixed arena camera projects world +X up the screen and world +Y right.
        # Compare measured Y3 coordinates against the intended screen direction independently of the drive code.
        screen_right, screen_up = world_y, world_x
        if kind in ('released', 'opposite'):
            require((dx, dy) == (0, 0), 'invalid stop test schedule')
            drift = max(math.dist(position(first), position(sample)) for sample in settled)
            require(drift <= 1.0, f'player {player}, stage {stage_id}: drifted {drift:.2f} after stop')
            stops.append(drift)
            if kind == 'opposite':
                opposites.add(mask)
        elif kind == 'direction':
            displacement = math.hypot(screen_right, screen_up)
            direction_length = math.hypot(dx, dy)
            require(
                direction_length > 0
                and displacement > 8
                and (screen_right * dx + screen_up * dy) / (displacement * direction_length) >= 0.86,
                f'player {player}, stage {stage_id}: intended screen {(dx, dy)}, observed ({screen_right:.1f},{screen_up:.1f})',
            )
            directions.add((dx, dy))
            speeds[bool(dx and dy)].append(displacement * 20 / (last.tick - first.tick))
    require(
        len(directions) == 8
        and opposites == {5, 10}
        and any(stage.data['kind'] == 'released' for stage in stages),
        f'player {player}: missing a direction, opposite-key axis or release',
    )
    axial, diagonal = median(speeds[False]), median(speeds[True])
    require(
        0.80 <= diagonal / axial <= 1.20,
        f'player {player}: diagonal/axial speed ratio {diagonal / axial:.2f}',
    )
    return {
        'directions': len(directions),
        'both_opposite_axes_stopped': True,
        'max_stop_drift': round(max(stops), 2),
        'median_axis_speed': round(axial, 2),
        'median_diagonal_speed': round(diagonal, 2),
    }


def moving_hits(shared, snapshots):
    casts, hits, cancelled = {}, set(), set()
    current_target, hp = None, None
    by_player = defaultdict(list)
    for event in shared:
        if event.event == 'TARGET':
            current_target, hp = event.integer('target'), event.number('hp')
        elif event.event == 'CAST':
            cast_id = event.integer('cast')
            require(
                cast_id not in casts and event.integer('target') == current_target,
                f'cast {cast_id}: duplicate cast or stale target',
            )
            casts[cast_id] = event
        elif event.event == 'CANCEL':
            cast_id = event.integer('cast')
            require(
                cast_id in casts and cast_id not in hits and cast_id not in cancelled,
                f'cast {cast_id}: duplicate outcome',
            )
            cancelled.add(cast_id)
        elif event.event == 'HIT':
            cast_id = event.integer('cast')
            player = event.integer('player')
            cast = casts.get(cast_id)
            require(
                cast
                and cast_id not in hits
                and cast_id not in cancelled
                and cast.integer('player') == player
                and player in PLAYERS
                and cast.integer('arrival') == event.tick
                and cast.tick < event.tick
                and event.integer('target') == cast.integer('target') == current_target,
                f'cast {cast_id}: missing or mismatched hit',
            )
            require(
                hp == event.number('before')
                and hp > 0
                and event.number('actual') == event.number('after') == max(0, hp - 10),
                f'cast {cast_id}: engine HP does not confirm hit',
            )
            hp = event.number('actual')
            hits.add(cast_id)
            if cast.integer('moving') != 1 or event.integer('moving') != 1:
                continue
            earlier = next((row for row in reversed(snapshots[player]) if row.tick < cast.tick), None)
            later = next((row for row in snapshots[player] if row.tick > cast.tick), None)
            if (
                earlier
                and later
                and math.dist(position(earlier), position(cast)) > 0.1
                and math.dist(position(cast), position(later)) > 0.1
            ):
                by_player[player].append(cast_id)
    for player in sorted(PLAYERS):
        require(
            by_player[player], f'player {player}: no actual moving CAST-to-HIT with position and HP evidence'
        )
    return dict(by_player), len(cancelled)


def verify(paths, run, round_id):
    require(len(paths) == 4, 'four client logs are required')
    clients, edges_by_client = {}, {}
    for index, path in enumerate(paths):
        require(not any(path.samefile(other) for other in paths[:index]), 'four separate files are required')
        client, shared, edges = read_client_log(path, run, round_id)
        require(client not in clients, f'duplicate local client {client}')
        clients[client], edges_by_client[client] = shared, edges
    require(set(clients) == PLAYERS, 'missing a physical client log')
    for role in (2, 3, 4):
        compare_streams(clients[1], clients[role], role)
    shared = clients[1]
    events = defaultdict(list)
    for record in shared:
        events[record.event].append(record)
    require(
        len(events['READY']) == len(events['WASD_BEGIN']) == len(events['WASD_END']) == 1,
        'missing or repeated session boundary',
    )
    ready, begin, end = events['READY'][0], events['WASD_BEGIN'][0], events['WASD_END'][0]
    require(
        ready.integer('players') == 4
        and {hero.integer('player') for hero in events['HERO']} == PLAYERS
        and begin.data.get('driver') == end.data.get('driver') == 'local_handler_injection'
        and begin.data.get('roster') == '1,2,3,4'
        and ready.integer('session') == begin.integer('session') > 0,
        'wrong roster, session or input driver',
    )
    require(
        len(events['PEER']) == 4 and {peer.integer('source') for peer in events['PEER']} == PLAYERS,
        'missing shared network handshakes',
    )
    for peer in events['PEER']:
        require(
            re.fullmatch(
                rf"{begin.integer('session')}-{round_id}-{peer.integer('source')}-\d+",
                peer.data.get('token', ''),
            ),
            'invalid peer handshake',
        )
    stages = events['WASD_STAGE']
    stage_count = begin.integer('stages')
    require(
        stage_count == end.integer('stages')
        and [stage.integer('stage') for stage in stages] == list(range(1, stage_count + 1)),
        'incomplete WASD schedule',
    )
    for stage, next_stage in zip(stages, stages[1:] + [end]):
        require(stage.tick + stage.integer('span') == next_stage.tick, 'gaps in WASD test timeline')
    require(
        any(len({mask_for(stage.data[f'p{player}']) for player in PLAYERS}) == 4 for stage in stages),
        'no four independent simultaneous directions',
    )
    results, positions_by_player = {}, defaultdict(list)
    for player in sorted(PLAYERS):
        inputs = [record for record in events['INPUT'] if record.integer('player') == player]
        check_edges(player, stages, edges_by_client[player], inputs)
        positions_by_stage = defaultdict(list)
        for sample in events['WASD_POS']:
            if sample.integer('player') == player:
                positions_by_stage[sample.integer('stage')].append(sample)
                positions_by_player[player].append(sample)
        results[player] = check_directions(player, stages, positions_by_stage, inputs)
    hits, cancels = moving_hits(shared, positions_by_player)
    return {
        'status': 'PASS',
        'run_id': run,
        'round': round_id,
        'session': begin.integer('session'),
        'clients': [1, 2, 3, 4],
        'input_source': 'per-client local key-handler injection',
        'hardware_events_verified': False,
        'screen_projection': {'right': '+worldY', 'up': '+worldX'},
        'compared_shared_events': len(shared),
        'accepted_input_events': len(events['INPUT']),
        'directions_by_player': results,
        'moving_hit_cast_ids': hits,
        'cancelled_projectiles': cancels,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', type=Path, nargs=4)
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--round', type=int, default=1)
    args = parser.parse_args()
    try:
        report = verify(args.logs, args.run_id, args.round)
    except (OSError, KeyError, EvidenceError) as exc:
        print(json.dumps({'status': 'NOT_VERIFIED', 'reason': str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())

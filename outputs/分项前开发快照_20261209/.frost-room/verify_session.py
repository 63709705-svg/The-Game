"""Verify a scripted Y3 arena round from one independent log per participating client."""

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


class EvidenceError(ValueError):
    """An evidence requirement failed. Never promote a partial run to a pass."""


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


@dataclass
class Record:
    line: int
    data: dict

    def number(self, key):
        try:
            value = float(self.data[key])
            if math.isfinite(value):
                return value
        except (KeyError, ValueError):
            pass
        raise EvidenceError(f'line {self.line}: invalid or missing {key}')

    def integer(self, key):
        try:
            return int(self.data[key])
        except (KeyError, ValueError) as exc:
            raise EvidenceError(f'line {self.line}: invalid or missing integer {key}') from exc

    @property
    def tick(self):
        return self.integer('tick')

    @property
    def event(self):
        return self.data['event']


def read_round(path, run_id, round_id):
    records = []
    roles = set()
    with path.open('rb') as source:
        for line_no, line in enumerate(source, 1):
            _, flag, payload = line.partition(b'[MIFA] ')
            if not flag:
                continue
            fields = re.findall(rb'(\w+)=([^\s]+)', payload)
            data = {k.decode('ascii'): v.decode('ascii', errors='replace') for k, v in fields}
            if data.get('run', data.get('run_id')) != run_id or data.get('mode') != 'scripted':
                continue
            if data.get('round') != str(round_id):
                continue
            require(len(fields) == len(data), f'{path} line {line_no}: repeated field')
            require('event' in data, f'{path} line {line_no}: missing event')
            rec = Record(line_no, data)
            roles.add(rec.integer('client'))
            records.append(rec)
    require(records, f'{path}: no scripted log lines for run={run_id} round={round_id}')
    require(len(roles) == 1 and roles <= {1, 2, 3, 4}, f'{path}: expected one local client, found {roles}')
    results = [i for i, r in enumerate(records) if r.event == 'RESULT']
    require(len(results) == 1 and sum(r.event == 'READY' for r in records) == 1,
            f'{path}: incomplete or reused session/round, expected one READY and one RESULT')
    # The scripted scene can keep running for a second before switching to manual control.
    return roles.pop(), records[:results[0] + 1]


def compare_streams(left, right, other_client):
    require(len(left) == len(right), f'client 1 / {other_client}: event counts differ: {len(left)} / {len(right)}')
    for a, b in zip(left, right):
        keys = (a.data.keys() | b.data.keys()) - {'client'}
        diff = {k: (a.data.get(k), b.data.get(k)) for k in sorted(keys) if a.data.get(k) != b.data.get(k)}
        require(not diff, f'client 1 line {a.line}, client {other_client} line {b.line}: {diff}')


def measure_movement(player, states, casts, landed, cancelled, require_hit):
    def distance(a, b):
        return math.hypot(a.number('x') - b.number('x'), a.number('y') - b.number('y'))

    path_length = sum(distance(a, b) for a, b in zip(states, states[1:]))
    moving_casts = []
    for cast in casts:
        if cast.integer('player') != player or cast.integer('moving') != 1:
            continue
        before = next((s for s in reversed(states) if s.tick < cast.tick), None)
        during = next((s for s in states if s.tick == cast.tick), None)
        after = next((s for s in states if s.tick > cast.tick), None)
        if (before and during and after and during.integer('moving') == 1 and distance(during, cast) <= 0.02
                and distance(before, cast) > 0.1 and distance(cast, after) > 0.1):
            moving_casts.append(cast.integer('cast'))
    require(moving_casts, f'player {player}: no cast bracketed by measured position changes')
    moving_hits = sorted(set(moving_casts) & landed)
    moving_cancels = sorted(set(moving_casts) & cancelled)
    require(moving_hits or (not require_hit and moving_cancels),
            f'player {player}: no moving cast with the required hit or confirmed target-death cancellation')
    return {'distance_sampled': round(path_length, 2), 'moving_casts': moving_casts,
            'moving_casts_landed': moving_hits, 'moving_casts_cancelled_by_death': moving_cancels}


def check_snapshots(records):
    target = None
    hp = hits = deaths = None
    for record in records:
        if record.event == 'TARGET':
            target = record.integer('target')
            hp, hits, deaths = record.number('hp'), 0, 0
        elif record.event in ('HIT', 'DEATH', 'STATE'):
            require(record.integer('target') == target, f'line {record.line}: event refers to an inactive target')
            if record.event == 'HIT':
                hp, hits = record.number('actual'), record.integer('hits')
            elif record.event == 'DEATH':
                deaths = record.integer('deaths')
            else:
                require((record.number('hp'), record.integer('hits'), record.integer('deaths')) == (hp, hits, deaths),
                        f'tick {record.tick}: target snapshot contradicts its logged hits, death or respawn')


def verify(paths, run_id, round_id, player_count):
    require(1 <= player_count <= 4, 'the supported player count is 1 to 4')
    require(len(paths) == player_count, f'expected exactly {player_count} client logs, got {len(paths)}')
    roles = set(range(1, player_count + 1))
    for i, path in enumerate(paths):
        require(not any(path.samefile(other) for other in paths[:i]), 'client log paths must identify distinct files')
    clients = dict(read_round(path, run_id, round_id) for path in paths)
    require(set(clients) == roles, f'expected separate local client IDs {sorted(roles)}, got {sorted(clients)}')
    for role in sorted(roles - {1}):
        compare_streams(clients[1], clients[role], role)
    records = clients[1]
    by_event = defaultdict(list)
    for rec in records:
        by_event[rec.event].append(rec)
    require(all(a.tick <= b.tick for a, b in zip(records, records[1:])), 'simulation ticks went backwards')
    require(len(by_event['READY']) == len(by_event['RESULT']) == 1, 'need exactly one READY and one RESULT')
    ready, result = by_event['READY'][0], by_event['RESULT'][0]
    require(ready.tick == 0 and ready.integer('players') == player_count, f'expected {player_count} players at tick 0')
    if 'roster' in ready.data:
        require(ready.data['roster'] == ','.join(map(str, sorted(roles))), 'READY roster disagrees with independent clients')
    require(result is records[-1] and result.tick == 160 and result.integer('players') == player_count
            and result.integer('pass') == 1, f'missing successful {player_count}-player RESULT at tick 160')
    if 'moving_casters' in result.data:
        require(result.integer('moving_casters') == player_count, 'RESULT did not report a moving cast from every player')
    session = ready.integer('session')
    require(session > 0, 'missing shared positive engine session timestamp')
    peers = by_event['PEER']
    if player_count > 1 or peers:
        require(len(peers) == player_count and {r.integer('source') for r in peers} == roles,
                'every client must receive one network handshake from each participating player')
        tokens = {r.data.get('token') for r in peers}
        require(None not in tokens and '' not in tokens and len(tokens) == player_count,
                'network handshakes did not carry a distinct token for each participating player')
    for peer in peers:
        source = peer.integer('source')
        require(re.fullmatch(rf'{session}-{round_id}-{source}-\d+', peer.data['token']),
                f'network token does not belong to this session, round and sender {source}')
    heroes = by_event['HERO']
    require(len(heroes) == player_count and {r.integer('player') for r in heroes} == roles
            and len({r.integer('unit') for r in heroes}) == player_count, 'missing or duplicate player heroes')

    expected_ticks = list(range(10, result.tick + 1, 10))
    require(expected_ticks, 'no scheduled snapshots in the selected round')
    states = defaultdict(list)
    for rec in by_event['STATE']:
        states[rec.integer('player')].append(rec)
    require(set(states) == roles, 'STATE participants disagree with the client roster')
    for player in sorted(roles):
        require([r.tick for r in states[player]] == expected_ticks, f'player {player}: missing/duplicate state frame')

    targets = by_event['TARGET']
    require(len(targets) >= 2, 'no observed replacement target after the first kill')
    require([r.integer('target') for r in targets] == list(range(1, len(targets) + 1)), 'target generations out of order')
    require(all(r.number('hp') == 30 for r in targets), 'spawned target did not have 30 HP')
    casts = {r.integer('cast'): r for r in by_event['CAST']}
    require(len(casts) == len(by_event['CAST']), 'duplicate cast ID')
    require({r.integer('player') for r in casts.values()} == roles, 'CAST participants disagree with the client roster')
    landed = set()
    hits = defaultdict(list)
    for hit in by_event['HIT']:
        cast_id = hit.integer('cast')
        cast = casts.get(cast_id)
        require(cast is not None and cast_id not in landed, f'hit without a unique cast: {cast_id}')
        require(hit.integer('player') == cast.integer('player') and hit.integer('target') == cast.integer('target')
                and hit.tick == cast.integer('arrival') and cast.tick < hit.tick, f'cast {cast_id}: inconsistent hit')
        generation = hit.integer('target')
        require(1 <= generation <= len(targets) and targets[generation - 1].tick <= cast.tick,
                f'cast {cast_id}: unknown or unspawned target')
        hits[generation].append(hit)
        landed.add(cast_id)
        index = len(hits[generation])
        require(index <= 3 and hit.integer('hits') == index and hit.number('before') == 40 - 10 * index
                and hit.number('after') == hit.number('actual') == 30 - 10 * index,
                f'target {generation}: hit {index} does not match actual 30/20/10/0 HP chain')
    deaths = defaultdict(list)
    for death in by_event['DEATH']:
        generation = death.integer('target')
        require(1 <= generation <= len(targets), 'death refers to an unknown target')
        deaths[generation].append(death)
    for i, spawn in enumerate(targets, 1):
        was_replaced = i < len(targets)
        killed = len(hits[i]) == 3
        require(len(deaths[i]) == int(killed), f'target {i}: death count does not match lethal hits')
        if killed:
            death = deaths[i][0]
            require(death.integer('unit') == spawn.integer('unit') and death.integer('deaths') == 1
                    and death.integer('hits') == 3 and death.tick == hits[i][-1].tick,
                    f'target {i}: death disagrees with the lethal hit or the spawned unit')
        if was_replaced:
            require(killed and targets[i].tick == hits[i][-1].tick + 60, f'target {i}: incorrect 3-second respawn')

    first_hits = hits[1]
    require(sum(r.integer('moving') == 1 for r in first_hits) == 3, 'first target: three moving hits required')
    require(result.integer('target') == 1 and result.integer('hits') == len(first_hits)
            and result.integer('moving_hits') == 3 and result.integer('deaths') == len(deaths[1])
            and result.integer('current_target') == len(targets) and result.integer('respawns') == len(targets) - 1,
            'RESULT counters disagree with the observed first target or respawns')

    cancelled = set()
    for cancel in by_event['CANCEL']:
        cast_id = cancel.integer('cast')
        cast = casts.get(cast_id)
        generation = cancel.integer('target')
        require(cast is not None and cast_id not in landed and cast_id not in cancelled,
                f'cast {cast_id}: duplicate or unissued cancellation')
        require(cancel.data.get('reason') == 'target_dead' and cast.integer('target') == generation
                and cast.integer('player') == cancel.integer('player') and len(deaths[generation]) == 1,
                f'cast {cast_id}: cancellation lacks a matching killed target and caster')
        killed_at = deaths[generation][0].tick
        require(cast.tick <= killed_at <= cast.integer('arrival') and killed_at <= cancel.tick <= killed_at + 1,
                f'cast {cast_id}: cancellation does not coincide with the target dying in flight')
        cancelled.add(cast_id)
    if 'roster' in ready.data or len(roles) > 2:
        for cast_id, cast in casts.items():
            if cast.integer('arrival') <= result.tick:
                require(cast_id in landed or cast_id in cancelled, f'cast {cast_id}: no recorded hit or cancellation by arrival')

    check_snapshots(records)
    movement = {p: measure_movement(p, states[p], by_event['CAST'], landed, cancelled, player_count <= 2)
                for p in sorted(roles)}
    hit_players = {casts[c].integer('player') for c in landed}
    return {'status': 'PASS', 'run_id': run_id, 'round': round_id, 'session': session,
            'verified_network_peers': sorted(roles) if player_count > 1 else [],
            'clients': sorted(roles), 'events_per_client': len(records), 'final_tick': result.tick,
            'paired_state_frames': len(expected_ticks), 'casts': len(casts), 'confirmed_hits': len(landed),
            'confirmed_cancellations': len(cancelled), 'players_with_hits': sorted(hit_players),
            'all_players_landed_hits': hit_players == roles,
            'kills': len(by_event['DEATH']), 'respawns': len(targets) - 1, 'movement': movement}


def verify_walls(path, run_id, round_id):
    events = defaultdict(list)
    with path.open('rb') as source:
        for line_no, line in enumerate(source, 1):
            _, flag, payload = line.partition(b'[MIFA] ')
            if not flag:
                continue
            data = dict(re.findall(r'(\w+)=([^\s]+)', payload.decode('ascii', errors='replace')))
            if (data.get('run'), data.get('round'), data.get('mode'), data.get('client')) != (
                    run_id, str(round_id), 'manual', '1'):
                continue
            rec = Record(line_no, data)
            events[rec.event].append(rec)
            if rec.event == 'WALL_TEST_END':
                break
    require(len(events['WALL_TEST_START']) == len(events['WALL_TEST_END']) == 1, 'incomplete single-player wall check')
    require(len(events['READY']) == 1 and events['READY'][0].data.get('roster') == '1', 'unexpected participant')
    require(len(events['SCREEN_AXES']) == 1, 'missing screen projection for the play camera')
    axes = events['SCREEN_AXES'][0]
    def screen_delta(key):
        return [round(axes.number(f'{key}_{axis}') - axes.number(f'center_{axis}'), 4) for axis in ('x', 'y')]
    w, d = screen_delta('w'), screen_delta('d')
    # The Y3 camera projection uses an upward-positive Y axis.
    require(w[1] > 0 and abs(w[0]) <= 0.05 * w[1], 'W did not project upward')
    require(d[0] > 0 and abs(d[1]) <= 0.05 * d[0], 'D did not project rightward')
    expected_keys = {'north': ('W', 1), 'south': ('S', 4), 'east': ('D', 8), 'west': ('A', 2)}
    rows = events['WALL_CHECK']
    require(len(rows) == 4 and {r.data.get('side') for r in rows} == expected_keys.keys(), 'missing or repeated wall')
    checks = {}
    for row in rows:
        side = row.data['side']
        key, mask = expected_keys[side]
        require(row.data.get('key') == key and row.integer('pass') == 1 and row.number('travel') >= 100
                and row.number('min_gap') >= -20 and row.number('stop_gap') <= 160
                and row.number('drift') <= 5 and row.number('native_gap') >= -20, f'{side}: wall did not stop the hero')
        require(any(i.integer('mask') == mask and i.data.get('source') == 'injected'
                    and row.tick - 120 <= i.tick < row.tick for i in events['INPUT']), f'{side}: missing directional key input')
        checks[side] = {k: row.number(k) for k in ('travel', 'stop_gap', 'min_gap', 'drift', 'native_gap')}
    start_tick = events['WALL_TEST_START'][0].tick
    release = next((i for i in events['INPUT'] if i.tick > start_tick and i.integer('mask') == 0), None)
    require(release is not None, 'missing release after open-floor movement')
    open_casts = {c.integer('cast') for c in events['CAST'] if start_tick < c.tick < release.tick and c.integer('moving') == 1}
    landed = [h.integer('cast') for h in events['HIT'] if h.integer('cast') in open_casts and h.integer('moving') == 1
              and h.number('before') > h.number('actual') == h.number('after')]
    require(landed, 'no moving WASD cast produced damage in the open arena')
    end = events['WALL_TEST_END'][0]
    require(end.integer('passed') == end.integer('sides') == 4, 'four sides must pass')
    return {'input': 'single-client local WASD handler', 'screen_displacement': {'W': w, 'D': d},
            'moving_wasd_hits': landed, 'walls': checks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', type=Path, nargs='+', help='One Y3 log per client, in any order')
    parser.add_argument('--players', type=int, choices=range(1, 5), help='Expected players (default: number of logs)')
    parser.add_argument('--run-id', required=True, help='Unique ID assigned for this launch')
    parser.add_argument('--round', type=int, default=1, help='Scripted round logged by the arena (default 1)')
    parser.add_argument('--walls', action='store_true', help='Also verify the following single-player wall-check round')
    args = parser.parse_args()
    try:
        report = verify(args.logs, args.run_id, args.round, args.players or len(args.logs))
        if args.walls:
            require(len(args.logs) == 1, 'the wall check is a single-player test')
            report['arena_check'] = verify_walls(args.logs[0], args.run_id, args.round + 1)
    except (OSError, EvidenceError) as exc:
        print(json.dumps({'status': 'NOT_VERIFIED', 'reason': str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())

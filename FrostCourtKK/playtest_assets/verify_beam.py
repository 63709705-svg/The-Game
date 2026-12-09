"""Check binding, pulses, native health, geometry and movement from both original Y3 event streams."""
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts, gained_rate
from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL = "SP_001"


def inspect(path, run):
    rows = read_native_rows(path, run)

    def select(event, **fields):
        return [row for row in rows if row['event'] == event and all(row.get(k) == str(v) for k, v in fields.items())]

    finish = select('BEAMCHECK_END', owners=2, failures=0)
    require(len(finish) == 1 and not select('BEAMCHECK_ERROR'), 'Incomplete native short room')
    seat = int(finish[0]['client'])
    ready = select('READY', players=2, roster='1,2')
    require(ready and len({r['session'] for r in ready}) == 1, 'Missing native session')
    success = select('BEAMCHECK_CASE', **{'pass': 1})
    cases = {r['name']: r for r in success}
    require(len(cases) == len(success) == int(finish[0]['cases']), 'Duplicate or incomplete cases')
    required = {'prepare','start','hud_1','hud_2','geometry_first_lock','geometry_second_lock','geometry_runner_lock',
                'kept_original_target','death_releases','removed_releases','outside_no_damage','return_keeps_new_lock',
                'fresh_lock_after_return','finished'} | {f'expansion_level_{level}' for level in range(2,16)}
    require(set(cases) == required, 'Missing planned check')
    expected_rate=1.9*(1+gained_rate(rows,SPELL))
    intervals=(9,10) if gained_rate(rows,SPELL) else (10,11)
    for owner in [1, 2]:
        picks = select('CHOICE_APPLIED', player=owner)
        require(len(picks) == 14 and all(r['origin'] == 'ui' for r in picks), 'Missing regular rewards')
        require([r['option'] for r in picks][-2:] == ([SPELL,SPELL] if owner == 1 else ['SP_013','SP_003']), 'Wrong level 14/15 selections')
    native = select('CHOICE_NATIVE_PROBE', source=seat)
    require(len(native) == 14 and all(r['button'] == r['resolved'] and r['touch'] == '0' for r in native),
            'Native owner card input missing')
    binds = select('BEAM_LOCK', spell=SPELL)
    ends = select('BEAM_END', spell=SPELL)
    pulses = select('BEAM_PULSE', spell=SPELL)
    hits = select('DAMAGE_APPLIED', spell=SPELL)
    require(len(binds) == len(ends) == 5 and len({r['id'] for r in binds}) == 5, 'Unexpected extra beam')
    require(all(r['source'] == '1' for r in binds + pulses + hits), 'Unexpected emitter')
    require(len(hits) == len(pulses) and len({r['key'] for r in hits}) == len(hits), 'Missing or duplicated damage')
    for pulse, hit in zip(pulses, hits):
        require(abs(float(pulse['frequency'])-expected_rate)<.0001 and pulse['tick'] == hit['tick'] and pulse['target'] == hit['target'] and float(hit['actual']) < float(hit['before']),
                'Pulse and actual HP receipts do not agree')
        require(abs(float(hit['amount']) - min(float(hit['before']),float(pulse['damage']))) < .03,
                'Damage differs from the current spell')
    for lock in binds + pulses + [cases['geometry_'+name] for name in ('first_lock','second_lock','runner_lock')]:
        dx = float(lock['tx']) - float(lock['x'])
        dy = float(lock['ty']) - float(lock['y'])
        angle = math.degrees(math.atan2(dy, dx))
        require(abs((float(lock['angle']) - angle + 180) % 360 - 180) < .05 and abs(math.hypot(dx, dy) - float(lock['length'])) < .06,
                'Beam endpoints, angle or length disagree')
    first, neighbor, runner_lock, alternate, reentry = binds
    first_hits = [r for r in hits if r['target'] == first['target']]
    require(len(first_hits) == 3 and float(first_hits[-1]['actual']) == 0, 'Target kept taking damage after dying')
    require(ends[0]['reason'] == 'target_dead' and ends[0]['tick'] == first_hits[-1]['tick'], 'Target death did not release immediately')
    require(neighbor['target'] == cases['kept_original_target']['nearer'] and
            float(cases['kept_original_target']['nearer_distance']) < float(cases['kept_original_target']['target_distance']),
            'Original beam jumped to a nearer enemy')
    ticks = [int(r['tick']) for r in first_hits]
    require(all(b-a in intervals for a,b in zip(ticks,ticks[1:])), 'First lock did not deal damage on the normal interval')
    # Manual start of an independent fixture phase is allowed, but within each bound beam the usual cadence must hold.
    for bind in binds:
        times = [int(r['tick']) for r in pulses if r['id'] == bind['id']]
        require(times and all(b-a in intervals for a,b in zip(times,times[1:])), 'Over-fast or late repeated beam damage')
    tracked = runner_lock['target']
    require(reentry['target'] == tracked and alternate['target'] != tracked and
            all(end['id'] == start['id'] for end,start in zip(ends,binds)), 'Reentry did not create the right fresh lock')
    walk = select('BEAMCHECK_WALK', target=tracked)
    walk_ticks = [int(r['tick']) for r in walk]
    require(walk_ticks == list(range(walk_ticks[0],walk_ticks[-1]+1)), 'Missing movement sample')
    for r in walk:
        measured = math.hypot(float(r['tx'])-float(r['x']), float(r['ty'])-float(r['y']))
        require(abs(measured-float(r['distance'])) < .04, 'Sampled distance differs from target position')
    outside = [r for r in walk if float(r['distance']) > 750]
    boundary = outside[0]
    prior = next(r for r in walk if int(r['tick']) == int(boundary['tick'])-1)
    require(prior['active'] == runner_lock['id'] and float(prior['distance']) <= 750 and
            boundary['active'] != runner_lock['id'] and ends[2]['reason'] == 'target_out_of_range' and ends[2]['tick'] == boundary['tick'],
            'Beam survived the first outside battle tick')
    require(int(outside[-1]['tick'])-int(boundary['tick']) >= 22 and len({r['hp'] for r in outside}) == 1,
            'Living target lost health while outside or hold too short')
    outside_ticks={r['tick'] for r in outside}
    require(not any(r['target']==tracked and r['tick'] in outside_ticks for r in hits), 'Damage on an outside tick')
    reentered = next(r for r in walk if r['leg'] == 'back' and float(r['distance']) <= 750)
    require(reentered['active'] == alternate['id'] and reentered['active_target'] != tracked and
            reentry['id'] != runner_lock['id'] and int(reentry['tick']) >= int(reentered['tick']), 'Original beam resumed across range loss')
    require(ends[-1]['reason']=='round_ended', 'Round end retained a beam')
    events = {'BEAMCHECK_CASE','BEAMCHECK_WALK','CHOICE_OFFER','CHOICE_APPLIED','XP_TEAM','XP_PICKUP',
              'BEAM_LOCK','BEAM_PULSE','BEAM_END','DAMAGE_APPLIED','HIT_RESOLVED'}
    timeline = [tuple(sorted((k,v) for k,v in r.items() if k!='client')) for r in rows if r['event'] in events]
    summary = {'cases_per_client':len(cases),'native_card_inputs_per_client':len(native),'locks':len(binds),'damage_receipts':len(hits),
               'first_target_ticks':ticks,'first_target_hp':[float(r['actual']) for r in first_hits],
               'lock_angles_degrees':[float(cases['geometry_'+k]['angle']) for k in ('first_lock','second_lock','runner_lock')],
               'movement_samples':len(walk),'last_inside':{'tick':int(prior['tick']),'cm':float(prior['distance'])},
               'first_outside':{'tick':int(boundary['tick']),'cm':float(boundary['distance'])},
               'outside_observed_ticks':len(outside),'steady_outside_health':float(boundary['hp']),
               'reentry_tick':int(reentered['tick']),'fresh_lock_tick':int(reentry['tick']),
               'end_reasons':[r['reason'] for r in ends],'matching_events_per_client':len(timeline)}
    return seat, ready[0]['session'], timeline, summary


@include_native_input_counts
def verify(folder, seats):
    folder = Path(folder)
    paths = sorted(folder.glob('lua_player*.log'))
    require(len(paths) == seats == 2, 'Expected two Y3 logs')
    clients = [inspect(path, folder.name) for path in paths]
    require({r[0] for r in clients} == {1,2} and clients[0][1:] == clients[1][1:], 'Two seats disagree')
    return {'run':folder.name,'seats':seats,**clients[0][3]}


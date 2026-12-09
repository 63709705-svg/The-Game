"""Reconcile both original native event/choice logs; no test case counts substitute for those records."""
from pathlib import Path
import json
import math
import re

FIELDS = re.compile(r'(\w+)=([^\s]+)')


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def inspect(path, run):
    rows = []
    for line in path.read_text(encoding='utf-8-sig', errors='replace').splitlines():
        require('stack traceback:' not in line and '[error]' not in line.lower(), f'Lua error in {path.name}')
        if '[MIFA] ' in line:
            fields = dict(FIELDS.findall(line.partition('[MIFA] ')[2]))
            require(fields['run'] == run, 'mixed room')
            fields['_line'] = line
            rows.append(fields)

    def all_of(event, **fields):
        return [r for r in rows if r['event'] == event and all(r.get(k)==str(v) for k,v in fields.items())]

    def one(event, **fields):
        matches = all_of(event, **fields)
        require(len(matches)==1, f'{path.name}: {event} {fields}: found {len(matches)}')
        return matches[0]

    end = one('FIRERITE_END', owners=2, failures=0)
    cases = all_of('FIRERITE_CASE')
    require(len(cases) == int(end['cases']) and all(c['pass']=='1' for c in cases), 'scenario cases')
    seat = int(end['client'])
    require(one('READY', round=1, players=2, roster='1,2')['session'] ==
            one('READY', round=2, players=2, roster='1,2')['session'], 'different roster or room')
    samples = [int(r['sample']) for r in all_of('RITE_CLOCK_SAMPLE')]
    require(samples == [9000], f'near-window clock samples {samples}')
    seek=one('RITE_VISUAL_SEEK',to=7990,round=1)
    require(int(seek['from'])<120,'unexpected clock jump')
    stable=[one('RITE_STATIC_HEROES',stage=stage,progress=3) for stage in ('still_begin','capture_a','capture_b','still_end')]
    ticks=[int(r['tick']) for r in stable]
    require(all(ticks[i+1]-ticks[i]>=38 for i in range(3)),f'insufficient render wait: {ticks}')
    require(len({tuple(r[k] for k in ('x1','y1','x2','y2')) for r in stable})==1,'moved during captures')
    opened = one('FIRE_RITE_OPEN', round=1, tick=8000, participants=2, total=4, radius=300, deadline=9200)
    require(len(all_of('FIRE_RITE_OPEN')) == 1 and len(all_of('FIRE_RITE_END')) == 1, 'extra opening or end')
    circle = [float(opened['x']), float(opened['y'])]
    one('FIRE_RITE_END', round=1, tick=9200, outcome='success', collected=4, total=4)
    kills = all_of('FIRE_RITE_KILL')
    require([k['collected'] for k in kills]==list('1234') and len({k['target'] for k in kills})==4, 'kill registration')
    require([k['player'] for k in kills]==['2','1','2','2'], 'kill attribution')
    deaths = []
    for row in [r for r in cases if r['name'].startswith('death_')]:
        dead = one('UNIT_DIED', team='enemy', target=row['target'], source=row['source'], tick=row['death_tick'])
        require(row['life']==dead['life'], 'distinct corpse')
        registered = all_of('FIRE_RITE_KILL', target=row['target'], tick=row['death_tick'], life=row['life'])
        expected = int(row['after'])-int(row['before'])
        radius = math.dist(circle, [float(row['x']),float(row['y'])])
        require(len(registered)==expected and abs(float(row['radius'])-radius)<.001, 'death radius')
        deaths.append({k: row[k] for k in ('target','life','source','x','y','radius','hero_radius','before','after','death_tick')})
    require(len(deaths)==4 and abs(float(deaths[0]['radius'])-301)<.002 and deaths[0]['before']==deaths[0]['after']=='0'
            and float(deaths[0]['hero_radius'])<300 and abs(float(deaths[1]['radius'])-300)<.002
            and float(deaths[1]['hero_radius'])>300 and deaths[1]['after']=='1', 'outside/edge vs shooter')
    require(kills[-1]['tick']=='9200' and one('FIRERITE_CASE',name='armed_last_tick')['tick']=='9199', 'deadline kill')
    awards = all_of('FIRE_RITE_REWARD_QUEUED')
    require([r['player'] for r in awards]==['1','2'] and len({r['reward'] for r in awards})==2, 'personal awards')
    applied = []
    for r in awards:
        ev = one('CHOICE_APPLIED', reward=r['reward'], origin='ui', player=r['player'])
        require(len(all_of('CHOICE_APPLIED',reward=r['reward']))==1, 'repeat credited')
        one('FIRERITE_CASE',name='replayed_'+r['player'],status='already_submitted')
        applied.append({k:ev[k] for k in ('player','batch','reward','option','origin','before','after')})
    own_probe=one('CHOICE_NATIVE_PROBE',source=seat,reward=awards[seat-1]['reward'])
    require(own_probe['resolved']==own_probe['button'], 'unresolved native control')
    views={}
    for stage in ('open_hud','three_hud','three_hold_hud','completed_hud'):
        hud=one('RITE_LOCAL_HUD',seat=seat,stage=stage)
        views[stage]=hud['_line'].partition('title=')[2]
    projections={}
    for name in ('open_hud','three_hud','three_hold_hud'):
        projection=one('RITE_PAIR_PROJECTED',stage=name,seat=seat)
        points=[list(map(float, pair.split(','))) for pair in projection['points'].split('|')]
        require(len(points)==48 and min(float(projection[k]) for k in ('rx','ry'))>0,'missing ring geometry')
        projections[name]={'origin':'bottom_left','viewport':list(map(int,projection['viewport'].split('x'))),
            'center':[float(projection['cx']),float(projection['cy'])],'half_extents':[float(projection['rx']),float(projection['ry'])],
            'vertices':points}
    one('FIRERITE_CASE',name='cleared_after_win')
    one('FIRERITE_CASE',name='returned_to_camp',round=2)
    one('ROUND_INPUT_SYNC',action='return',origin='ui',accepted=1,source=1,round=1)
    one('ROUND_INPUT_SYNC',action='start',origin='ui',accepted=1,source=1,round=2)
    one('FIRERITE_CASE',name='reopened_no_claim',round=2)
    one('FIRERITE_CASE',name='second_still_open')
    require(max(math.dist(a,b) for a,b in zip(projections['three_hud']['vertices'],projections['three_hold_hud']['vertices']))<=1,
            'circle projection moved more than a viewport pixel between the stationary captures')
    return {'seat':seat,'clock_samples':samples,'fixture_seek_from':int(seek['from']),'stationary_ticks':ticks,
            'stationary_xy':[float(stable[0][k]) for k in ('x1','y1','x2','y2')],'center':circle,'deaths':deaths,'deadline_kill':{k:kills[-1][k] for k in
        ('tick','target','player','x','y','collected')},'awards':applied,'hud':views,'projected_ring':projections,'cases':len(cases)}


def verify(folder):
    folder = Path(folder)
    paths = sorted(folder.glob('lua_player*.log'))
    require(len(paths)==2, 'two original graphical seat logs required')
    seats=[inspect(p, folder.name) for p in paths]
    require([s['seat'] for s in seats]==[1,2], 'client identity')
    fields=('deaths','awards','center','deadline_kill','clock_samples','cases')
    require(all(seats[0][k]==seats[1][k] for k in fields), 'disagreement between clients')
    return {'room':folder.name,'seats':seats}


if __name__=='__main__':
    import sys
    print(json.dumps(verify(sys.argv[1]),ensure_ascii=False,indent=2))

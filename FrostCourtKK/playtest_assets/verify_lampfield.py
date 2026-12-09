"""Verify both original Y3 logs of the short, moving SP_018 arena."""
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts
from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL='SP_018'
PICKS={1:['UG_007','SP_006','UG_007','SP_006','SP_011','SP_011','UG_007',SPELL,SPELL],
       2:['UG_007','SP_006','UG_007','SP_003','SP_003','SP_007','UG_007','SP_006','SP_007']}

def inspect(path,run):
    rows=read_native_rows(path,run)
    def select(event,**fields):
        return [r for r in rows if r['event']==event and all(r.get(k)==str(v) for k,v in fields.items())]
    ends=select('LAMPFIELD_END',cases=21,failures=0,owners=2)
    require(len(ends)==1 and not select('LAMPFIELD_ERROR'),'Native lamp-field suite did not pass')
    seat=int(ends[0]['client'])
    ready=select('READY',players=2,roster='1,2')
    require(ready and len({r['session'] for r in ready})==1,'Missing native peer identities')
    cases=select('LAMPFIELD_CASE',**{'pass':'1'})
    keyed={r['name']:r for r in cases}
    required={'prepare','start','owner_hud_1','owner_hud_2','first_center','moving_center','exit_radius',
              'rank_two','choice_pause','departed_owner','owner_leave_and_round_end','finished'}
    required.update(f'expansion_level_{n}' for n in range(2,11))
    require(len(cases)==len(required)==21 and set(keyed)==required,'Missing scenario cases')
    for owner,choices in PICKS.items():
        applied=select('CHOICE_APPLIED',player=owner)
        require([x['option'] for x in applied]==choices and all(x['origin']=='ui' for x in applied),'Wrong actual upgrades')
    clicks=select('CHOICE_NATIVE_PROBE',source=seat)
    require(len(clicks)==9 and all(x['button']==x['resolved'] and x['touch']=='0' for x in clicks),'Missing native button clicks')
    require(select('XP_PICKUP'),'Missing normal reward pickups')
    first=keyed['first_center']
    second=keyed['moving_center']
    require((float(first['x'])-float(second['x']))**2+(float(first['y'])-float(second['y']))**2>float(first['radius'])**2,
            'The carrier did not move outside the original radius')
    targets=[first['first'],first['second']]
    require(len(set(targets))==2,'Missing distinct enemies')
    casts=select('AREA_CAST',spell=SPELL)
    require(len(casts)==4 and [int(c['level']) for c in casts]==[1,1,1,2],'Unexpected pulse ranks')
    require([c['id'] for c in casts]==[keyed[name]['area'] for name in ('first_center','moving_center','exit_radius','rank_two')],'Unexpected area IDs')
    all_hits=[]
    for cast,expected,hp in zip(casts,([targets[0]],[targets[1]],[],targets),(749,749,0,692.9)):
        aid=cast['id']
        require(cast['source']=='1' and len(select('AREA_PULSE',spell=SPELL,id=aid,reason='self',pulse=1,tick=cast['tick']))==1,
                'Pulse did not apply once at cast time')
        hits=select('DAMAGE_APPLIED',spell=SPELL,cast=aid)
        require([h['target'] for h in hits]==expected, 'Unexpected enemy inside/outside moving radius')
        for h in hits:
            require(h['source']=='1' and h['relation']=='enemy' and abs(float(h['actual'])-hp)<.03
                    and abs(float(h['amount'])-float(cast['damage']))<.03,'Incorrect native enemy health')
            all_hits.append(h)
        require(len(select('AREA_END',spell=SPELL,id=aid))==1,'Area not released once')
    require(len({r['key'] for r in all_hits})==4,'Repeated aura target receipt')
    stop=keyed['owner_leave_and_round_end']
    require(keyed['choice_pause']['wall_steps']=='14' and stop['fx']==stop['fields']==stop['enemies']=='0','Pause/cleanup failed')
    synced={'LAMPFIELD_CASE','CHOICE_OFFER','CHOICE_APPLIED','XP_PICKUP','XP_TEAM','AREA_CAST','AREA_PULSE','AREA_END','DAMAGE_APPLIED','HIT_RESOLVED'}
    seq=[tuple(sorted((k,v) for k,v in r.items() if k!='client')) for r in rows if r['event'] in synced]
    return seat,ready[0]['session'],seq

@include_native_input_counts
def verify(folder,seats):
    folder=Path(folder)
    paths=sorted(folder.glob('lua_player*.log'))
    require(seats==len(paths)==2,'Expected exactly two original clients')
    clients=[inspect(p,folder.name) for p in paths]
    require({r[0] for r in clients}=={1,2} and clients[0][1:]==clients[1][1:],'Peer event, ordering or native HP differs')
    return {'run':folder.name,'seats':2,'cases_per_client':21,'matching_events_per_client':len(clients[0][2]),
            'native_card_inputs_per_client':9,'zones_per_client':4,'enemy_damage_receipts_per_client':4,
            'rank_damage':[51,56.1],'battle_paused_callbacks':14}


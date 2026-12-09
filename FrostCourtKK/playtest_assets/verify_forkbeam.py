"""Replay one native two-client forked-beam room from its original Y3 logs."""
import argparse
import json
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts, gained_rate
from verify_piercing import read_expansion_rows as read_native_rows, require
from verify_seeking import ORDINARY, SPELL


def inspect(path, run):
    rows=read_native_rows(path,run)
    def select(event, **fields):
        return [r for r in rows if r['event']==event and all(r.get(k)==str(v) for k,v in fields.items())]
    end=select('FORKBEAM_END',owners=2,failures=0)
    require(len(end)==1 and not select('FORKBEAM_ERROR'),'Incomplete native fork room')
    seat=int(end[0]['client'])
    ready=select('READY',players=2,roster='1,2')
    require(ready and len({r['session'] for r in ready})==1,'Missing session')
    cases=select('FORKBEAM_CASE',**{'pass':1});named={r['name']:r for r in cases}
    required={'prepare','start','equal_before_seal','expansion_imprint','one_fork','field','two_targets_same_tick',
              'empty_slot_keeps_share','new_first_lock','finished'} | {f'expansion_level_{n}' for n in range(2,15)}
    require(set(named)==required and len(cases)==len(named)==int(end[0]['cases']),'Missing or duplicate cases')
    require(len(select('FORKBEAM_SEEK',to=2999))==1 and len(select('SEAL_OPEN',id='EV_002',count=3))==1 and
            len(select('SEAL_SPAWN'))==3 and len(select('SEAL_END',id='EV_002',outcome='success',left=0))==1,'Normal seal reward missing')
    expected_rate=1.9*(1+gained_rate(rows,SPELL))
    intervals=(9,10) if gained_rate(rows,SPELL) else (10,11)
    for owner in (1,2):
        cards=select('CHOICE_APPLIED',player=owner)
        require([r['option'] for r in cards]==ORDINARY+(['AU_002'] if owner==1 else ['AU_007']) and
                all(r['origin']=='ui' for r in cards),'Different spell ranks, generic upgrades or reward')
        offers=select('CHOICE_OFFER',player=owner,kind='imprint')
        require(len(offers)==1 and 'AU_002' in offers[0]['options'].split(','),'Required imprint was never offered')
    clicks=select('CHOICE_NATIVE_PROBE',source=seat)
    require(len(clicks)==14 and all(r['button']==r['resolved'] and r['touch']=='0' for r in clicks),'Missing native card input')
    field=named['field']
    walker,stay,control=field['walker'],field['stay'],field['control']
    require(len({walker,stay,control})==3,'Targets overlap')
    locks=select('BEAM_LOCK',spell=SPELL)
    require(len(locks)==4 and [r['target'] for r in locks]==[walker,stay,control,walker] and
            [r['source'] for r in locks]==['1','1','2','1'] and len({r['id'] for r in locks})==4,'Wrong lock assignment')
    original,surviving,single,fresh=locks
    require([r.get('slot','1') for r in locks]==['1','2','1','1'],'Slot moved or was reused incorrectly')
    hits=select('DAMAGE_APPLIED',spell=SPELL);pulses=select('BEAM_PULSE',spell=SPELL)
    require(len(hits)==len(pulses)==len({r['key'] for r in hits}),'Duplicate or missing native HP change')
    history={walker:5000.,stay:5000.,control:5000.};windows={};by_lock={r['id']:[] for r in locks}
    for h,p in zip(hits,pulses):
        who,victim,tick=h['source'],h['target'],int(h['tick']);damage=87.36 if who=='1' else 145.60
        require(h['cast']==p['id'] and h['key']==p['hitkey'] and h['source']==p['source'] and victim==p['target'] and
                h['tick']==p['tick'] and p['level']=='1' and abs(float(p['frequency'])-expected_rate)<.0001,'Wrong emitter or timing')
        if who=='1':
            require(int(p['beams'])==2 and abs(float(p['total_damage'])-174.72)<.015,'Wrong configured total')
        require(abs(float(p['damage'])-damage)<.015 and abs(float(h['amount'])-damage)<.025 and
                abs(float(h['before'])-history[victim])<.03 and abs(float(h['actual'])-(history[victim]-damage))<.03,
                'Actual HP changed by the wrong share')
        history[victim]=float(h['actual'])
        by_lock[p['id']].append(tick)
        windows.setdefault(tick,[]).append((who,victim,damage))
    times=by_lock[single['id']]
    require(times==by_lock[surviving['id']] and list(windows)==times and
            all(b-a in intervals for a,b in zip(times,times[1:])),'Unaffected branch or ordinary seat missed its cadence')
    require(len(by_lock[original['id']])>=3 and len(by_lock[fresh['id']])>=2,'Not enough stable or refilled pulses')
    for batch in windows.values():
        fork_targets=[victim for who,victim,amount in batch if who=='1']
        require(len(fork_targets)==len(set(fork_targets)) and len(fork_targets) in (1,2) and stay in fork_targets,
                'Duplicated target or damage was redirected')
    samples=select('FORKBEAM_STEP')
    ticks=[int(r['tick']) for r in samples]
    require(ticks==list(range(ticks[0],ticks[-1]+1)),'Movement samples are incomplete')
    outside=[r for r in samples if float(r['d'])>750]
    boundary=outside[0];before=samples[ticks.index(int(boundary['tick']))-1]
    ends=select('BEAM_END',spell=SPELL,id=original['id'],reason='target_out_of_range')
    require(len(ends)==1 and ends[0]['tick']==boundary['tick'] and boundary['a']=='0' and before['a']==original['id'],
            'First branch did not stop on its first out-of-range tick')
    require(len(outside)>=22 and len({r['walker_hp'] for r in outside})==1 and all(r['a']=='0' for r in outside),
            'Lost target was damaged or empty branch remained')
    require(all(r['b']==surviving['id'] and r['bt']==stay and r['c']==single['id'] and r['ct']==control for r in samples),
            'Other branch or other player lost its target')
    empty=[t for t in times if int(boundary['tick'])<=t<int(fresh['tick'])]
    require(len(empty)>=2 and all(len(windows[t])==2 for t in empty),'No proof of multiple undoubled one-target intervals')
    reentered=next(r for r in samples if r['phase']=='returning' and float(r['d'])<=750)
    require(int(fresh['tick'])>=int(reentered['tick']) and len(select('BEAM_END',spell=SPELL,reason='round_ended'))==3,
            'Wrong reacquisition or retained beam at finish')
    # Native screen-space geometry is local to one camera. Never compare those coordinates between clients.
    screens=select('FORKBEAM_SCREEN',viewer=seat)
    if screens:
        require(len(screens)==8,'Incomplete native screenshot geometry')
        if seat==1:
            for r in screens:
                slot=int(r['slot'])
                lit=r['stage'] in ('both','refilled') or r['stage']=='one' and slot==2
                require(int(r['shown'])==int(lit),'Unexpected visible branch')
                if lit:
                    require(r['hud_target']==r['target'] and all(abs(float(r[a])-float(r[b]))<.1 for a,b in
                            (('x','hud_x'),('y','hud_y'),('tx','hud_tx'),('ty','hud_ty'))),'HUD and independently projected endpoints differ')
    tracked={'FORKBEAM_CASE','FORKBEAM_SEEK','FORKBEAM_STEP','XP_TEAM','XP_PICKUP','CHOICE_OFFER','CHOICE_APPLIED',
             'SEAL_OPEN','SEAL_END','BEAM_LOCK','BEAM_PULSE','BEAM_END','HIT_RESOLVED','DAMAGE_APPLIED'}
    timeline=[tuple(sorted((k,v) for k,v in r.items() if k!='client')) for r in rows if r['event'] in tracked]
    data={'cases_per_client':len(cases),'synchronized_events':len(timeline),'native_choices_each':len(clicks),
          'fork_total_two_targets':174.72,'fork_share_per_target':87.36,'ordinary_damage':145.6,'beam_damage_receipts':len(hits),
          'same_pulse_ticks':times,'per_lock_ticks':by_lock,'branch_ids':{'lost':original['id'],'retained':surviving['id'],'peer':single['id'],'refilled':fresh['id']},
          'last_inside':{'tick':int(before['tick']),'cm':float(before['d'])},'first_outside':{'tick':int(boundary['tick']),'cm':float(boundary['d'])},
          'outside_samples':len(outside),'unchanged_outside_hp':float(boundary['walker_hp']),'empty_slot_damage_ticks':empty,
          'reentry_tick':int(reentered['tick']),'refilled_tick':int(fresh['tick']),'movement_samples':len(samples)}
    return seat,ready[0]['session'],timeline,data


@include_native_input_counts
def verify(folder,seats):
    folder=Path(folder);logs=sorted(folder.glob('lua_player*.log'))
    require(seats==len(logs)==2,'Expected two original native logs')
    clients=[inspect(p,folder.name) for p in logs]
    require({r[0] for r in clients}=={1,2} and clients[0][1:]==clients[1][1:],'Client logs differ')
    return {'run':folder.name,'seats':2,**clients[0][3]}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room',type=Path)
    print(json.dumps(verify(parser.parse_args().room,2),ensure_ascii=False,indent=2))


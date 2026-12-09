"""Recalculate original-follow menu coverage by combat time and the actual living party."""
import argparse
import bisect
import csv
import json
import re
from collections import Counter
from pathlib import Path

fields = re.compile(r'\b(\w+)=([^\s]+)')

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def combat_period(tick):
    if tick < 2400: return 'opening_0_2min'
    if tick < 7200: return 'middle_2_6min'
    if tick < 9600: return 'late_6_8min'
    return 'boss'

def frames(source):
    with source.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))

def observer(path,run,seat):
    alive=set(range(1,5))
    changes=[];population=[]
    for line in path.open(encoding='utf-8-sig',errors='replace'):
        if ' event=NATURAL_POP ' not in line and ' event=NATURAL_MARK ' not in line:
            continue
        row=dict(fields.findall(line))
        assert row['run']==run and row['client']==seat
        stamp=int(row['counter_ns'])/1e9
        if row['event']=='NATURAL_POP':
            if int(row['living'])!=len(alive):raise ValueError(('living timeline mismatch',round(stamp,4),row['living'],alive))
            population.append((stamp,int(row['tick']),int(row['mobs']),len(alive)))
        elif row.get('source_event')=='GHOST_ENTER':
            actor=int(row['player'])
            assert actor in alive
            alive.remove(actor)
            changes.append((stamp,frozenset(alive)))
        elif row.get('source_event')=='RESCUE_COMPLETE':
            actor=int(row['player'])
            assert actor not in alive
            alive.add(actor)
            changes.append((stamp,frozenset(alive)))
    return changes,population

def summarize(room,out):
    run=room.name
    capture=read(room/'performance/seat_processes.json')
    results=read(room/'performance/natural_party.json')
    assert capture['run']==results['run']==run
    summaries={k:read(room/k/'choice_frames.json') for k in ('DXGI','FrameView')}
    assert all(r['run']==run for r in summaries.values())
    windows={k:frames(room/k/'choice_windows.csv') for k in summaries}
    assert len(windows['DXGI'])==len(windows['FrameView'])
    rows=[];phase=Counter();life=Counter()
    for seat,entry in capture['seats'].items():
        changes,pop=observer(room/entry['log'],run,seat)
        change_times=[p[0] for p in changes]; sample_ticks=[p[1] for p in pop]
        for dx,sd in zip(windows['DXGI'],windows['FrameView']):
            if dx['seat']!=seat:continue
            for key in ('seat','tick','open_qpc','close_qpc','offers','choices'):assert dx[key]==sd[key]
            tick=int(dx['tick']);phase_name=combat_period(tick)
            phase[phase_name]+=1
            before=bisect.bisect_right(change_times,float(dx['open_qpc']))-1
            living=changes[before][1] if before>=0 else frozenset(range(1,5))
            life[len(living)]+=1
            pop_pos=bisect.bisect_right(sample_ticks,tick)-1
            nearest=pop[pop_pos] if pop_pos>=0 else None
            row=dict(seat=seat,tick=tick,period=phase_name,living=len(living),this_seat_ghost=int(seat) not in living,
                     preceding_population_tick=nearest[1] if nearest else None,preceding_mobs=nearest[2] if nearest else None,
                     offers=dx['offers'],choices=dx['choices'])
            for source,w in [('dxgi',dx),('frameview',sd)]:
                for key in ('frames','coverage_pct','max_ms','over50','over100','over250','over1000','edge_coverage_pct','peak_including_edges'):
                    row[source+'_'+key]=w[key]
            rows.append(row)
    assert len(rows)==len(windows['DXGI'])
    p1=results['players']['1']
    reaches={s:p['natural_final_stage_reached'] for s,p in results['players'].items()}
    assert len(set(reaches.values()))==1
    summary=dict(run=run,combat_end_tick=p1['entire_match']['to_tick'],combat_s=p1['entire_match']['to_tick']/20,
                 outcome=p1['outcome'],native_late_phase=all(reaches.values()),boss_reached=p1['boss_reached'],
                 ghost_entries=p1['ghost_entries'],rescues_completed=p1['rescues_completed'],
                 observed_seat_menus_by_period=dict(phase),observed_seat_menus_by_living=dict(life),
                 measurements={k:v['pooled'] for k,v in summaries.items()})
    out.mkdir(parents=True,exist_ok=True)
    (out/'formal_follow_coverage.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
    with (out/'formal_follow_by_menu.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    print(run,summary['combat_s'],summary['native_late_phase'],dict(phase),dict(life))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('room',type=Path);p.add_argument('out',type=Path)
    a=p.parse_args();summarize(a.room,a.out)

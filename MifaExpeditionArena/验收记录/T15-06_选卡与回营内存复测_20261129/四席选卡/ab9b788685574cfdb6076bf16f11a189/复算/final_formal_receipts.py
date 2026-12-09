"""Verify final production scene flags, all four endings, and full late-wave native observations."""
import argparse,csv,json,re,hashlib,shutil
from pathlib import Path
from collections import Counter
F=re.compile(r'\b(\w+)=([^\s]+)')
def read(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def collect(room,strategy):
    run=room.name
    suite=read(room/'performance/natural_party.json')['players']
    trace=read(room/'performance/seat_processes.json')['seats']
    exits=read(room/'performance/seat_exits.json')['seats']
    assert len(suite)==len(trace)==len(exits)==4
    assert not any((room/'performance'/name).exists() for name in ['choice_d3d11','choice_cpu.log','choice_d3d11.log'])
    expected=list(range(7200,9600,20))
    all_samples=[];seats={}
    for seat,entry in sorted(trace.items()):
        stats=suite[seat];exit_info=exits[seat]
        assert exit_info['pid']==entry['pid'] and exit_info['code_before_job_cleanup']==exit_info['code_after_job_cleanup']==0
        flags=[];events=Counter();rows=[];boss=[];mode=[]
        for line in (room/entry['log']).open(encoding='utf-8-sig',errors='replace'):
            if not any(part in line for part in [' event=SCENE_PLACED_ATTACK ',' event=NATURAL_MARK ',' event=NATURAL_POP ',' event=NATURAL_INPUT ',' event=NATURAL_CHOICE_AUDIO ']):continue
            r=dict(F.findall(line))
            assert r['run']==run and r['client']==seat
            if r['event']=='SCENE_PLACED_ATTACK':
                flags.append({k:r.get(k) for k in ('placement','native','template','owner','was_banned','attack_banned')})
            elif r['event']=='NATURAL_INPUT':mode.append(r.get('movement'))
            elif r['event']=='NATURAL_CHOICE_AUDIO':raise AssertionError('diagnostic audio in formal room')
            elif r['event']=='NATURAL_MARK':
                events[r['source_event']]+=1
                if r['source_event']=='BOSS_SPAWN':boss.append(int(r['tick']))
            elif r['event']=='NATURAL_POP' and 7200<=int(r['tick'])<9600:
                rows.append({'seat':int(seat),'tick':int(r['tick']),'online':int(r['online']),'living':int(r['living']),
                             'mobs':int(r['mobs']),'qpc_s':int(r['counter_ns'])/1e9})
        assert len(flags)==1 and flags[0]==dict(placement='1',native='1',template='134218426',owner='1',was_banned='0',attack_banned='1')
        assert mode==(['independent'] if strategy=='independent' else [])
        assert events['GHOST_ENTER']==stats['ghost_entries'] and events['RESCUE_COMPLETE']==stats['rescues_completed']
        p=stats['account_readback']
        assert p['seat']==seat and p['match']==run+'.r1' and p['reward']==p['balance']
        late=next((phase for phase in stats['stages'] if phase['name']=='build'),{})
        alive=sum(r['online']==r['living']==4 for r in rows)
        passes=[r['tick'] for r in rows]==expected and alive==120 and boss==[9600]
        if late:assert bool(late['four_alive_through_late_wave'])==bool(passes and not late.get('late_wave_ghost_entries',0))
        seats[seat]=dict(scene_flags=flags[0],result=stats['outcome'],account=p,late_samples=len(rows),
            late_with_all_alive=alive,late_persistent_4=bool(passes and not late.get('late_wave_ghost_entries',0)),
            mean_mobs=round(sum(r['mobs'] for r in rows)/len(rows),4) if rows else None,
            peak_mobs=max((r['mobs'] for r in rows),default=None),boss_spawn_ticks=boss,
            ghost_total=events['GHOST_ENTER'],revivals=events['RESCUE_COMPLETE'],rescues_started=events['RESCUE_START'],
            boss_deaths=events['BOSS_DEATH'],late=late)
        all_samples.extend(rows)
    dst=room/'最终正式口径'
    dst.mkdir(exist_ok=True)
    data=dict(run=run,movement=strategy,capture='FrameView SDK + DXGI Present, normal sound and input',seats=seats,
              total_late_seat_seconds=len(all_samples),four_alive_late_seat_seconds=sum(r['online']==r['living']==4 for r in all_samples),
              complete_four_alive=all(v['late_persistent_4'] for v in seats.values()),
              full_life_boss_win=all(v['late_persistent_4'] and v['ghost_total']==0 and v['rescues_started']==0 and v['revivals']==0
                  and v['boss_deaths']==1 and v['result']==['win','boss_defeated'] for v in seats.values()))
    (dst/'formal_scene_late_receipts.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    with (dst/'formal_late_population.csv').open('w',encoding='utf-8-sig',newline='') as out:
        w=csv.DictWriter(out,fieldnames=['seat','tick','online','living','mobs','qpc_s']);w.writeheader();w.writerows(all_samples)
    print(run,strategy,data['complete_four_alive'],len(all_samples),seats['1']['result'])
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('room',type=Path);p.add_argument('strategy',choices=('follow','independent'))
    a=p.parse_args();collect(a.room,a.strategy)

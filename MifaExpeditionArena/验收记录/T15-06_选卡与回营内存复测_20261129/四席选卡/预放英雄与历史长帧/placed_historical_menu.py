"""Join 13 genuine old choice stalls to recorded positions and deaths, with explicit missing visibility."""
import csv,json,math,re,sys
from collections import Counter,defaultdict
from pathlib import Path
import bisect

base=Path('MifaExpeditionArena/验收记录/T15-06_选卡与回营内存复测_20261129/四席选卡')
oldroot=base.parent.parent/'T15-06_四席卡顿内存与拾取_20261128/四人自然实战'
px,py=-3398.42,2403.24
fields=re.compile(r'\b(\w+)=([^\s]+)')

def csvrows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def dist(x,y):return round(math.hypot(float(x)-px,float(y)-py),2)
def logs(run,seat):
    fname=f'lua_player0{seat}_test_account{seat}.log'
    path=base/run/fname
    return path if path.is_file() else oldroot/run/fname
def parse(run,seat):
    records=defaultdict(list);ghost=set();deaths={};types=Counter();exact_placed_marks=0
    for line in logs(run,seat).open(encoding='utf-8-sig',errors='replace'):
        if ' event=' not in line:continue
        r=dict(fields.findall(line))
        if r.get('run')!=run:continue
        t=int(r['tick']);ev=r['event'];types[ev]+=1
        if ev=='GHOST_ENTER':
            ghost.add(int(r['player']))
            records['entries'].append((t,int(r['player']),float(r['x']),float(r['y']),ev,dist(r['x'],r['y'])))
        elif ev=='GHOST_EXIT':ghost.discard(int(r['player']))
        if ev=='NATURAL_MARK' and r.get('source_event')=='CHOICE_WORLD' and r.get('paused')=='1':
            records['world'].append((t,set(ghost)))
        if ev.startswith('PLACED_') or r.get('ability')=='134239426' or r.get('ability_key')=='134239426':
            exact_placed_marks+=1
        def add(role,who,x,y):
            if x is not None and y is not None:
                records[role].append((t,who,float(x),float(y),ev,dist(x,y)))
        if ev in ('HERO','GHOST_ENTER','PACE_SAMPLE','XP_PICKUP'):
            add('players',int(r['player']),r.get('x'),r.get('y'))
        elif ev=='XP_ATTRACT':
            add('players',int(r['player']),r.get('target_x'),r.get('target_y'))
        elif ev=='ROAD_SPEED' and int(r['player']) not in ghost:
            add('players',int(r['player']),r.get('x'),r.get('y'))
        if ev=='ENEMY_SPAWN' and r.get('reason')=='ok':add('enemy',r['target'],r.get('x'),r.get('y'))
        elif ev=='XP_ORB_DROP':add('enemy',r['source'],r.get('death_x'),r.get('death_y'))
        elif ev=='SPIT_FIRE':add('enemy',r['source'],r.get('x'),r.get('y'))
        elif ev=='HIT_RESOLVED' and int(r['target'])>4 and r.get('relation')=='enemy':
            add('enemy',r['target'],r.get('x'),r.get('y'))
        elif ev=='SPELL_CONTACT' and int(r['target'])>4:
            add('enemy',r['target'],r.get('tx'),r.get('ty'))
        if ev=='UNIT_DIED' and r.get('team')=='enemy':
            deaths[t,r.get('target')]=r
    return records,deaths,types,exact_placed_marks

def nearest(ps,t,s):
    return min((p for p in ps if p[1]==s),key=lambda p:(abs(p[0]-t),p[0]>t,p[4]!='GHOST_ENTER'),default=None)
def desc(row):
    if row is None:return None
    return dict(tick=row[0],id=row[1],x=row[2],y=row[3],source_event=row[4],to_placed_cm=row[5])
peaks=csvrows(base/'四场长帧起点与已提交帧.csv')
map_life={(r['run'],int(r['seat']),int(r['tick'])):r for r in csvrows(base/'六场选卡时的存活与救援.csv')}
cache={};rows=[];extra={}
for peak in peaks:
    run,seat,t=peak['run'],int(peak['seat']),int(peak['tick'])
    k=run,seat
    if k not in cache:cache[k]=parse(*k)
    records,deaths,types,markers=cache[k]
    life=map_life[run,seat,t]
    player_positions={s:desc(nearest(records['players'],t,s)) for s in range(1,5)}
    before={s:desc(max((p for p in records['players'] if p[1]==s and p[0]<=t),key=lambda p:p[0],default=None)) for s in range(1,5)}
    nearby=[p for p in records['enemy'] if abs(p[0]-t)<=20]
    native=[(dt,actor) for (dt,actor),r in deaths.items() if r['hits']=='0' or r['key']=='native' or r['kind']=='native']
    # Count only actual logged contacts/deaths/candidate spawns, never infer all moving enemies.
    image={c:n for c,n in types.items() if c.startswith('CAMERA') or c in ('PACE_SCREEN','NATURAL_CAMERA','PLACED_POSE')}
    own=player_positions[seat]
    detailed=dict(run=run,seat=seat,tick=t,ms=float(peak['peak_ms']),alive=int(life['living']),ghost=life['this_seat_ghost']=='1',
        tracked_positions=player_positions,latest_before_or_at=before,nearest_enemy_in_one_combat_second=desc(min(nearby,key=lambda p:p[5],default=None)),
        latest_this_ghost_entry=desc(max((p for p in records['entries'] if p[1]==seat and p[0]<=t),key=lambda p:p[0],default=None)),
        nearest_enemy_across_whole_run=desc(min(records['enemy'],key=lambda p:p[5],default=None)),
        nearest_in_time_enemy_observation_within_500cm=desc(min((p for p in records['enemy'] if p[5]<=500),key=lambda p:abs(t-p[0]),default=None)),
        candidate_enemy_position_reports_in_1s=len(nearby),all_enemy_deaths_in_1s=sum(abs(dt-t)<=20 for dt,actor in deaths),
        zero_hit_or_native_deaths_in_1s=sum(abs(dt-t)<=20 for dt,actor in native),all_zero_hit_or_native_deaths=len(native),
        total_registered_enemy_deaths=len(deaths),all_native_preplaced_markers_in_this_log=markers,any_logged_camera_evidence=image)
    extra[run[:4]+'_'+str(seat)+'_'+str(t)]=detailed
    enemy=detailed['nearest_enemy_in_one_combat_second']
    rows.append(dict(run=run,seat=seat,tick=t,peak_ms=peak['peak_ms'],living=life['living'],seat_ghost=life['this_seat_ghost'],
        position_evidence=own['source_event'] if own else None,position_tick=own['tick'] if own else None,
        position_delta_ticks=own['tick']-t if own else None,x=own['x'] if own else None,y=own['y'] if own else None,
        position_to_placed_cm=own['to_placed_cm'] if own else None,
        nearby_enemy_evidence=enemy['source_event'] if enemy else None,nearby_enemy_tick=enemy['tick'] if enemy else None,
        nearby_enemy_to_placed_cm=enemy['to_placed_cm'] if enemy else None,
        enemy_observations=detailed['candidate_enemy_position_reports_in_1s'],enemy_deaths=detailed['all_enemy_deaths_in_1s'],
        unexplained_deaths=detailed['zero_hit_or_native_deaths_in_1s'],direct_attack_or_projectile=markers,
        direct_camera_or_projection_events=sum(image.values())))
assert len(rows)==13
out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
with (out/'historical_13_menu_spatial.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
(out/'historical_13_menu_spatial.json').write_text(json.dumps(extra,indent=2,ensure_ascii=False),encoding='utf-8')
for r in rows:print(r['run'][:4],r['seat'],r['tick'],r['position_evidence'],r['position_delta_ticks'],r['position_to_placed_cm'],r['nearby_enemy_to_placed_cm'],r['enemy_observations'],r['unexplained_deaths'],r['direct_camera_or_projection_events'])

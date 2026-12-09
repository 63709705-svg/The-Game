"""Conservative per-call-site bounds, first closed 8-minute field of an archived survey2 solo room."""
import json
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from spawn_bound import upper as spawn_bound_upper
src=Path(sys.argv[1]); end_tick=9600
mobs={}; first_moves=set(); melee_lower=set(); shoot_lower=set(); samples=0; checked_spawns=0
rx=re.compile(rb"(\w+)=([^\s]+)")
for line in src.open("rb"):
    if b"[MIFA]" not in line:continue
    match=re.search(rb" round=(\d+) mode=\S+ tick=(\d+) event=(\S+)",line)
    if not match:continue
    rnd,tick=int(match[1]),int(match[2])
    if rnd>1 or (rnd==1 and tick>end_tick):break
    if rnd!=1:continue
    ev=match[3]
    if ev not in (b"ENEMY_SPAWN",b"ENEMY_SPAWN_SKIP",b"ENEMY_TARGET",b"UNIT_DIED",b"ACTOR_REMOVED",b"PACE_SAMPLE"):continue
    d=dict(rx.findall(line))
    if ev in (b"ENEMY_SPAWN",b"ENEMY_SPAWN_SKIP") and d.get(b"reason") not in (b"cap",b"no_hero"):
        checked_spawns+=1
    if ev==b"ENEMY_SPAWN":
        uid=int(d[b"target"]);mobs[uid]=[tick,end_tick,d[b"kind"].decode()]
    elif ev==b"ENEMY_TARGET":
        uid=int(d[b"enemy"]);kind=d[b"kind"];dist=float(d[b"distance"])
        if uid in mobs and d[b"previous"]==b"0" and d[b"player"]==b"1" and ((kind==b"EN_001" and dist>150.01) or (kind==b"EN_005" and dist>760.01)):
            first_moves.add(uid)
            (melee_lower if kind==b"EN_001" else shoot_lower).add(uid)
    elif ev in (b"UNIT_DIED",b"ACTOR_REMOVED") and d.get(b"team")==b"enemy":
        uid=int(d[b"target"])
        if uid in mobs:mobs[uid][1]=min(mobs[uid][1],tick)
    elif ev==b"PACE_SAMPLE":samples+=1

def think_slots(a,b):
    return b//5-(a-1)//5

upper=sum(think_slots(a,b) for a,b,_ in mobs.values())
crawler_upper=sum(think_slots(a,b) for a,b,kind in mobs.values() if kind=="EN_001")
steers=(end_tick+8)//9
spawn_floor, spawn_ceil = spawn_bound_upper(src,Path("MifaExpeditionArena/maps/EntryMap/script/mifa_map_layout.lua"))
assert spawn_floor == len(mobs)
print(json.dumps({"scope":"first archived solo field, ticks 1..9600, ordinary chase and solo survey pilot only",
  "ordinary_mobs":len(mobs),"sampled_seconds":samples,"crawler_initial_move_lower":len(melee_lower),"spitter_initial_move_lower":len(shoot_lower),
  "enemy_move_orders_lower_upper":[len(first_moves),upper],"crawler_flank_walk_query_lower_upper":[0,crawler_upper],
  "pilot_steer_calls_upper":steers,"pilot_walk_query_lower_upper":[0,steers*16],
  "pilot_move_orders_lower_upper":[0,steers],"spawn_attempts_entering_validation":checked_spawns,"spawn_walk_query_lower_upper":[spawn_floor,spawn_ceil], "spawn_flank_pilot_walk_query_lower_upper":[spawn_floor,spawn_ceil+crawler_upper+steers*16],
  "enemy_plus_pilot_move_orders_lower_upper":[len(first_moves),upper+steers],
  "note":"Spawn upper uses the logged accepted center, rounded distance to the sole hero, pack anchor and cyclic placement offsets to exclude impossible earlier candidates; other engine consumers excluded. Lower order count uses first acquired single hero strictly beyond unrounded attack range; upper assumes one order for each eligible five-tick AI slot."},indent=2))


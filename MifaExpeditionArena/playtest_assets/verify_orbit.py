"""Reconstruct both SP_002 turns and their native HP receipts from each client's log."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts

from verify_piercing import read_expansion_rows as read_native_rows, require


SPELL = "SP_002"
EARLY = ["UG_006","SP_006","UG_006","SP_013","SP_003","SP_006","UG_006","SP_006",
         "SP_006","SP_006","UG_006","SP_013","SP_013","SP_003","UG_006"]


def xy(row, x, y):
    return float(row[x]), float(row[y])


def first_contact(prev, now, prev_angle, angle, inner, outer, half_width):
    """Sample the swept blade at 257 orientations independent of the Lua contact search."""
    for i in range(257):
        t = i / 256
        x, y = (a + (b-a)*t for a,b in zip(prev,now))
        theta = math.radians(prev_angle + (angle-prev_angle)*t)
        dx,dy = math.cos(theta),math.sin(theta)
        along = min(outer,max(inner,x*dx+y*dy))
        if math.hypot(x-along*dx,y-along*dy) <= half_width:
            return True
    return False


def reconstruct(select, cast, rank):
    cid = cast["id"]
    tracks = select("ORBITCHECK_PATH", rank=rank)
    require([int(t["age"]) for t in tracks] == list(range(41)), "Missing age along the orbit")
    require([int(t["tick"]) for t in tracks] == list(range(int(cast["tick"]), int(cast["tick"])+41)), "Discontinuous orbit clock")
    enemies = select("ORBITCHECK_TARGET", rank=rank)
    roles = {"east","north","outer"} if rank==1 else {"left1","right1","left2","right2","outer"}
    require(len(enemies)==len(roles) and {e["role"] for e in enemies}==roles, "Wrong field layout")
    health = {(int(r["age"]),r["target"]):r for r in select("ORBITCHECK_HEALTH",rank=rank)}
    require(len(health)==41*len(enemies), "Missing native target positions or health")
    native_hits = select("DAMAGE_APPLIED", spell=SPELL, cast=cid)
    witnesses = select("ORBIT_HIT", spell=SPELL, id=cid)
    resolved = select("HIT_RESOLVED", spell=SPELL, cast=cid)
    require([r["hitkey"] for r in witnesses]==[r["key"] for r in native_hits]==[r["key"] for r in resolved],
            "Contact and native HP logs differ")
    require(len({h["key"] for h in native_hits})==len(native_hits), "Repeated native damage key")
    hits = {(int(h["age"]),h["target"]):h for h in native_hits}
    prior_positions = {}
    prior_hp = {e["id"]:float(e["hp"]) for e in enemies}
    require(all(hp==8000 for hp in prior_hp.values()), "Unexpected starting health")
    applied = set()
    seen = set()
    angle_before = 0
    radius, inner, width = float(cast["radius"]), float(cast["inner_radius"]), float(cast["half_width"])
    damage = float(cast["damage"])
    require(radius==184 and abs(inner-.25*radius)<.01 and abs(width-.08*radius)<.011, "Wrong radial extent")
    require(abs(damage-(192.0 if rank==1 else 211.2))<.005, "Wrong spell rank or generic build")
    for t in tracks:
        age = int(t["age"])
        angle = float(t["angle"])
        turn = 1 if age<=20 else 2
        require(t["id"]==cid and int(t["lap"])==turn and angle==age*18, "Wrong angular path or turn")
        center=xy(t,"cx","cy")
        require(math.dist(center,xy(t,"owner_x","owner_y"))<.04, "Blade lost its moving owner")
        for e in enemies:
            eid=e["id"]
            observed=health[age,eid]
            raw=xy(observed,"x","y")
            rel=(raw[0]-center[0],raw[1]-center[1])
            before=prior_positions.get(eid,rel)
            if (turn,eid) not in seen and first_contact(before,rel,angle_before,angle,inner,radius,width):
                seen.add((turn,eid))
                require((age,eid) in hits, f"Missing contact rank {rank}, age {age}, target {eid}")
                hit=hits[age,eid]
                key=f"{cast['key']}.l{turn}.t{eid}"
                require(hit["key"]==key and hit["tick"]==t["tick"] and hit["lap"]==str(turn)
                        and hit["source"]=="1" and hit["relation"]=="enemy", "Wrong contact authority")
                require(abs(float(hit["before"])-prior_hp[eid])<.035 and abs(float(hit["amount"])-damage)<.035
                        and abs(float(hit["actual"])-(prior_hp[eid]-damage))<.045, "Damage did not reach native health")
                prior_hp[eid]=float(hit["actual"])
                applied.add(key)
            require(abs(float(observed["hp"])-prior_hp[eid])<.045, "Unexpected change in observed target HP")
            prior_positions[eid]=rel
        angle_before=angle
    require(applied=={h["key"] for h in native_hits}, "Unexplained contacts")
    end=select("ORBIT_END", id=cid, reason="completed")
    require(len(end)==1 and end[0]["tick"]==tracks[-1]["tick"] and int(end[0]["age"])==40, "Unfinished blade")
    outcome={e["role"]:{"id":int(e["id"]),"hp":prior_hp[e["id"]],"hit_turns":[lap for lap in (1,2) if (lap,e["id"]) in seen]} for e in enemies}
    require(outcome["outer"]["hp"]==8000, "Outside control was damaged")
    traveled = math.dist(xy(tracks[0],"cx","cy"),xy(tracks[-1],"cx","cy"))
    if rank==1:
        require(outcome["east"]["hit_turns"]==outcome["north"]["hit_turns"]==[1,2] and traveled<.04, "Static reference changed")
    else:
        require(traveled>150 and sum(bool(e["hit_turns"]) for e in outcome.values())>=2, "Missing mobile contacts")
    return {"rank":rank,"cast":int(cid),"damage":damage,"radius_cm":radius,"owner_displacement_cm":round(traveled,3),
            "ages_observed":len(tracks),"degrees_traversed":angle_before,
            "first_tick":int(tracks[0]["tick"]),"end_tick":int(tracks[-1]["tick"]),
            "native_hp_receipts":len(native_hits),"targets":outcome}


def read_seat(path,room):
    rows = read_native_rows(path,room)
    def select(event,**kw):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in kw.items())]
    end=select("ORBITCHECK_END",failures=0,owners=2)
    require(len(end)==1 and not select("ORBITCHECK_ERROR"),"Native orbit scenario incomplete")
    seat=int(end[0]["client"])
    sessions={r["session"] for r in select("READY",players=2,roster="1,2")}
    require(len(sessions)==1 and all(r["client"]==str(seat) for r in rows),"Wrong session or client")
    cases=select("ORBITCHECK_CASE",**{"pass":1})
    planned={f"expansion_level_{n}" for n in range(2,19)} | {"prepare","start","hud_1","hud_2","complete_1",
        "complete_2","static_target_hp","moving_target_hp","round_cleanup","finished"}
    require(len(cases)==len(planned)==int(end[0]["cases"]) and {r["name"] for r in cases}==planned,"Missing native case")
    for who,tail in ((1,[SPELL,SPELL]),(2,["SP_011","SP_006"])):
        picks=select("CHOICE_APPLIED",player=who)
        require([p["option"] for p in picks]==EARLY+tail and all(p["origin"]=="ui" for p in picks),"Unexpected natural rewards")
        offers=select("CHOICE_OFFER",player=who,kind="level")
        require(len(offers)==17 and all(p["option"] in o["options"].split(",") for p,o in zip(picks,offers)), "Choice missing from reward")
    probes=select("CHOICE_NATIVE_PROBE",source=seat)
    require(len(probes)==17 and all(p["button"]==p["resolved"] and p["touch"]=="0" for p in probes) and select("XP_PICKUP"),"Missing real XP or native card input")
    casts=select("ORBIT_START",spell=SPELL)
    require([c["level"] for c in casts]==["1","2","2"] and all(c["source"]=="1" and c["turns"]=="2" and c["turn_ticks"]=="20" for c in casts),"Wrong cast ownership, lifetime or rank")
    summaries=[reconstruct(select,c,rank) for rank,c in enumerate(casts[:2],1)]
    ended=select("ORBIT_END",id=casts[-1]["id"],reason="round_ended")
    require(len(ended)==1 and 0<int(ended[0]["age"])<40 and len(select("ORBIT_END"))==3,"Live orbit survived round end")
    shots=select("ORBITCHECK_SCREEN",viewer=seat)
    if shots:
        require([s["stage"] for s in shots]==["idle","first_turn","second_turn","ended"] and shots[0]["shown"]==shots[-1]["shown"]=="0","Capture stages or cleanup missing")
        if seat==1:
            require(all(s["shown"]=="1" for s in shots[1:3]),"Holder cannot see the orbit")
    synced={"CHOICE_OFFER","CHOICE_APPLIED","XP_PICKUP","XP_TEAM","ORBIT_START","ORBIT_HIT","ORBIT_END","DAMAGE_APPLIED","HIT_RESOLVED"}
    seq=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in synced
         or (r["event"].startswith("ORBITCHECK_") and r["event"]!="ORBITCHECK_SCREEN")]
    return seat,sessions.pop(),seq,{"cases_per_seat":len(planned),"native_inputs_per_seat":len(probes),"casts":summaries,
                                   "round_end_interrupted_age":int(ended[0]["age"])}


@include_native_input_counts
def verify(room,seats=2):
    room=Path(room)
    paths=sorted(room.glob("lua_player*.log"))
    require(len(paths)==seats==2,"Two native client logs required")
    checks=[read_seat(p,room.name) for p in paths]
    require({c[0] for c in checks}=={1,2} and checks[0][1:]==checks[1][1:],"Clients disagree on session, trajectories, hits or native HP")
    return {"run":room.name,"seats":2,"matching_events":len(checks[0][2]),**checks[0][3]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    print(json.dumps(verify(parser.parse_args().room),ensure_ascii=False,indent=2))

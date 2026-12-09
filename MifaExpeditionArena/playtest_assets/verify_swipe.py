"""Recover both native-facing sweeps from the hit-tested field and each target's observed HP."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts
from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL="SP_021"
COMMON=("UG_006 SP_007 UG_006 SP_003 SP_006 SP_006 UG_006 SP_006 SP_006 SP_007 UG_006 "
        "SP_003 SP_003 SP_003 UG_006 SP_006 SP_007 SP_006 UG_008 SP_007").split()
EXPECTED={"first":1,"first_out":0,"repeat_target":3,"near":5,"radial_in":5,"radial_edge":5,"radial_out":0,
          "right":8,"last":10,"last_out":0,"rear":0}


def angle_delta(a,b):
    return (a-b+180)%360-180


def xy(row,x="x",y="y"):
    return float(row[x]),float(row[y])


def replay(cast,rank,select):
    cid=int(cast["id"])
    tick=int(cast["tick"])
    damage=float(cast["damage"])
    reach,chord=float(cast["reach"]),float(cast["chord"])
    half=math.degrees(math.asin(chord/(2*reach)))
    heading=float(cast["heading"])
    paths=select("SWIPECHECK_PATH",id=cid)
    samples=select("SWIPECHECK_HP",id=cid)
    require(reach==200 and chord==300 and cast["ticks"]=="10" and abs(float(cast["half_angle"])-half)<.0001
            and abs(damage-(207 if rank==1 else 227.7))<.001,"Wrong native swipe configuration")
    require(abs(angle_delta(heading,0 if rank==1 else 180))<.015 and [int(p["age"]) for p in paths]==list(range(11))
            and len(samples)==11*len(EXPECTED),"Incomplete native ticks or opposite headings")
    obs={(int(r["age"]),r["role"]):r for r in samples}
    tids={role:int(obs[0,role]["target"]) for role in EXPECTED}
    require(len(set(tids.values()))==len(EXPECTED),"Actors overlap in the receipt ledger")
    seen={}
    hit_ages={}
    for age,p in enumerate(paths):
        bearing=heading-half+2*half*age/10
        facing=math.degrees(math.atan2(float(p["fy"]),float(p["fx"])))
        require(abs(angle_delta(float(p["angle"]),bearing))<.0001 and int(p["tick"])==tick+age
                and p["state"]==("completed" if age==10 else "active")
                and abs(angle_delta(facing,heading+(0 if age<4 else 180)))<.02,"Wrong native orientation, heading lock or lifetime")
        center=xy(p,"cx","cy")
        require(math.dist(center,xy(cast,"cx","cy"))<.002,"Unexpected fixture caster translation")
        hit_this=[]
        for role,tid in tids.items():
            shot=obs[age,role]
            loc=xy(shot)
            dx,dy=loc[0]-center[0],loc[1]-center[1]
            rho=math.hypot(dx,dy)
            phi=angle_delta(math.degrees(math.atan2(dy,dx)),heading)
            low=-half+2*half*max(0,age-1)/10
            high=-half+2*half*age/10
            # The only moving native target has already been struck before it is repositioned.
            if age and math.dist(loc,xy(obs[age-1,role]))>.005:
                require(role=="repeat_target" and role in seen and age==5,"Unexpected native displacement")
            if rho<=reach+.0001 and low-.00002<=phi<=high+.00002:
                hit_ages.setdefault(role,[]).append(age)
                if role not in seen:
                    hit_this.append(tid)
                    seen[role]=age
            require(int(shot["target"])==tid and int(shot["tick"])==tick+age
                    and abs(float(shot["hp"])-(8000-(damage if role in seen else 0)))<.035,"Native HP disagrees with sector coverage")
        actual=select("SWIPE_HIT",id=cid,age=age)
        require([int(a["target"]) for a in actual]==sorted(hit_this) and int(p["hits"])==len(seen),"Missing, reordered or repeated contacts")
    require({role:seen.get(role,0) for role in EXPECTED}==EXPECTED and hit_ages["repeat_target"]==[3,8],
            "Wrong near-edge ages or missing second crossing of the same target")
    center=xy(cast,"cx","cy")
    radii={r:math.dist(xy(obs[0,r]),center) for r in ("radial_in","radial_edge","radial_out")}
    require(all(abs(radii[r]-d)<.003 for r,d in zip(radii,(199,200,201))),"Missing true radial limit and one-centimeter controls")
    angles={r:angle_delta(math.degrees(math.atan2(float(obs[0,r]["y"])-center[1],float(obs[0,r]["x"])-center[0])),heading)
            for r in ("first","first_out","last","last_out","rear")}
    require(all(abs(angles[r]-v)<.01 for r,v in zip(("first","first_out","last","last_out"),(-47.5,-49.5,47.5,49.5)))
            and abs(angles["rear"])>179.9,"Missing angular and rear controls")
    end=select("SWIPE_END",id=cid,reason="completed",age=10,hits=7)
    events=select("SWIPE_HIT",id=cid)
    native=select("DAMAGE_APPLIED",cast=cid,spell=SPELL)
    resolved=select("HIT_RESOLVED",cast=cid,spell=SPELL)
    require(len(end)==1 and int(end[0]["tick"])==tick+10 and len(native)==len(events)==len(resolved)==7,
            "Incorrect retirement or native receipt count")
    for e,h,r in zip(events,native,resolved):
        key=f"{cast['key']}.t{e['target']}"
        require(e["hitkey"]==h["key"]==r["key"]==key and h["target"]==r["target"]==e["target"]
                and h["source"]==r["source"]==e["source"]=="1" and h["kind"]=="spell" and h["relation"]=="enemy"
                and h["tick"]==r["tick"]==e["tick"]==str(tick+int(e["age"]))
                and abs(float(h["amount"])-damage)<.035 and abs(float(h["before"])-8000)<.035
                and abs(float(h["actual"])-(8000-damage))<.035,"Wrong cast attribution or actual damage")
    return {"rank":rank,"cast":cid,"start_tick":tick,"end_tick":tick+10,"launch_world_degrees":heading,
            "half_arc_degrees":round(half,5),"radius_cm":reach,"damage":damage,"repeat_target_crossing_ages":hit_ages["repeat_target"],
            "targets":{role:{"id":tid,"first_hit_age":seen.get(role),"hp_after":float(obs[10,role]["hp"])} for role,tid in tids.items()}}


def inspect(path,run):
    rows=read_native_rows(path,run)
    def select(event,**fields):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in fields.items())]
    end=select("SWIPECHECK_END",owners=2,failures=0)
    require(len(end)==1 and not select("SWIPECHECK_ERROR"),"Incomplete native swipe room")
    seat=int(end[0]["client"])
    ready=select("READY",players=2,roster="1,2")
    require(len({r["session"] for r in ready})==1 and all(r["client"]==str(seat) for r in rows),"Wrong session")
    cases=select("SWIPECHECK_CASE",**{"pass":1})
    expected={"prepare","start","hud_1","hud_2","native_arc_1","native_arc_2","round_cleanup","finished"}|{f"expansion_level_{n}" for n in range(2,24)}
    require(len(cases)==len(expected)==int(end[0]["cases"]) and {r["name"] for r in cases}==expected,"Missing native cases")
    probes=select("CHOICE_NATIVE_PROBE",source=seat)
    require(len(probes)==22 and all(p["button"]==p["resolved"] and p["touch"]=="0" for p in probes) and select("XP_PICKUP"),"Missing earned choices")
    for pid in (1,2):
        picks=select("CHOICE_APPLIED",player=pid)
        offers=select("CHOICE_OFFER",player=pid,kind="level")
        require([r["option"] for r in picks]==COMMON+([SPELL,SPELL] if pid==1 else ["SP_020","SP_003"])
                and len(offers)==len(picks) and all(p["origin"]=="ui" and p["option"] in o["options"].split(",")
                                                    for p,o in zip(picks,offers)),"Unexpected native build or selection path")
    casts=select("SWIPE_START",spell=SPELL)
    require([(r["source"],r["level"]) for r in casts]==[("1","1"),("1","2"),("1","2")],"Wrong ranks, owners or number of casts")
    trials=[replay(c,i,select) for i,c in enumerate(casts[:2],1)]
    cut=select("SWIPE_END",id=casts[-1]["id"],reason="round_ended",age=2)
    require(len(cut)==1 and len(select("SWIPE_END"))==3 and not any(int(r["tick"])>int(cut[0]["tick"])
            for r in select("DAMAGE_APPLIED",cast=casts[-1]["id"],spell=SPELL)),"Settlement leaked a sweep")
    screens=select("SWIPECHECK_SCREEN",viewer=seat)
    if screens:
        require([(s["stage"],s["shown"]) for s in screens]==[("idle","0"),("leading","1"),("trailing","1"),("ended","0")],
                "Missing local sweep capture")
    keep={"CHOICE_OFFER","CHOICE_APPLIED","XP_TEAM","XP_PICKUP","HIT_RESOLVED","DAMAGE_APPLIED"}
    sync=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in keep or
          r["event"].startswith("SWIPE") and r["event"]!="SWIPECHECK_SCREEN"]
    return seat,ready[0]["session"],sync,{"cases_per_seat":len(cases),"native_inputs_per_seat":len(probes),"trials":trials,"interrupted_age":2}


@include_native_input_counts
def verify(room,seats=2):
    room=Path(room)
    logs=sorted(room.glob("lua_player*.log"))
    require(len(logs)==seats==2,"Expected both original clients")
    clients=[inspect(p,room.name) for p in logs]
    require({r[0] for r in clients}=={1,2} and clients[0][1:]==clients[1][1:],"Peers disagree on sweep, damage or rewards")
    return {"run":room.name,"seats":2,"matching_events":len(clients[0][2]),**clients[0][3]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    print(json.dumps(verify(parser.parse_args().room),indent=2,ensure_ascii=False))

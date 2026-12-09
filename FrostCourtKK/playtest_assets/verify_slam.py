"""Recover continuous wall/target intersections from both native game logs and compare damage with each HP sample."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts
from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL="SP_017"
COMMON=("UG_006 SP_013 UG_006 SP_013 SP_003 SP_006 UG_006 SP_006 SP_006 SP_006 "
        "UG_006 SP_013 SP_013 SP_003 UG_006 SP_006 SP_013 SP_006 UG_008 SP_013").split()
AGES={"positive":1,"negative":1,"width_in":1,"swept":2,"length_in":2,"crossing":2,"late":3,"seam":4,
      "length_out":0,"width_out":0}


def contact(a,b,side,previous_gap,gap,half,width):
    # A continuous line can enter a closed rectangle only at t=0 or on one of its edges.
    x,y=a[0],a[1]-side*previous_gap
    dx,dy=b[0]-x,b[1]-side*gap-y
    times=[0.,1.]
    for pos,speed,r in ((x,dx,half),(y,dy,width)):
        if abs(speed)>1e-9:
            times.extend((edge-pos)/speed for edge in (-r,r))
    for t in sorted(times):
        if -1.e-8<=t<=1+1.e-8 and abs(x+t*dx)<=half+1.e-7 and abs(y+t*dy)<=width+1.e-7:
            return max(0.,min(1.,t))
    return math.inf


def replay(cast,rank,select):
    cid=int(cast["id"])
    tick=int(cast["tick"])
    damage=float(cast["damage"])
    require(float(cast["half_length"])==150 and float(cast["half_width"])==12 and float(cast["gap"])==150
            and float(cast["range"])==650 and cast["ticks"]=="4" and abs(damage-(270 if rank==1 else 297))<.001,
            "Incorrect cast snapshot")
    paths=select("SLAMCHECK_PATH",id=cid)
    health=select("SLAMCHECK_HP",id=cid)
    require(len(health)==50 and [int(r["age"]) for r in paths]==list(range(5)),"Incomplete per-tick field")
    require([float(r["gap"]) for r in paths]==[150,112.5,75,37.5,0]
            and all(int(r["tick"])==tick+i and r["state"]==("closed" if i==4 else "active") for i,r in enumerate(paths)),
            "Walls did not close continuously in four effective ticks")
    observations={(int(r["age"]),r["role"]):r for r in health}
    x,y,dx,dy=map(float,(cast["x"],cast["y"],cast["dx"],cast["dy"]))
    require(abs(math.hypot(dx,dy)-1)<.000002,"Invalid wall direction")
    def local(row):
        u,v=float(row["x"])-x,float(row["y"])-y
        return u*dx+v*dy,-u*dy+v*dx
    require(math.dist(local(observations[0,"seam"]),(0,0))<.015 and cast["target"]==observations[0,"seam"]["target"],
            "Wrong wall center or acquired native unit")
    by_id={}
    for role in AGES:
        tid=int(observations[0,role]["target"])
        require(tid not in by_id and all(int(observations[age,role]["target"])==tid for age in range(5)),"Changed native observer")
        by_id[tid]=role
    require(abs(local(observations[0,"width_in"])[1]-162)<.005 and abs(local(observations[0,"width_out"])[1]-163)<.005
            and abs(local(observations[0,"length_in"])[0]-150)<.005 and abs(local(observations[0,"length_out"])[0]-151)<.005,
            "Missing exact contact limits and one-centimeter outside controls")
    require(local(observations[1,"crossing"])[1]>190 and local(observations[2,"crossing"])[1]<-190,
            "Missing target crossing between two outside samples")
    events=select("SLAM_HIT",id=cid)
    raw=select("DAMAGE_APPLIED",cast=cid,spell=SPELL)
    resolved=select("HIT_RESOLVED",cast=cid,spell=SPELL)
    require(len(events)==len(raw)==len(resolved)==8 and [r["key"] for r in raw]==[r["key"] for r in resolved],
            "Missing or duplicate wall damage")
    expected=[]
    seen={}
    for age in range(5):
        if age:
            before,after=(float(paths[k]["gap"]) for k in (age-1,age))
            this_tick=[]
            for tid,role in by_id.items():
                if role in seen: continue
                a,b=(local(observations[k,role]) for k in (age-1,age))
                t,side=min((contact(a,b,side,before,after,150,12),side) for side in (-1,1))
                if t<math.inf:
                    seen[role]=age
                    this_tick.append((t,tid,side))
            expected.extend((age,t,tid,side) for t,tid,side in sorted(this_tick))
        for role in AGES:
            r=observations[age,role]
            require(int(r["tick"])==tick+age and abs(float(r["hp"])-(8000-(damage if role in seen else 0)))<.035,
                    f"Observed HP diverges for {role} at closure age {age}")
        require(int(paths[age]["hits"])==len(seen),"Wrong cumulative unique hits")
    require({r:seen.get(r,0) for r in AGES}==AGES,"Unexpected per-target first intersection")
    require(len(expected)==len(events),"Wrong number of contacts reconstructed")
    for (age,t,tid,side),e,h in zip(expected,events,raw):
        key=f"{cast['key']}.t{tid}"
        require(abs(float(e["fraction"])-t)<.00005 and int(e["wall"])==side and int(e["age"])==age
                and int(e["target"])==int(h["target"])==tid and e["hitkey"]==h["key"]==key
                and e["tick"]==h["tick"]==str(tick+age) and e["source"]==h["source"]=="1" and h["relation"]=="enemy"
                and abs(float(h["before"])-8000)<.03 and abs(float(h["amount"])-damage)<.03
                and abs(float(h["actual"])-(8000-damage))<.035,"Wall side, sub-tick time or native receipt mismatch")
    end=select("SLAM_END",id=cid,reason="closed",age=4,hits=8)
    require(len(end)==1 and int(end[0]["tick"])==tick+4,"Pair did not retire after the final meeting")
    return {"rank":rank,"cast":cid,"start_tick":tick,"end_tick":tick+4,"damage":damage,
            "half_separation_cm":[float(p["gap"]) for p in paths],
            "first_contacts":[{"role":by_id[tid],"target":tid,"age":age,"tick":tick+age,"wall":side,
                               "tick_fraction":round(t,5),"hp_after":8000-damage} for age,t,tid,side in expected],
            "excluded":{r:float(observations[4,r]["hp"]) for r in ("length_out","width_out")}}


def inspect(path,run):
    rows=read_native_rows(path,run)
    def select(event,**fields):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in fields.items())]
    end=select("SLAMCHECK_END",owners=2,failures=0)
    require(len(end)==1 and not select("SLAMCHECK_ERROR"),"Incomplete native slam trial")
    seat=int(end[0]["client"])
    ready=select("READY",players=2,roster="1,2")
    require(len({r["session"] for r in ready})==1 and all(r["client"]==str(seat) for r in rows),"Wrong session")
    cases=select("SLAMCHECK_CASE",**{"pass":1})
    expected={"prepare","start","hud_1","hud_2","closed_1","closed_2","round_cleanup","finished"}|{f"expansion_level_{n}" for n in range(2,24)}
    require(len(cases)==len(expected)==int(end[0]["cases"]) and {r["name"] for r in cases}==expected,"Missing native cases")
    clicks=select("CHOICE_NATIVE_PROBE",source=seat)
    require(len(clicks)==22 and all(r["button"]==r["resolved"] and r["touch"]=="0" for r in clicks) and select("XP_PICKUP"),
            "Invalid natural card inputs")
    for owner in (1,2):
        chosen=select("CHOICE_APPLIED",player=owner)
        offered=select("CHOICE_OFFER",player=owner,kind="level")
        require([r["option"] for r in chosen]==COMMON+([SPELL,SPELL] if owner==1 else ["SP_016","SP_003"])
                and len(offered)==len(chosen) and all(r["origin"]=="ui" and r["option"] in o["options"].split(",") for r,o in zip(chosen,offered)),
                "Wrong per-seat build or card source")
    casts=select("SLAM_START",spell=SPELL)
    require([(r["source"],r["level"]) for r in casts]==[("1","1"),("1","2"),("1","2")],"Wrong owners, rank or casts")
    trials=[replay(c,rank,select) for rank,c in enumerate(casts[:2],1)]
    cut=select("SLAM_END",id=casts[2]["id"],reason="round_ended")
    require(len(cut)==1 and int(cut[0]["age"])==1 and len(select("SLAM_END"))==3
            and not any(int(r["tick"])>int(cut[0]["tick"]) for r in select("DAMAGE_APPLIED",cast=casts[2]["id"],spell=SPELL)),
            "Settlement left active wall damage")
    screens=select("SLAMCHECK_SCREEN",viewer=seat)
    if screens:
        require([(s["stage"],s["shown"]) for s in screens]==[("idle","0"),("opened","2"),("closing","2"),("ended","0")],
                "Missing projected walls in local client")
    base={"CHOICE_OFFER","CHOICE_APPLIED","XP_TEAM","XP_PICKUP","HIT_RESOLVED","DAMAGE_APPLIED"}
    sync=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in base or
          r["event"].startswith("SLAM") and r["event"] not in ("SLAMCHECK_VIEW","SLAMCHECK_SCREEN")]
    return seat,ready[0]["session"],sync,{"cases_per_seat":len(cases),"native_inputs_per_seat":len(clicks),
                                         "trials":trials,"interrupted_age":int(cut[0]["age"])}


@include_native_input_counts
def verify(room,seats=2):
    room=Path(room)
    logs=sorted(room.glob("lua_player*.log"))
    require(len(logs)==seats==2,"Expected both native logs")
    clients=[inspect(p,room.name) for p in logs]
    require({c[0] for c in clients}=={1,2} and clients[0][1:]==clients[1][1:],"Clients disagree on native contact, flight or rewards")
    return {"run":room.name,"seats":2,"matching_events":len(clients[0][2]),**clients[0][3]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    print(json.dumps(verify(parser.parse_args().room),indent=2,ensure_ascii=False))

"""Rebuild the locked three-site formation and each native HP change independently for both clients."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts
from verify_piercing import read_expansion_rows as read_native_rows,require

SPELL="SP_024"
COMMON=("UG_006 SP_006 UG_006 SP_003 SP_006 SP_006 UG_006 SP_006 SP_007 SP_007 UG_006 "
        "SP_003 SP_003 SP_003 UG_006 SP_006 SP_007 SP_006 UG_008 SP_007").split()
DUE=(4,9,14)
EXPECTED={"anchor":[1],"a_b":[1,2],"a_c":[1,3],"all":[1,2,3],"b_c":[2,3],"b_only":[2],
          "c_only":[3],"b_edge":[2],"b_out":[],"outside":[],"enter":[3],"leave":[]}


def xy(r,x="x",y="y"):
    return float(r[x]),float(r[y])


def replay(cast,rank,select):
    cid,tick=int(cast["id"]),int(cast["tick"])
    damage=float(cast["damage"])
    require(abs(damage-(72 if rank==1 else 79.2))<.001 and float(cast["radius"])==100 and float(cast["range"])==700,
            "Wrong launch snapshot")
    frames=select("TREMORCHECK_STEP",id=cid)
    history=select("TREMORCHECK_HP",id=cid)
    require([int(f["age"]) for f in frames]==list(range(17)) and len(history)==17*len(EXPECTED),"Missing independent native samples")
    hp_rows={(int(r["age"]),r["role"]):r for r in history}
    ids={role:int(hp_rows[0,role]["target"]) for role in EXPECTED}
    by_id={v:k for k,v in ids.items()}
    source=xy(frames[0],"hx","hy")
    origin=xy(hp_rows[0,"anchor"])
    require(len(by_id)==len(EXPECTED) and ids["anchor"]==int(cast["target"]) and math.dist(xy(cast),origin)<.005
            and min(EXPECTED,key=lambda k:math.dist(xy(hp_rows[0,k]),source))=="anchor","Incorrect nearest quarry or fixed origin")
    distance=math.dist(source,origin)
    dx,dy=(v-u for v,u in zip(origin,source))
    dx,dy=dx/distance,dy/distance
    require(math.dist((dx,dy),xy(cast,"dx","dy"))<.00001 and abs(dx-(1 if rank==1 else -1))<.00001,"Incorrect formation heading")
    centers=[(origin[0]+along*dx-side*dy,origin[1]+along*dy+side*dx) for along,side in ((0,0),(110,-70),(110,70))]
    sites=select("TREMOR_SITE",id=cid)
    pulses=select("TREMOR_PULSE",id=cid)
    require(len(sites)==len(pulses)==3,"Missing scheduled or actual quake")
    for ordinal,(site,pulse,center,due) in enumerate(zip(sites,pulses,centers,DUE),1):
        require(int(site["quake"])==int(pulse["quake"])==ordinal and int(site["due"])==int(pulse["age"])==due
                and int(pulse["tick"])==tick+due and int(site["tick"])==tick
                and math.dist(center,xy(site))<.005 and math.dist(center,xy(pulse))<.005,"Wrong impact position, order, age or offset")
    require(abs(math.dist(xy(hp_rows[0,"b_edge"]),centers[1])-100)<.005
            and abs(math.dist(xy(hp_rows[0,"b_out"]),centers[1])-101)<.005,"Missing exact radius and one-centimeter negative control")
    per_role={r:[] for r in EXPECTED}
    hp={r:8000. for r in EXPECTED}
    predicted=[]
    for age,frame in enumerate(frames):
        require(int(frame["tick"])==tick+age and int(frame["pulses"])==sum(t<=age for t in DUE)
                and frame["state"]==("completed" if age==16 else "active"),"Wrong number of impacts or lifetime")
        if age in DUE:
            q=DUE.index(age)+1
            for tid,role in sorted(by_id.items()):
                if math.dist(xy(hp_rows[age,role]),centers[q-1])<=100.0001:
                    predicted.append((age,q,tid,hp[role],hp[role]-damage))
                    hp[role]-=damage
                    per_role[role].append(q)
        for role,tid in ids.items():
            r=hp_rows[age,role]
            require(int(r["target"])==tid and int(r["tick"])==tick+age and abs(float(r["hp"])-hp[role])<.05,
                    f"Native HP differs from the per-site prediction for {role} at age {age}")
        require(int(frame["hits"])==len(predicted),"Missing cumulative contacts")
    require(per_role==EXPECTED and len(predicted)==14,"Unexpected assignment of overlap, edge or moving targets")
    moving={}
    for role,q in (("enter",3),("leave",2)):
        track=[hp_rows[i,role] for i in range(17)]
        at=track[DUE[q-1]]
        before=math.dist(xy(track[0]),centers[q-1])
        during=math.dist(xy(at),centers[q-1])
        step_lengths=[math.dist(xy(a),xy(b)) for a,b in zip(track,track[1:])]
        require(sum(n>.05 for n in step_lengths)>=3 and sum(step_lengths)>65 and any(s["moving"]=="1" for s in track),
                "Missing multi-frame native walking")
        require(before>100 and during<100 if role=="enter" else before<100 and during>100,"Walking did not reverse inclusion")
        moving[role]={"quake":q,"initial_distance_cm":round(before,3),"impact_distance_cm":round(during,3),
                      "walked_cm":round(sum(step_lengths),3)}
    raw=select("DAMAGE_APPLIED",spell=SPELL,cast=cid)
    hits=select("TREMOR_HIT",id=cid)
    receipts=select("HIT_RESOLVED",spell=SPELL,cast=cid)
    require(len(raw)==len(hits)==len(receipts)==len(predicted),"Missing/surplus native damage receipts")
    for (age,q,tid,before,after),h,e,r in zip(predicted,raw,hits,receipts):
        key=f"{cast['key']}.q{q}.t{tid}"
        require(h["key"]==e["hitkey"]==r["key"]==key and h["source"]==e["source"]==r["source"]=="1"
                and h["target"]==e["target"]==r["target"]==str(tid) and h["relation"]=="enemy" and int(e["quake"])==q
                and h["tick"]==e["tick"]==r["tick"]==str(tick+age) and e["age"]==h["age"]==str(age)
                and abs(float(h["before"])-before)<.05 and abs(float(h["actual"])-after)<.05
                and abs(float(h["amount"])-damage)<.04,"Bad cast/site receipt, attribution or native HP delta")
    end=select("TREMOR_END",id=cid,reason="completed",age=16,pulses=3,hits=14)
    require(len(end)==1 and int(end[0]["tick"])==tick+16,"Final shock persisted")
    return {"cast":cid,"rank":rank,"start_tick":tick,"end_tick":tick+16,"damage_per_quake":damage,
            "quakes":[{"index":q,"tick":tick+d,"age":d,"center_cm":[round(v,3) for v in c],"contacts":sum(q in v for v in per_role.values())}
                      for q,(c,d) in enumerate(zip(centers,DUE),1)],
            "targets":{role:{"id":tid,"quakes":per_role[role],"hp_after":round(hp[role],2)} for role,tid in ids.items()},"native_walk":moving}


def inspect(path,run):
    rows=read_native_rows(path,run)
    def select(event,**fields):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in fields.items())]
    end=select("TREMORCHECK_END",owners=2,failures=0)
    require(len(end)==1 and not select("TREMORCHECK_ERROR"),"Incomplete native tremor room")
    seat=int(end[0]["client"])
    ready=select("READY",players=2,roster="1,2")
    require(len({r["session"] for r in ready})==1 and all(r["client"]==str(seat) for r in rows),"Wrong client pair")
    cases=select("TREMORCHECK_CASE",**{"pass":1})
    expected={"prepare","start","hud_1","hud_2","three_quakes_1","three_quakes_2","round_cleanup","finished"}|{f"expansion_level_{n}" for n in range(2,24)}
    require(len(cases)==len(expected)==int(end[0]["cases"]) and {r["name"] for r in cases}==expected,"Missing native cases")
    probes=select("CHOICE_NATIVE_PROBE",source=seat)
    require(len(probes)==22 and all(r["button"]==r["resolved"] and r["touch"]=="0" for r in probes) and select("XP_PICKUP"),"Missing inputs")
    for pid in (1,2):
        picks=select("CHOICE_APPLIED",player=pid)
        offers=select("CHOICE_OFFER",player=pid,kind="level")
        require([r["option"] for r in picks]==COMMON+([SPELL,SPELL] if pid==1 else ["SP_023","SP_003"])
                and len(picks)==len(offers) and all(p["origin"]=="ui" and p["option"] in o["options"].split(",") for p,o in zip(picks,offers)),
                "Wrong ranked build or reward provenance")
    casts=select("TREMOR_START",spell=SPELL)
    require([(r["source"],r["level"]) for r in casts]==[("1","1"),("1","2"),("1","2")],"Wrong ranks or owners")
    trials=[replay(c,rank,select) for rank,c in enumerate(casts[:2],1)]
    cut=select("TREMOR_END",id=casts[2]["id"],reason="round_ended",age=6,pulses=1)
    require(len(cut)==1 and len(select("TREMOR_PULSE",id=casts[2]["id"]))==1 and len(select("TREMOR_END"))==3
            and not any(int(r["tick"])>int(cut[0]["tick"]) for r in select("DAMAGE_APPLIED",cast=casts[2]["id"],spell=SPELL)),
            "Interrupted shocks kept firing")
    screens=select("TREMORCHECK_SCREEN",viewer=seat)
    if screens:
        require([(r["stage"],r["shown"]) for r in screens]==[("idle","0"),("quake1","1"),("quake2","1"),("quake3","1"),("ended","0")]
                and [(r["phase"],int(r["quake"]),int(r["age"])) for r in screens[1:4]]==[("impact",q,t) for q,t in enumerate(DUE,1)],
                "Missing local shock stages")
    keep={"CHOICE_OFFER","CHOICE_APPLIED","XP_TEAM","XP_PICKUP","HIT_RESOLVED","DAMAGE_APPLIED"}
    sync=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in keep or
          r["event"].startswith("TREMOR") and r["event"]!="TREMORCHECK_SCREEN"]
    return seat,ready[0]["session"],sync,{"cases_per_seat":len(cases),"native_inputs_per_seat":len(probes),"trials":trials,"interrupted_age":6}


@include_native_input_counts
def verify(room,seats=2):
    room=Path(room)
    logs=sorted(room.glob("lua_player*.log"))
    require(len(logs)==seats==2,"Expected both native clients")
    clients=[inspect(p,room.name) for p in logs]
    require({c[0] for c in clients}=={1,2} and clients[0][1:]==clients[1][1:],"Peers differ in geometry, walk, HP or rewards")
    return {"run":room.name,"seats":2,"matching_events":len(clients[0][2]),**clients[0][3]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    print(json.dumps(verify(parser.parse_args().room),indent=2,ensure_ascii=False))

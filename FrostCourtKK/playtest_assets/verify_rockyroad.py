"""Independently replay the road from consecutive native holder positions, and compare each HP sample."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts
from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL = "SP_015"
ROLES = ("first","second","gap","far")


def xy(row, x="x", y="y"):
    return float(row[x]),float(row[y])


def distance(p,a,b):
    vx,vy=b[0]-a[0],b[1]-a[1]
    t=max(0,min(1,((p[0]-a[0])*vx+(p[1]-a[1])*vy)/(vx*vx+vy*vy)))
    return math.hypot(p[0]-a[0]-t*vx,p[1]-a[1]-t*vy)


def replay(at, cast, phase):
    samples=at("ROCKYROADCHECK_SAMPLE",phase=phase,cast=cast["id"])
    targets={r["role"]:r for r in at("ROCKYROADCHECK_TARGET",phase=phase)}
    require([int(s["age"]) for s in samples]==list(range(55)) and set(targets)==set(ROLES),"Missing native samples")
    require(int(cast["level"])==(1 if phase=="base" else 2) and
            (int(cast["write"]),int(cast["lifetime"]),int(cast["period"]))==(26,54,6)
            and abs(float(cast["radius"])-55)<.001 and abs(float(cast["damage"])-(72 if phase=="base" else 79.2))<.001,
            "Different road build")
    hp={k:8000.0 for k in ROLES}
    hits={k:[] for k in ROLES}
    placed=at("ROCKYROADCHECK_PLACE",phase=phase,age=27)
    require(len(placed)==1,"Missing native placement at the frozen path")
    coords={k:xy(r) for k,r in targets.items()}
    segments=[];length=0
    for age,s in enumerate(samples):
        owner=xy(s)
        if age==0:
            require(math.dist(xy(cast),owner)<.01,"Start point differs from holder")
        elif age<=26:
            last=xy(samples[age-1]);travel=math.dist(owner,last)
            nodes=at("ROAD_NODE",id=cast["id"],age=age)
            expected=.011<travel<=120
            require(len(nodes)==int(expected),"Native step count differs")
            if expected:
                require(math.dist(last,xy(nodes[0],"ax","ay"))<.006 and math.dist(owner,xy(nodes[0],"bx","by"))<.006,
                        "Rock segment diverges from actual movement")
                segments.append((last,owner));length+=travel
        if age==28:
            coords.update(second=xy(placed[0],"sx","sy"),gap=xy(placed[0],"gx","gy"))
            require(math.dist(coords["second"],segments[-1][1])<.05,"Late target missed the measured endpoint")
        for k in ROLES:
            p=coords[k];in_path=any(distance(p,a,b)<=55 for a,b in segments)
            if age>0 and age<54 and age%6==0 and in_path:
                tid=targets[k]["target"];key=f'{cast["key"]}.a{age}.t{tid}'
                direct=at("DAMAGE_APPLIED",spell=SPELL,key=key,source=1,target=tid,relation="enemy")
                receipt=at("ROAD_HIT",hitkey=key)
                require(len(direct)==len(receipt)==1 and direct[0]["tick"]==s["tick"] and
                        abs(float(direct[0]["before"])-hp[k])<.025,"Missing or duplicate direct hit")
                hp[k]-=float(cast["damage"])
                require(abs(float(direct[0]["actual"])-hp[k])<.025,"Native direct-hit amount differs")
                hits[k].append(age)
            require(abs(float(s[k])-hp[k])<.025,"Incorrect sampled HP for "+k)
        require(s["p1"]==samples[0]["p1"] and s["p2"]==samples[0]["p2"],"Friendly HP changed")
    ended=at("ROAD_END",id=cast["id"])
    total=sum(map(len,hits.values()))
    require(len(ended)==1 and ended[0]["reason"]=="expired" and int(ended[0]["age"])==54 and
            int(ended[0]["hits"])==total==len(at("DAMAGE_APPLIED",cast=cast["id"],spell=SPELL)) and
            int(ended[0]["nodes"])==len(segments)==len(at("ROAD_NODE",id=cast["id"])) and
            abs(float(ended[0]["length"])-length)<.04,"Wrong expiry, direct-hit total or length")
    require(hits["first"] and hits["second"] and not hits["gap"] and not hits["far"]
            and all(any(i>26 for i in hits[k]) for k in ("first","second")),"No linger damage or invalid targets")
    if phase=="base":
        require(not any(int(r["age"])<=6 for r in at("ROAD_NODE",id=cast["id"])),"Standing created a segment")
    else:
        require(length>230 and math.dist(xy(samples[26]),xy(samples[54]))>48,"Native holder did not leave the completed road")
        gap=coords["gap"]
        require(distance(gap,segments[0][0],segments[-1][1])<55 and min(distance(gap,a,b) for a,b in segments)>55,
                "Off-trail target did not distinguish the turn from a straight chord")
    return dict(level=int(cast["level"]),damage=float(cast["damage"]),nodes=len(segments),length_cm=round(length,3),
                gap_to_road_cm=round(min(distance(coords["gap"],a,b) for a,b in segments),3),
                gap_to_chord_cm=round(distance(coords["gap"],segments[0][0],segments[-1][1]),3),
                start_xy=segments[0][0],end_xy=segments[-1][1],owner_final_xy=xy(samples[-1]),post_write_distance_cm=round(
                    math.dist(segments[-1][1],xy(samples[-1])),3),hits=hits,final_hp={k:round(v,2) for k,v in hp.items()})


def read_client(path,run):
    rows=read_native_rows(path,run)
    def at(ev,**terms):
        return [r for r in rows if r["event"]==ev and all(r.get(k)==str(v) for k,v in terms.items())]
    finish=at("ROCKYROADCHECK_END",owners=2,failures=0)
    require(len(finish)==1 and not at("ROCKYROADCHECK_ERROR"),"Incomplete game")
    seat=int(finish[0]["client"])
    sessions={r["session"] for r in at("READY",players=2,roster="1,2")}
    require(len(sessions)==1 and {int(r["client"]) for r in rows}=={seat},"Different rooms or clients")
    expected={"prepare","start","earned","upgrade","other_seat_has_no_road","settlement_cleanup","view_released"}
    expected|={f"expansion_level_{i}" for i in range(2,24)}
    expected|={f"{phase}_{case}" for phase in ("base","turn") for case in ("targets","expiry","expired_health")}
    cases=at("ROCKYROADCHECK_CASE",**{"pass":1})
    require(len(expected)==len(cases)==int(finish[0]["cases"]) and {r["name"] for r in cases}==expected,"Missing case")
    for player in (1,2):
        applies=at("CHOICE_APPLIED",player=player)
        offers=at("CHOICE_OFFER",player=player,kind="level")
        selected=[r["option"] for r in applies]
        require(len(applies)==len(offers)==22 and selected.count("UG_006")==5 and
                selected[-2:]==([SPELL,SPELL] if player==1 else ["SP_009","SP_007"]) and
                all(a["origin"]=="ui" and a["option"] in o["options"].split(",") for a,o in zip(applies,offers)),
                "Inaccurate earned level choices")
    clicks=at("CHOICE_NATIVE_PROBE",source=seat)
    require(len(clicks)==22 and all(r["resolved"]==r["button"] and r["touch"]=="0" for r in clicks),"Missing native button input")
    casts=at("ROAD_START",spell=SPELL)
    require(len(casts)==3 and all(c["source"]=="1" for c in casts),"Wrong cast count or unauthorized caster")
    phases={k:replay(at,c,k) for k,c in zip(("base","turn"),casts)}
    terminal=at("ROAD_END",id=casts[2]["id"],reason="round_ended")
    require(len(terminal)==1 and 0<int(terminal[0]["age"])<6 and int(terminal[0]["nodes"])>0 and
            not at("DAMAGE_APPLIED",spell=SPELL,cast=casts[2]["id"]),"Settlement left a damaging road")
    screens=at("ROCKYROADCHECK_SCREEN",viewer=seat)
    if screens:
        require([s["stage"] for s in screens]==["idle","trail","linger","ended"] and
                [s["shown"] for s in screens]==["0","1","1","0"],"Missing road stage")
    shared={"CHOICE_OFFER","CHOICE_APPLIED","XP_TEAM","XP_PICKUP","ROAD_START","ROAD_NODE","ROAD_END","ROAD_HIT",
            "DAMAGE_APPLIED","HIT_RESOLVED","UNIT_DIED"}
    seq=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows
         if r["event"] in shared or (r["event"].startswith("ROCKYROADCHECK_") and r["event"]!="ROCKYROADCHECK_SCREEN")]
    return seat,sessions.pop(),seq,dict(cases_per_seat=len(cases),native_inputs_per_seat=len(clicks),
           phases=phases,interrupted_age=int(terminal[0]["age"]))


@include_native_input_counts
def verify(room,seats=2):
    room=Path(room)
    logs=sorted(room.glob("lua_player*.log"))
    require(len(logs)==seats==2,"Two client logs are required")
    a,b=[read_client(p,room.name) for p in logs]
    require({a[0],b[0]}=={1,2} and a[1:]==b[1:],"Client paths, choices or damage disagree")
    return dict(run=room.name,seats=seats,matching_events=len(a[2]),**a[3])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("room",type=Path)
    print(json.dumps(verify(p.parse_args().room),ensure_ascii=False,indent=2))

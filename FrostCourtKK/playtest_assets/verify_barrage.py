"""Independently derive all nine world positions and compare the native health of each probe every tick."""
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts
import argparse
import json
import math
from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL="SP_019"
ROLES=("aim","overlap","middle","last","gap","outside","switch")
DUE=(6,10,14)


def xy(r,x="x",y="y"):
    return float(r[x]),float(r[y])


def replay(at,cast,phase):
    rank=1 if phase=="east" else 2
    heading=(1,0) if rank==1 else (0,1)
    damage=120 if rank==1 else 132
    samples=at("BARRAGECHECK_SAMPLE",phase=phase,cast=cast["id"])
    require(len(samples)==19*len(ROLES),"Missing native HP in "+phase)
    samples={(int(r["age"]),r["role"]):r for r in samples}
    require(len(samples)==19*len(ROLES),"Duplicate native HP in "+phase)
    tracks=at("BARRAGECHECK_TRACK",phase=phase,cast=cast["id"])
    require([int(t["age"]) for t in tracks]==list(range(19)),"Missing launch/fall samples")
    origin=xy(tracks[0],"hx","hy")
    candidates=[samples[0,r] for r in ROLES]
    nearest=min(candidates,key=lambda r:(math.dist(origin,xy(r)),int(r["target"])))
    center=xy(nearest)
    dx,dy=center[0]-origin[0],center[1]-origin[1];n=math.hypot(dx,dy);dx,dy=dx/n,dy/n
    require(math.dist((dx,dy),heading)<.001 and math.dist(xy(cast,"dx","dy"),heading)<.001
            and math.dist(xy(cast,"tx","ty"),center)<.005 and nearest["target"]==cast["target"]
            and cast["level"]==str(rank) and abs(float(cast["damage"])-damage)<.01
            and float(cast["range"])==1500 and float(cast["radius"])==50,"Direction, level, damage or aim differs")
    plan=[[(center[0]+dx*i*120-dy*l*90,center[1]+dy*i*120+dx*l*90) for l in (-1,0,1)] for i in range(3)]
    lands=at("BARRAGE_LAND",id=cast["id"])
    require(len(lands)==9,"Not exactly three rows of three impacts")
    for r,p in zip(lands,[p for group in plan for p in group]):
        row=int(r["row"]);lane=int(r["lane"])
        require(DUE[row-1]==int(r["age"]) and int(r["tick"])==int(tracks[DUE[row-1]]["tick"])
                and math.dist(p,xy(r))<.009 and math.dist(plan[row-1][lane-1],p)<.009,"Wrong landing location or tick")
    hp={k:8000.0 for k in ROLES};receipts={k:[] for k in ROLES}
    for age,track in enumerate(tracks):
        heights=[7+23*max(0,min(6,due-age)) for due in DUE]
        require([float(track[f"z{i+1}"]) for i in range(3)]==heights,"Wrong row descent height")
        for role in ROLES:
            r=samples[age,role];p=xy(r)
            require(r["tick"]==track["tick"] and r["target"]==samples[0,role]["target"],"Mixed actor or clock")
            intersects=[]
            if age in DUE:
                row=DUE.index(age)
                intersects=[l for l,q in enumerate(plan[row],1) if math.dist(p,q)<=50]
                if role=="overlap" and row==0:require(len(intersects)==2,"Same-row overlap control missing")
            if intersects:
                key=f'{cast["key"]}.r{row+1}.t{r["target"]}'
                direct=at("DAMAGE_APPLIED",key=key,spell=SPELL,source=1,target=r["target"],relation="enemy")
                hit=at("BARRAGE_HIT",hitkey=key,target=r["target"],row=row+1)
                require(len(direct)==len(hit)==1 and hit[0]["tick"]==direct[0]["tick"]==track["tick"]
                        and int(hit[0]["lane"])==intersects[0] and abs(float(direct[0]["before"])-hp[role])<.024,
                        "Hit order, lane, or direct HP mismatch")
                hp[role]-=damage;receipts[role].append(age)
                require(abs(float(direct[0]["actual"])-hp[role])<.025,"Incorrect damage per hit")
            require(abs(float(r["hp"])-hp[role])<.025,"Unexplained life change for "+role)
    expected={"aim":[6] if rank==1 else [],"overlap":[6],"middle":[10],"last":[14],"gap":[],"outside":[],
              "switch":[] if rank==1 else [10,14]}
    require(receipts==expected,"Scenario did not cover expected phased contacts")
    if rank==2:
        require(math.dist(origin,xy(tracks[-1],"hx","hy"))>40 and math.dist(xy(samples[3,"aim"]),center)>70,
                "Formation was not tested after source and aim moved")
    total=sum(map(len,receipts.values()))
    end=at("BARRAGE_END",id=cast["id"],reason="expired",age=18,rows=3,hits=total)
    require(len(end)==1 and len(at("DAMAGE_APPLIED",spell=SPELL,cast=cast["id"]))==total,"Incorrect full expiry or receipt total")
    return dict(level=rank,damage=damage,heading=heading,start_tick=int(cast["tick"]),landing_ticks=[int(tracks[a]["tick"]) for a in DUE],
                rows_xy=plan,hits=receipts,final_hp=hp,source_moved_cm=round(math.dist(origin,xy(tracks[-1],"hx","hy")),3))


def read_client(path,run):
    rows=read_native_rows(path,run)
    def at(event,**filters):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in filters.items())]
    done=at("BARRAGECHECK_END",owners=2,failures=0)
    require(len(done)==1 and not at("BARRAGECHECK_ERROR"),"Incomplete native game")
    seat=int(done[0]["client"]);sessions={r["session"] for r in at("READY",players=2,roster="1,2")}
    require(len(sessions)==1 and {int(r["client"]) for r in rows}=={seat},"Different sessions")
    expected={"prepare","start","earned","upgraded","ownership","interrupt_remaining_rows","view_released"}
    expected|={f"expansion_level_{i}" for i in range(2,24)}
    expected|={f"{phase}_{s}" for phase in ("east","north") for s in ("rows","life","released")}
    cases=at("BARRAGECHECK_CASE",**{"pass":1})
    require(len(cases)==len(expected)==int(done[0]["cases"]) and {c["name"] for c in cases}==expected,"Missing case")
    for player in (1,2):
        choices=at("CHOICE_APPLIED",player=player);offers=at("CHOICE_OFFER",player=player,kind="level")
        picks=[c["option"] for c in choices]
        require(len(choices)==len(offers)==22 and picks.count("UG_006")==5 and picks.count("SP_013")>=1
                and picks[-2:]==([SPELL,SPELL] if player==1 else ["SP_016","SP_003"])
                and all(c["origin"]=="ui" and c["option"] in o["options"].split(",") for c,o in zip(choices,offers)),
                "Wrong native choices or holder")
    clicks=at("CHOICE_NATIVE_PROBE",source=seat)
    require(len(clicks)==22 and all(c["resolved"]==c["button"] and c["touch"]=="0" for c in clicks),"Missing button input")
    casts=at("BARRAGE_START",spell=SPELL)
    require(len(casts)==3 and all(c["source"]=="1" for c in casts),"Missing formation or caster")
    trials={p:replay(at,c,p) for c,p in zip(casts,("east","north"))}
    interrupted=casts[2]["id"]
    require(len(at("BARRAGE_END",id=interrupted,reason="round_ended",rows=1,age=7,hits=1))==1
            and len(at("BARRAGE_LAND",id=interrupted))==3 and len(at("DAMAGE_APPLIED",spell=SPELL,cast=interrupted))==1,
            "Pending rows survived settlement")
    final=at("BARRAGECHECK_CASE",name="interrupt_remaining_rows")[0]
    require(float(final["hp_before_settlement"])==7868 and final["hits_after_settlement"]=="1"
            and at("ACTOR_REMOVED",target=final["target"],reason="round_ended"),"Wrong last live HP or target teardown")
    screens=at("BARRAGECHECK_SCREEN",viewer=seat)
    if screens:require([r["stage"] for r in screens]==["idle","first","last","ended"] and
            [r["shown"] for r in screens]==["0","1","1","0"],"Visual stages missing")
    kinds={"CHOICE_OFFER","CHOICE_APPLIED","XP_TEAM","XP_PICKUP","BARRAGE_START","BARRAGE_END","BARRAGE_HIT",
           "BARRAGE_LAND","DAMAGE_APPLIED","HIT_RESOLVED","UNIT_DIED"}
    seq=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in kinds or
         (r["event"].startswith("BARRAGECHECK_") and r["event"]!="BARRAGECHECK_SCREEN")]
    return seat,sessions.pop(),seq,dict(cases_per_seat=len(cases),native_inputs_per_seat=len(clicks),phases=trials,interrupted_age=7)


@include_native_input_counts
def verify(room,seats=2):
    room=Path(room);logs=sorted(room.glob("lua_player*.log"))
    require(len(logs)==seats==2,"Expected two native clients")
    a,b=[read_client(p,room.name) for p in logs]
    require({a[0],b[0]}=={1,2} and a[1:]==b[1:],"Clients disagree on arrays, targets or life")
    return dict(run=room.name,seats=2,matching_events=len(a[2]),**a[3])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("room",type=Path)
    print(json.dumps(verify(p.parse_args().room),ensure_ascii=False,indent=2))

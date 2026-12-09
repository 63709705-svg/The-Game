"""Independently compute each stationary plant's attack clock and nearest eligible enemy from native samples."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts
from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL="SP_022"
ROLES=("near","peer","edge","outside")


def xy(row,x="x",y="y"):
    return float(row[x]),float(row[y])


def read_seat(path,run):
    rows=read_native_rows(path,run)
    def at(ev,**fields):
        return [r for r in rows if r["event"]==ev and all(r.get(k)==str(v) for k,v in fields.items())]
    done=at("VINECHECK_END",owners=2,failures=0)
    require(len(done)==1 and not at("VINECHECK_ERROR"),"Incomplete plant room")
    seat=int(done[0]["client"]);sessions={r["session"] for r in at("READY",players=2,roster="1,2")}
    require(len(sessions)==1 and {int(r["client"]) for r in rows}=={seat},"Wrong room or viewer")
    expected={"prepare","start","both_earned","ranks","stable_roots","ranked_attacks","expiration","holder_removed","settlement","view_released"}
    expected|={f"expansion_level_{lv}" for lv in range(2,24)}
    cases=at("VINECHECK_CASE",**{"pass":1})
    require(len(cases)==int(done[0]["cases"])==len(expected) and {r["name"] for r in cases}==expected,"Missing case")
    for s in (1,2):
        choices=at("CHOICE_APPLIED",player=s);offers=at("CHOICE_OFFER",player=s,kind="level")
        picks=[r["option"] for r in choices]
        require(len(choices)==len(offers)==22 and picks.count("UG_006")==5 and picks[-2:]==[SPELL,SPELL if s==1 else "SP_003"]
                and all(c["origin"]=="ui" and c["option"] in o["options"].split(",") for c,o in zip(choices,offers)),
                "Bad native acquisition or upgrade")
    clicks=at("CHOICE_NATIVE_PROBE",source=seat)
    require(len(clicks)==22 and all(r["resolved"]==r["button"] and r["touch"]=="0" for r in clicks),"Native clicks missing")
    starts=at("VINE_START",spell=SPELL)
    require([(r["source"],r["level"]) for r in starts]==[("1","2"),("2","1")]*2,"Unexpected plant sequence")
    for r in starts:
        require(float(r["rate"])==1.35 and int(r["lifetime"])==100 and float(r["radius"])==300 and
                abs(float(r["damage"])-(196.35 if r["source"]=="1" else 178.5))<.002,"Incorrect plant stats")
    by_owner=[at("VINECHECK_TRACK",owner=s,cast=starts[s-1]["id"]) for s in (1,2)]
    samples=at("VINECHECK_SAMPLE")
    require(len(samples)==4*101 and all([int(x["age"]) for x in t]==list(range(101)) for t in by_owner),"Missing native frames")
    samples={(int(r["age"]),r["role"]):r for r in samples};require(len(samples)==404,"Duplicate native frame")
    hp={k:8000.0 for k in ROLES};history={1:[],2:[]}
    totalhits=[0,0]
    due=[i for i in range(1,100) if i*135//2000>(i-1)*135//2000]
    require(due==[15,30,45,60,75,89],"Wrong 1.35/s clock")
    for age in range(101):
        for s,(track,cast) in enumerate(zip(by_owner,starts[:2]),1):
            v=track[age];root=xy(cast)
            require(math.dist(xy(v),root)<.003 and v["hp"]==track[0]["hp"] and
                    int(v["tick"])==int(cast["tick"])+age and v["tick"]==samples[age,"near"]["tick"],"Root, health or effective clock changed")
            pulse=at("VINE_ATTACK",id=cast["id"],age=age)
            require(len(pulse)==int(age in due),"Unexpected attack timing")
            if pulse:
                eligible=[]
                for role in ROLES:
                    t=samples[age,role];d=math.dist(root,xy(t))
                    if hp[role]>0 and d<=float(cast["radius"]):eligible.append((d,int(t["target"]),role))
                target=0
                if eligible:
                    distance,target,role=min(eligible)
                    key=f'{cast["key"]}.a{age}.t{target}'
                    hits=at("DAMAGE_APPLIED",spell=SPELL,key=key,source=s,target=target,relation="enemy")
                    receipts=at("VINE_HIT",hitkey=key,target=target,source=s)
                    require(len(hits)==len(receipts)==1 and hits[0]["tick"]==v["tick"] and
                            abs(float(hits[0]["before"])-hp[role])<.03 and abs(float(hits[0]["amount"])-float(cast["damage"]))<.01,
                            "Wrong earliest target or HP before hit")
                    hp[role]-=float(cast["damage"]);totalhits[s-1]+=1
                    require(abs(float(hits[0]["actual"])-hp[role])<.03,"Wrong native damage")
                    history[s].append(dict(age=age,role=role,target=target,distance_cm=round(distance,3),hp_after=round(hp[role],2)))
                else:history[s].append(dict(age=age,role=None,target=0))
                require(int(pulse[0]["target"])==target,"Plant targeted the wrong enemy")
            require(int(v["hits"])==totalhits[s-1],"Hit counter mismatch")
        for k in ROLES:require(abs(float(samples[age,k]["hp"])-hp[k])<.03,"Unexpected HP between attacks: "+k)
    require([p["role"] for p in history[1]]==["near","edge",None,"near","near","near"] and
            [p["role"] for p in history[2]]==["peer"]*6 and history[1][1]["distance_cm"]==300,
            "Inclusive boundary, 301 cm miss or owner-specific targeting missing")
    d0=math.dist(xy(starts[0]),xy(samples[45,"edge"]));dh=math.dist(xy(by_owner[0][45],"hx","hy"),xy(samples[45,"edge"]))
    moved=math.dist(xy(by_owner[0][0],"hx","hy"),xy(by_owner[0][-1],"hx","hy"))
    require(d0==301 and dh<300 and moved>95 and math.dist(xy(by_owner[1][0],"hx","hy"),xy(by_owner[1][-1],"hx","hy"))<.01,
            "Did not distinguish holder range from plant range")
    for i,r in enumerate(starts[:2]):
        require(len(at("VINE_END",id=r["id"],age=100,hits=totalhits[i],reason="expired"))==1 and
                len(at("DAMAGE_APPLIED",spell=SPELL,cast=r["id"]))==totalhits[i],"Wrong natural expiry")
    cut=at("VINE_END",id=starts[2]["id"],reason="left",hits=0)
    require(len(cut)==1 and 0<int(cut[0]["age"])<15 and at("HERO_LEFT",player=1,reason="vine_fixture") and
            not at("DAMAGE_APPLIED",spell=SPELL,cast=starts[2]["id"]),"Removed holder still attacked")
    require(len(at("VINE_END",id=starts[3]["id"],reason="round_ended",age=15,hits=1))==1 and
            len(at("DAMAGE_APPLIED",spell=SPELL,cast=starts[3]["id"],source=2,relation="enemy"))==1,"Peer lost attack or cleanup")
    screens=at("VINECHECK_SCREEN",viewer=seat)
    if screens:
        require([v["stage"] for v in screens]==["idle","rooted","retarget","ended"] and screens[0]["markers"]==screens[-1]["markers"]=="-"
                and all(len(v["markers"].split("/"))==2 for v in screens[1:3]),"Missing active/cleared scene")
    shared={"CHOICE_OFFER","CHOICE_APPLIED","XP_TEAM","XP_PICKUP","VINE_START","VINE_ATTACK","VINE_HIT","VINE_END",
            "HERO_LEFT","DAMAGE_APPLIED","HIT_RESOLVED","UNIT_DIED"}
    seq=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in shared or
         (r["event"].startswith("VINECHECK_") and r["event"]!="VINECHECK_SCREEN")]
    return seat,sessions.pop(),seq,dict(cases_per_seat=len(cases),native_inputs_per_seat=len(clicks),attacks=history,
               final_hp={k:round(v,2) for k,v in hp.items()},owner1_move_cm=round(moved,3),edge_from_root_cm=d0,
               edge_from_holder_cm=round(dh,3),left_age=int(cut[0]["age"]),end_age=100)


@include_native_input_counts
def verify(room,seats=2):
    room=Path(room);logs=sorted(room.glob("lua_player*.log"))
    require(len(logs)==seats==2,"Two independent native client logs required")
    a,b=[read_seat(p,room.name) for p in logs]
    require({a[0],b[0]}=={1,2} and a[1:]==b[1:],"Clients disagree on plant attacks, rank, lifetime or target HP")
    return dict(run=room.name,seats=2,matching_events=len(a[2]),**a[3])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("room",type=Path)
    print(json.dumps(verify(p.parse_args().room),ensure_ascii=False,indent=2))

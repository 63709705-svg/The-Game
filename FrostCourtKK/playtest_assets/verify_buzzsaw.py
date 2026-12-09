"""Replay each acquisition, wind-up, committed dash and moving swept-circle contact from native samples."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts
from verify_piercing import read_expansion_rows as read_native_rows,require

SPELL="SP_025"
ROLES=("lock","near","edge","outside","past","beyond","cross")


def xy(r,x="x",y="y"):
    return float(r[x]),float(r[y])


def entry(ox,oy,tx,ty,end,now,r):
    # First t∈[0,1] where the relative moving point enters the circle.
    px,py=ox-tx,oy-ty
    vx,vy=end[0]-ox-(now[0]-tx),end[1]-oy-(now[1]-ty)
    c=px*px+py*py-r*r
    if c<=1e-7:return 0.0
    a=vx*vx+vy*vy;b=2*(px*vx+py*vy)
    if a<1e-8:return None
    disc=b*b-4*a*c
    if disc<-.000001:return None
    t=(-b-math.sqrt(max(0,disc)))/(2*a)
    return max(0,min(1,t)) if -1e-7<=t<=1.0000001 else None


def replay(at,cast,phase):
    rank=1 if phase=="east" else 2
    damage=144 if rank==1 else 158.4
    track=at("BUZZSAWCHECK_TRACK",phase=phase,cast=cast["id"])
    n=len(track);end_age=n-1
    require([int(q["age"]) for q in track]==list(range(n)) and n>10,"Missing saw samples")
    sample=at("BUZZSAWCHECK_SAMPLE",phase=phase,cast=cast["id"])
    sample={(int(q["age"]),q["role"]):q for q in sample}
    require(len(sample)==n*len(ROLES),"Missing native centers or HP")
    origin=xy(cast);lock=min(ROLES,key=lambda k:(math.dist(origin,xy(sample[0,k])),int(sample[0,k]["target"])))
    require(lock=="lock" and sample[0,lock]["target"]==cast["target"] and cast["level"]==str(rank) and
            abs(float(cast["damage"])-damage)<.01 and float(cast["radius"])==48 and float(cast["range"])==800,"Wrong initial selection or configuration")
    aim=at("BUZZ_AIM",id=cast["id"]);require(len(aim)==1 and aim[0]["age"]=="6","Bad wind-up duration")
    picked=xy(sample[6,lock]);dx,dy=picked[0]-origin[0],picked[1]-origin[1]
    d=math.hypot(dx,dy);u=(dx/d,dy/d);total=d+90
    require(math.dist(u,(1,0) if rank==1 else (0,1))<.0001 and math.dist(xy(aim[0],"tx","ty"),picked)<.002 and
            math.dist(xy(aim[0],"dx","dy"),u)<.0001 and end_age==6+math.ceil(total/72),"Bad captured aim or end tick")
    hp={k:8000.0 for k in ROLES};hit_at={};history=[];prior=origin
    for age,t in enumerate(track):
        travel=min(total,max(0,age-6)*72)
        center=(origin[0]+u[0]*travel,origin[1]+u[1]*travel)
        require(math.dist(center,xy(t))<.015 and int(t["angle"])==60*age%360 and
                t["mode"]==("spin" if age<6 else "dash"),"Wrong fixed pivot, spin phase or dash trajectory")
        expected=[]
        for role in ROLES:
            r=sample[age,role];require(r["tick"]==t["tick"] and r["target"]==sample[0,role]["target"],"Mixed time or actor")
            if age>6 and role not in hit_at:
                fraction=entry(*prior,*xy(sample[age-1,role]),center,xy(r),48)
                if fraction is not None:expected.append((fraction,int(r["target"]),role))
        actual=[r for r in at("BUZZ_HIT",id=cast["id"],age=age)]
        expected.sort()
        require([int(r["victim"]) for r in actual]==[i for _,i,_ in expected],"Wrong order or missing sweep contacts")
        for (f,tid,role),r in zip(expected,actual):
            hx=prior[0]+f*(center[0]-prior[0]);hy=prior[1]+f*(center[1]-prior[1]);key=f'{cast["key"]}.t{tid}'
            hits=at("DAMAGE_APPLIED",spell=SPELL,key=key,source=1,target=tid,relation="enemy")
            require(abs(f-float(r["fraction"]))<.0015 and math.dist((hx,hy),xy(r))<.1 and
                    len(hits)==1 and hits[0]["tick"]==t["tick"] and hits[0]["aim"]==cast["target"] and
                    abs(float(hits[0]["before"])-hp[role])<.03 and abs(float(hits[0]["amount"])-damage)<.03,
                    "Different swept contact point or damage")
            hp[role]-=damage;hit_at[role]=age
            require(abs(float(hits[0]["actual"])-hp[role])<.03,"Wrong damage amount")
            history.append(dict(age=age,role=role,target=tid,fraction=round(f,5),contact_xy=(round(hx,3),round(hy,3))))
        require(all(abs(float(sample[age,k]["hp"])-hp[k])<.03 for k in ROLES),"Unexpected native HP change")
        prior=center
    require({"near","edge","past"}.issubset(hit_at) and "outside" not in hit_at and "beyond" not in hit_at
            and ("lock" in hit_at)==(rank==1),"Missing path, edge or original-lock behavior")
    if rank==2:
        require(math.dist(xy(sample[0,lock]),picked)>100 and math.dist(xy(sample[8,lock]),picked)>48 and
                math.dist(xy(track[0],"hx","hy"),xy(track[-1],"hx","hy"))>10,"Missing source or lock relocation")
    finish=at("BUZZ_END",id=cast["id"],reason="arrived",hits=len(history),age=end_age)
    require(len(finish)==1 and len(at("DAMAGE_APPLIED",spell=SPELL,cast=cast["id"]))==len(history)
            and math.dist(xy(aim[0],"ex","ey"),prior)<.01 and math.dist(xy(finish[0]),prior)<.01,"Wrong dash endpoint")
    return dict(level=rank,damage=damage,origin_xy=origin,lock_initial_xy=xy(sample[0,lock]),committed_lock_xy=picked,
                end_xy=prior,distance_cm=round(total,3),end_age=end_age,contacts=history,native_final_hp=hp)


def read_seat(path,run,original):
    rows=read_native_rows(path,run)
    def at(event,**fields):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in fields.items())]
    done=at("BUZZSAWCHECK_END",owners=2,failures=0)
    require(len(done)==1 and not at("BUZZSAWCHECK_ERROR"),"Incomplete room")
    seat=int(done[0]["client"]);sessions={r["session"] for r in at("READY",players=2,roster="1,2")}
    require(len(sessions)==1 and {int(r["client"]) for r in rows}=={seat},"Wrong native sessions")
    expected={"prepare","start","earned","upgraded","no_peer_cast","spin_lost","dash_lost","settlement","view_released"}
    if not original:expected.add("range_lost")
    expected|={f"expansion_level_{i}" for i in range(2,24)}
    expected|={f"{p}_{c}" for p in ("east","north") for c in ("arrived","contacts")}
    cases=at("BUZZSAWCHECK_CASE",**{"pass":1})
    require(len(cases)==len(expected)==int(done[0]["cases"]) and {r["name"] for r in cases}==expected,"Missing cases")
    for player in (1,2):
        selected=at("CHOICE_APPLIED",player=player);offers=at("CHOICE_OFFER",player=player,kind="level")
        options=[r["option"] for r in selected]
        require(len(selected)==len(offers)==22 and options.count("UG_006")==5 and options[-2:]==
                ([SPELL,SPELL] if player==1 else ["SP_023","SP_003"]) and all(c["origin"]=="ui" and c["option"] in o["options"].split(",")
                for c,o in zip(selected,offers)),"Unexpected choices")
    clicks=at("CHOICE_NATIVE_PROBE",source=seat)
    require(len(clicks)==22 and all(c["resolved"]==c["button"] and c["touch"]=="0" for c in clicks),"Missing native clicks")
    casts=at("BUZZ_START",spell=SPELL)
    require(len(casts)==(5 if original else 6) and all(r["source"]=="1" for r in casts),"Wrong casts")
    phases={p:replay(at,c,p) for c,p in zip(casts,("east","north"))}
    exits=[]
    early=[("target_lost","spin"),("target_lost","dash")]
    if not original:early.append(("out_of_range","spin"))
    early.append(("round_ended","dash"))
    for c,(reason,phase) in zip(casts[2:],early):
        end=at("BUZZ_END",id=c["id"],reason=reason,phase=phase,hits=0)
        require(len(end)==1 and not at("DAMAGE_APPLIED",spell=SPELL,cast=c["id"]) and
                len(at("BUZZ_AIM",id=c["id"]))==(phase=="dash"),"Extra damage or aim after cleanup")
        exits.append(dict(reason=reason,phase=phase,age=int(end[0]["age"]),center=xy(end[0])))
        if reason=="out_of_range":
            tests=at("BUZZSAWCHECK_RANGE",cast=c["id"],age=2,target=c["target"])
            require(len(tests)==1 and end[0]["age"]=="3" and math.dist(xy(c),xy(tests[0]))==801 and
                    int(end[0]["tick"])==int(tests[0]["tick"])+1,"Wrong out-of-acquisition-range cleanup step")
    require(at("UNIT_DIED",target=casts[2]["target"]) or at("UNIT_DIED",id=casts[2]["target"]),"Spin case lacks target death")
    require(at("ACTOR_REMOVED",target=casts[3]["target"],reason="buzz_lock_removed"),"Dash case lacks native target removal")
    screens=at("BUZZSAWCHECK_SCREEN",viewer=seat)
    if screens:
        require([r["stage"] for r in screens]==["idle","spin","dash","ended"] and
                [r["shown"] for r in screens]==["0","1","1","0"],"Missing active or cleanup views")
    unique={"CHOICE_OFFER","CHOICE_APPLIED","XP_TEAM","XP_PICKUP","BUZZ_START","BUZZ_AIM","BUZZ_HIT","BUZZ_END",
            "HIT_RESOLVED","DAMAGE_APPLIED","UNIT_DIED"}
    seq=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in unique or
         (r["event"].startswith("BUZZSAWCHECK_") and r["event"]!="BUZZSAWCHECK_SCREEN")]
    return seat,sessions.pop(),seq,dict(cases_per_seat=len(cases),native_inputs_per_seat=len(clicks),phases=phases,early_exits=exits)


@include_native_input_counts
def verify(room,seats=2,original=False):
    room=Path(room);logs=sorted(room.glob("lua_player*.log"))
    require(len(logs)==seats==2,"Two native logs required")
    a,b=[read_seat(p,room.name,original) for p in logs]
    require({a[0],b[0]}=={1,2} and a[1:]==b[1:],"Clients disagree on kinematics, damage or cleanup")
    return dict(run=room.name,seats=2,matching_events=len(a[2]),**a[3])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("room",type=Path)
    p.add_argument("--original",action="store_true",help="Replay the earlier archived room without the range-crossing case.")
    args=p.parse_args();print(json.dumps(verify(args.room,original=args.original),ensure_ascii=False,indent=2))

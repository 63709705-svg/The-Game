"""Independently replay both owners' follow steps, contact choices, HP and lifetimes."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts
from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL="SP_010"


def xy(row, x="x", y="y"):
    return float(row[x]),float(row[y])


def read_seat(path,run):
    rows=read_native_rows(path,run)
    def at(event,**fields):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in fields.items())]
    done=at("FAMILIARCHECK_END",failures=0,owners=2)
    require(len(done)==1 and not at("FAMILIARCHECK_ERROR"),"Incomplete native short game")
    seat=int(done[0]["client"])
    sessions={r["session"] for r in at("READY",players=2,roster="1,2")}
    require(len(sessions)==1 and {int(r["client"]) for r in rows}=={seat},"Native roster mismatch")
    checks=at("FAMILIARCHECK_CASE",**{"pass":1})
    expected={"prepare","start","both_own","independent_ranks","followed","independent_damage","lifetimes",
              "one_left","round_cleanup","finished"}|{f"expansion_level_{lv}" for lv in range(2,24)}
    require(len(checks)==len(expected)==int(done[0]["cases"]) and {c["name"] for c in checks}==expected,"Missing case")
    for member in (1,2):
        applied=at("CHOICE_APPLIED",player=member)
        offers=at("CHOICE_OFFER",player=member,kind="level")
        ids=[r["option"] for r in applied]
        require(len(applied)==len(offers)==22 and all(a["origin"]=="ui" and a["option"] in o["options"].split(",")
                for a,o in zip(applied,offers)) and ids[-2:]==[SPELL,SPELL if member==1 else "SP_006"]
                and ids.count("UG_006")==5,"Earned level-22 / level-23 choices missing")
    clicks=at("CHOICE_NATIVE_PROBE",source=seat)
    require(len(clicks)==22 and all(r["resolved"]==r["button"] and r["touch"]=="0" for r in clicks)
            and at("XP_PICKUP"),"Missing native selections")
    start=at("FAMILIAR_START",spell=SPELL)
    require([(r["source"],r["level"]) for r in start]==[("1","2"),("2","1")]*2,"Wrong summon holder or rank")
    require(all(int(r["slot"])==1 and (int(r["lifetime"]),int(r["period"]),int(r["speed"]))==(88,20,25)
                and float(r["range"])==480 and (float(r["offx"]),float(r["offy"]))==(-75,60)
                and abs(float(r["damage"])-(211.2 if r["source"]=="1" else 192))<.01 for r in start),
            "Probe does not match configured familiar")
    targets=at("FAMILIARCHECK_TARGET")
    require(len(targets)==3 and {r["role"] for r in targets}=={"near_one","near_two","outside"}
            and all(float(r["hp"])==8000 for r in targets),"Unknown target field")
    points={int(r["target"]):xy(r) for r in targets}
    role={r["role"]:int(r["target"]) for r in targets}
    receipts=at("DAMAGE_APPLIED",spell=SPELL)
    hits=at("FAMILIAR_HIT",spell=SPELL)
    require(len(receipts)==len(hits)==9 and len({r["key"] for r in receipts})==9,"Hit count or duplicate receipt")
    hp={k:8000.0 for k in points}
    health=at("FAMILIARCHECK_HEALTH")
    require([int(r["age"]) for r in health]==list(range(89)),"Missing native life samples")
    tracks=[at("FAMILIARCHECK_TRACK",id=s["id"]) for s in start[:2]]
    owners=[]
    for s,track in zip(start[:2],tracks):
        require([int(r["age"]) for r in track]==list(range(89)),"Missing familiar position")
        here=xy(s)
        for age,r in enumerate(track):
            require(int(r["tick"])==int(s["tick"])+age and r["source"]==s["source"],"Clock or owner differs")
            if age<88:
                dest=(float(r["hx"])-75,float(r["hy"])+60)
                length=math.dist(here,dest)
                if length:
                    t=min(1,25/length)
                    here=tuple(h+(d-h)*t for h,d in zip(here,dest))
            require(math.dist(here,xy(r))<.06,f"Follow step differs at age {age}")
            here=xy(r)
        moved=math.dist(xy(track[0],"hx","hy"),xy(track[-1],"hx","hy"))
        pet_move=math.dist(xy(track[0]),xy(track[-1]))
        require((moved>100 and pet_move>100) if s["source"]=="1" else moved<1 and pet_move<1,
                "Expected one moving and one stationary holder")
        owners.append({"owner":int(s["source"]),"rank":int(s["level"]),"damage":float(s["damage"]),
                       "owner_displacement_cm":round(moved,2),"familiar_displacement_cm":round(pet_move,2),"hits":[]})
    for age,r in enumerate(health):
        if age in (20,40,60,80):
            for i,s in enumerate(start[:2]):
                pet=xy(tracks[i][age])
                elig=[k for k,p in points.items() if math.dist(pet,p)<=float(s["range"])]
                require(elig,"No eligible target in setup")
                target=min(elig,key=lambda k:(math.dist(pet,points[k]),k))
                if age==20: require(target==role[["near_one","near_two"][i]],"Two owners did not start on their own targets")
                key=f'{s["key"]}.a{age}.t{target}'
                hit=at("FAMILIAR_HIT",hitkey=key,target=target,source=i+1)
                damage=at("DAMAGE_APPLIED",key=key,target=target,source=i+1,relation="enemy",spell=SPELL)
                require(len(hit)==len(damage)==1 and int(damage[0]["tick"])==int(s["tick"])+age
                        and abs(float(damage[0]["before"])-hp[target])<.03
                        and abs(float(damage[0]["amount"])-float(s["damage"]))<.03,"Missing native nearest-target hit")
                hp[target]-=float(s["damage"])
                require(abs(float(damage[0]["actual"])-hp[target])<.03,"Native life change differs")
                owners[i]["hits"].append({"age":age,"target":target,"hp_after":round(hp[target],2)})
        require(all(abs(float(r[col])-hp[role[k]])<.03 for col,k in (("a","near_one"),("b","near_two"),("outside","outside")))
                and r["owner1"]==health[0]["owner1"] and r["owner2"]==health[0]["owner2"],"Unexpected HP between attacks")
    ends=at("FAMILIAR_END")
    require([(r["id"],r["reason"]) for r in ends]==list(zip([r["id"] for r in start],["expired","expired","left","round_ended"]))
            and [int(r["age"]) for r in ends[:2]]==[88,88] and all(r["hits"]=="4" for r in ends[:2]),"Unexpected exit")
    require(0<int(ends[2]["age"])<20 and ends[2]["hits"]=="0" and at("HERO_LEFT",player=1,reason="familiar_fixture")
            and int(ends[3]["age"])==20 and ends[3]["hits"]=="1","Owner removal affected the surviving summon")
    last=at("DAMAGE_APPLIED",spell=SPELL,cast=start[3]["id"],source=2,relation="enemy")
    require(len(last)==1 and int(last[0]["tick"])==int(start[3]["tick"])+20 and abs(float(last[0]["amount"])-192)<.03,
            "Peer failed to deal damage after the first owner left")
    screens=at("FAMILIARCHECK_SCREEN",viewer=seat)
    if screens:
        require([r["stage"] for r in screens]==["idle","active","follow","ended"] and
                all(r[f"shown{seat}"]=="1" for r in screens[1:3]) and
                all(r["shown1"]==r["shown2"]=="0" for r in (screens[0],screens[-1])),"Missing active or cleanup captures")
    shared={"CHOICE_APPLIED","CHOICE_OFFER","XP_TEAM","XP_PICKUP","FAMILIAR_START","FAMILIAR_END","FAMILIAR_HIT",
            "HIT_RESOLVED","DAMAGE_APPLIED","UNIT_DIED","HERO_LEFT"}
    seq=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in shared or
         (r["event"].startswith("FAMILIARCHECK_") and r["event"]!="FAMILIARCHECK_SCREEN")]
    return seat,sessions.pop(),seq,{"cases_per_seat":len(checks),"native_inputs_per_seat":len(clicks),
           "owners":owners,"effective_lifetime_ticks":88,"outside_target_final_hp":hp[role["outside"]],
           "left_at_age":int(ends[2]["age"]),"surviving_owner_hit_age":20}


@include_native_input_counts
def verify(room,seats=2):
    room=Path(room)
    logs=sorted(room.glob("lua_player*.log"))
    require(len(logs)==seats==2,"Two independent native clients are required")
    first,second=[read_seat(p,room.name) for p in logs]
    require({first[0],second[0]}=={1,2} and first[1:]==second[1:],"Seats disagree on inputs, motion, HP or cleanup")
    return {"run":room.name,"seats":seats,"matching_events":len(first[2]),**first[3]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    print(json.dumps(verify(parser.parse_args().room),ensure_ascii=False,indent=2))

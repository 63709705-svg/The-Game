"""Reconstruct the choices, locks, flight path and native HP on both SP_004 clients."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts

from verify_piercing import read_expansion_rows as read_native_rows, require


SPELL = "SP_004"
COMMON = ["UG_006","SP_006","UG_006","SP_003","SP_003","SP_011","UG_006","SP_011","SP_006",
          "SP_006","UG_006","SP_003","SP_003","SP_003","UG_006","SP_011","SP_006"]
TAIL_OWNER = [SPELL,"UG_008",SPELL]
TAIL_PEER = ["SP_018","UG_008","SP_006"]


def numeric_xy(row):
    return float(row["x"]),float(row["y"])


def replay(phase, cast, select):
    group = select("WINGSCHECK_TARGET", phase=phase)
    points = {int(g["target"]):numeric_xy(g) for g in group}
    names = {int(g["target"]):g["role"] for g in group}
    roles = {"chain":{"first","second","third","fourth"},"redirect":{"first","lost","next","last"},
             "empty":{"only","out_of_range"}}[phase]
    require(set(names.values())==roles and len(points)==len(roles),f"Unexpected {phase} targets")
    hp = {int(g["target"]):float(g["hp"]) for g in group}
    require(set(hp.values())=={8000.0},"Unknown initial HP")
    cid = cast["id"]
    start = int(cast["tick"])
    speed,reach,damage = map(float,(cast["speed"],cast["range"],cast["damage"]))
    require(speed==60 and reach==800 and cast["max_hits"]=="3" and cast["lifetime"]=="40", "Unrecognized flight rules")
    path=select("WINGSCHECK_PATH",phase=phase,id=cid)
    ages=[int(p["age"]) for p in path]
    require(ages and ages==list(range(ages[-1]+1)) and 0<ages[-1]<=40, "Incomplete age samples")
    state={(int(o["age"]),int(o["target"])):o for o in select("WINGSCHECK_HEALTH",phase=phase)}
    require(len(state)==len(path)*len(group),"Missing target health history")
    deaths=select("WINGSCHECK_DEATH",phase=phase,cast=cid)
    require(len(deaths)==(0 if phase=="chain" else 1),"Missing independent mid-flight death")
    death_age={int(d["target"]):int(d["age"]) for d in deaths}
    for d in deaths:
        native=select("UNIT_DIED",target=d["target"],team="enemy",key="native",deaths=1)
        require(len(native)==1 and abs(int(native[0]["tick"])-int(d["tick"]))<=1
                and int(d["tick"])==start+int(d["age"]) and float(d["distance"])>speed
                and float(d["before"])==8000 and float(d["after"])==0,"Missing external death before contact")
    here=numeric_xy(cast)
    locked=None
    expected_locks=[]
    predicted_hits=[]
    visited=set()
    ending="active"
    def choose(age,reason):
        eligible=[i for i,p in points.items() if i not in visited and death_age.get(i,1000)>=age and math.dist(here,p)<=reach]
        chosen=min(eligible,key=lambda i:(math.dist(here,points[i]),i),default=None)
        if chosen is not None:
            expected_locks.append((age,chosen,locked or 0,reason))
        return chosen
    for age,p in enumerate(path):
        require(int(p["tick"])==start+age and p["id"]==cid,"Simulation clock skipped during pursuit")
        if age==0:
            locked=choose(0,"cast")
            require(locked is not None,"No eligible initial target")
        else:
            if death_age.get(locked,1000)<age:
                locked=choose(age,"target_lost")
            if locked is None:
                ending="no_target"
            else:
                dest=points[locked]
                remaining=math.dist(here,dest)
                if remaining<=speed+.001:
                    here=dest
                    predicted_hits.append((age,locked))
                    hp[locked]-=damage
                    visited.add(locked)
                    if len(visited)==3:
                        locked,ending=None,"target_cap"
                    else:
                        locked=choose(age,"hit")
                        if locked is None:
                            ending="no_target"
                else:
                    here=tuple(a+(b-a)*speed/remaining for a,b in zip(here,dest))
        for eid,killed_at in death_age.items():
            if age==killed_at+1:
                hp[eid]=0.0
        require(math.dist(numeric_xy(p),here)<.035 and int(p["target"])==(locked or 0)
                and int(p["hits"])==len(visited) and p["ended"]==ending,f"Wrong {phase} position or aim at age {age}")
        for eid in points:
            obs=state[age,eid]
            require((obs["alive"]=="1")== (death_age.get(eid,1000)>=age),"Incorrect native targetability")
            require(abs(float(obs["hp"])-hp[eid])<.04,"Unexplained native HP change")
        if ending!="active":
            require(age==ages[-1],"Flight moved after it ended")
    locks=select("WINGS_LOCK",id=cid)
    require([(int(k["age"]),int(k["target"]),int(k["previous"]),k["reason"]) for k in locks]==expected_locks,
            "Wrong lock order, tie break or redirection")
    for event in locks:
        require(math.dist((float(event["tx"]),float(event["ty"])),points[int(event["target"])])<.04,"Wrong aim point")
    native=select("DAMAGE_APPLIED",spell=SPELL,cast=cid)
    witnesses=select("WINGS_HIT",id=cid)
    require([(int(r["age"]),int(r["target"])) for r in native]==predicted_hits
            and [(int(r["age"]),int(r["target"])) for r in witnesses]==predicted_hits,"Missing or extra native damage")
    resolved=select("HIT_RESOLVED",spell=SPELL,cast=cid)
    keys=[f"{cast['key']}.t{t}" for _,t in predicted_hits]
    require([r["key"] for r in native]==keys==[r["key"] for r in resolved]==[r["hitkey"] for r in witnesses]
            and len(set(keys))==len(keys),"Missing contact receipt or repeat damage")
    for n,(receipt,(age,eid)) in enumerate(zip(native,predicted_hits),1):
        require(receipt["source"]=="1" and receipt["relation"]=="enemy" and int(receipt["visit"])==n
                and int(receipt["tick"])==start+age and float(receipt["before"])==8000
                and abs(float(receipt["amount"])-damage)<.04 and abs(float(receipt["actual"])-hp[eid])<.04,
                "Native hit amount or visit number does not match flight")
    ends=select("WINGS_END",id=cid)
    require(len(ends)==1 and ends[0]["reason"]==ending==("no_target" if phase=="empty" else "target_cap")
            and int(ends[0]["age"])==ages[-1] and int(ends[0]["tick"])==start+ages[-1],"Wrong end condition")
    return {"cast":int(cid),"phase":phase,"rank":int(cast["level"]),"damage":damage,"start_tick":start,
            "end_tick":start+ages[-1],"reason":ending,"path_samples":len(path),
            "locks":[{"age":a,"role":names[e],"target":e,"previous":prior,"reason":r} for a,e,prior,r in expected_locks],
            "external_deaths":[{"role":names[e],"target":e,"age":a,"tick":start+a} for e,a in death_age.items()],
            "hits":[{"age":a,"tick":start+a,"role":names[e],"target":e,"hp_after":hp[e]} for a,e in predicted_hits]}


def read_seat(path, run):
    rows=read_native_rows(path,run)
    def select(event,**fields):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in fields.items())]
    done=select("WINGSCHECK_END",owners=2,failures=0)
    require(len(done)==1 and not select("WINGSCHECK_ERROR"),"Incomplete two-player playtest")
    seat=int(done[0]["client"])
    sessions={r["session"] for r in select("READY",players=2,roster="1,2")}
    require(len(sessions)==1 and all(r["client"]==str(seat) for r in rows),"Missing native roster")
    expected={1:COMMON+TAIL_OWNER,2:COMMON+TAIL_PEER}
    count=len(expected[1])
    cases=select("WINGSCHECK_CASE",**{"pass":1})
    labels={f"expansion_level_{k}" for k in range(2,count+2)} | {"prepare","start","hud_1","hud_2","three_distinct",
        "replacement_chain","no_initial_target","no_remaining_target","round_cleanup","finished"}
    require(len(cases)==int(done[0]["cases"])==len(labels) and {r["name"] for r in cases}==labels,"Missing or duplicate scenario case")
    for member,expected_cards in expected.items():
        actual=select("CHOICE_APPLIED",player=member)
        offers=select("CHOICE_OFFER",player=member,kind="level")
        require([r["option"] for r in actual]==expected_cards and all(r["origin"]=="ui" for r in actual)
                and len(offers)==len(actual) and all(a["option"] in o["options"].split(",") for a,o in zip(actual,offers)),
                "Missing earned spell or upgrade")
    clicks=select("CHOICE_NATIVE_PROBE",source=seat)
    require(len(clicks)==count and all(p["button"]==p["resolved"] and p["touch"]=="0" for p in clicks)
            and select("XP_PICKUP"),"Missing native card input or team experience")
    casts=select("WINGS_START",spell=SPELL)
    require([c["level"] for c in casts]==["1","2","2","2"] and all(c["source"]=="1" for c in casts),"Unexpected rank, owner or empty cast")
    actual_power=round(165*(1+.1*expected[1][:expected[1].index(SPELL)+1].count("UG_006")),3)
    rank2=round(165*(1+.1*expected[1].count("UG_006"))*1.1,3)
    require([float(c["damage"]) for c in casts]==[actual_power,rank2,rank2,rank2],"Wrong captured spell damage")
    summaries=[replay(phase,cast,select) for phase,cast in zip(("chain","redirect","empty"),casts)]
    require([h["role"] for h in summaries[0]["hits"]]==["first","second","third"]
            and [h["role"] for h in summaries[1]["hits"]]==["first","next","last"]
            and not summaries[2]["hits"],"Test field did not exercise three different targets and an interrupted pursuit")
    cut=casts[-1]
    ending=select("WINGS_END",id=cut["id"],reason="round_ended")
    require(len(ending)==1 and 0<int(ending[0]["age"])<40 and len(select("WINGS_END"))==4
            and not select("DAMAGE_APPLIED",spell=SPELL,cast=cut["id"]),"Cleanup produced extra damage or left a visible wing")
    screens=select("WINGSCHECK_SCREEN",viewer=seat)
    if screens:
        require([s["stage"] for s in screens]==["idle","chase","redirect","ended"] and
                screens[0]["shown"]==screens[-1]["shown"]=="0","Capture sequence incomplete")
        if seat==1:
            require(all(s["shown"]=="1" for s in screens[1:3]),"Wing missing from holder camera")
    synced={"CHOICE_OFFER","CHOICE_APPLIED","XP_PICKUP","XP_TEAM","WINGS_START","WINGS_HIT","WINGS_LOCK","WINGS_END",
            "DAMAGE_APPLIED","HIT_RESOLVED","UNIT_DIED"}
    sequence=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in synced or
              (r["event"].startswith("WINGSCHECK_") and r["event"]!="WINGSCHECK_SCREEN")]
    return seat,sessions.pop(),sequence,{"cases_per_seat":len(cases),"native_inputs_per_seat":count,
                "flights":summaries,"round_end_interrupted_age":int(ending[0]["age"])}


@include_native_input_counts
def verify(room,seats=2):
    room=Path(room)
    logs=sorted(room.glob("lua_player*.log"))
    require(len(logs)==seats==2,"Two independent native logs are required")
    results=[read_seat(p,room.name) for p in logs]
    require({r[0] for r in results}=={1,2} and results[0][1:]==results[1][1:],"Clients disagree on session, HP, choices or paths")
    return {"run":room.name,"seats":seats,"matching_events":len(results[0][2]),**results[0][3]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    print(json.dumps(verify(parser.parse_args().room),ensure_ascii=False,indent=2))

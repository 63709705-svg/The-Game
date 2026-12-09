"""Replay native BS_001 health, phases, spell ownership and one-shot death for campaign and edge rooms."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from verify_choices import events,one,require
from y3_scene_pack import sections,read_object


def close(a,b,tol=.025):
    require(abs(float(a)-float(b))<tol, f"HP/geometry mismatch {a} vs {b}")


def assets():
    p=ROOT/"playtest_assets/boss_art"
    m=json.loads((p/"manifest.json").read_bytes())
    require(m["model_id"]==[100786] and m["source_type"]=="code_Role,code_Boss","Wrong official boss model")
    clips=set()
    for name,(digest,length) in m["files"].items():
        raw=(p/name).read_bytes()
        require(len(raw)==length and hashlib.md5(raw).hexdigest()==digest,"Boss model dependency differs")
        if name.endswith(".anim"):clips.add(Path(name).stem)
    scene=ROOT/"maps/EntryMap"
    parts=sections(next(scene.glob("*.gmp")).read_bytes())
    refs=read_object(parts[0x74])
    source=json.loads((scene/"cloudresdependence.json").read_bytes())
    for category,ids in {"editor_model":{100786},"editor_sound":{100007,100026}}.items():
        require(refs[category][:-1]==source[category]["items"] and ids.issubset(refs[category]),"GMP missing boss assets")
    editor=json.loads(read_object(parts[0xdb34]))
    runtime=read_object(parts[0xdb34][1:])
    for key,cloud in ((134299890,100026),(134299891,100007)):
        sound=json.loads((scene/"editor_table/soundall"/f"{key}.json").read_bytes())
        require(editor.get(str(key))==sound and runtime[key]["sound_id"]==cloud and
                key not in refs["editor_sound"],"Project sound object missing or in wrong namespace")
    return clips


def load(path):
    raw=path.read_text(encoding="utf-8-sig",errors="replace")
    require("[error]" not in raw.lower() and "stack traceback:" not in raw,"Native script error")
    rows=[dict(re.findall(r"(\w+)=([^\s]+)",line.split("[MIFA] ",1)[1]))
          for line in raw.splitlines() if "[MIFA] " in line]
    require(rows and len({r["client"] for r in rows})==len({r["run"] for r in rows})==1,"Mixed logs")
    end=one(rows,"BOSS_TEST_END",failures=0)
    return rows[:rows.index(end)+1]


def encounter(rows,owners,kind,clips):
    start=one(rows,"BOSS_SPAWN",phase=1,seats=owners,model=100786)
    target=start["target"]
    cap=int(start["max_hp"])
    require(cap==2600+1950*(owners-1) and float(start["hp"])==cap,"Wrong HP scale")
    phase,last=1,cap
    wanted=[]
    attacks=Counter()
    damage=Counter()
    entries={}
    for r in rows[rows.index(start):]:
        e=r["event"]
        if e=="BOSS_FIXTURE_HP":
            close(r["before"],last)
            hp=float(r["after"]);key="native"
        elif e=="DAMAGE_APPLIED" and r["target"]==target:
            close(r["before"],last)
            hp=float(r["actual"]);key=r["key"]
            require(key not in entries,"Duplicate boss damage receipt")
            entries[key]=r
            close(float(r["before"])-hp,r["amount"])
            require(equals_hero(r["source"],owners) and r["kind"] in {"spell","status"},"Illegal boss attacker")
            if kind=="campaign":require(r.get("spell") in {"SP_003","SP_007","SP_013"},"Campaign injected damage")
            damage[r.get("spell","fixture")+"/"+r["kind"]]+=1
        else:continue
        next_phase=3 if hp<=cap*.35 else 2 if hp<=cap*.7 else 1
        if hp>0 and next_phase>phase:
            wanted.append((phase,next_phase,key,hp))
            phase=next_phase
        last=hp
    require(last==0,"Boss death without native zero HP")
    changes=events(rows,"BOSS_PHASE",target=target)
    require(len(changes)==len(wanted),"Skipped or duplicated transition")
    thresholds=[]
    for r,(old,new,key,hp) in zip(changes,wanted):
        require((int(r["from"]),int(r["to"]),r["key"])==(old,new,key),"Wrong phase or source")
        close(r["hp"],hp)
        require(int(r["until_tick"])==int(r["tick"])+16,"Wrong transition window")
        thresholds.extend((n,r["key"]) for n in (70,35) if old<(2 if n==70 else 3)<=new)
    require([(int(r["threshold"]),r["key"]) for r in events(rows,"BOSS_THRESHOLD",target=target)]==thresholds,
            "Thresholds revisited or incorrectly crossed on a lethal hit")
    native_animations=events(rows,"BOSS_ANIM",target=target)
    require(all(r["clip"] in clips and r["model"]=="100786" for r in native_animations),"Missing model clip")
    require(len([r for r in native_animations if r["action"]=="phase"])==len(changes),"Duplicated stage animation")
    death=one(rows,"BOSS_DEATH",target=target,hp=0)
    require(death["key"] in entries and float(entries[death["key"]]["actual"])==0 and
            entries[death["key"]]["source"]==death["source"],"Death lacks matching hit owner")
    one(rows,"BOSS_ANIM",target=target,action="death",clip="die",tick=death["tick"])
    one(rows,"TRAINING_LOCK",outcome="win",reason="boss_defeated",tick=death["tick"])
    one(rows,"UNIT_DIED",target=target,team="enemy",tick=death["tick"])
    require(not events(rows,"XP_ORB_DROP",source=target),"Boss issued ordinary kill XP")
    require(not any(r["event"] in {"BOSS_WARN","BOSS_FIRE"} for r in rows[rows.index(death)+1:]),"Attack after death")
    for r in events(rows,"BOSS_VIEW"):
        require(r["visible"]=="1" and r["seat"]==r["client"],"No owner native boss HUD")
        close(r["ratio"],float(r["hp"])/cap,.001)
    slows=events(rows,"ELEMENT_SLOW",target=target)
    knocks=events(rows,"ELEMENT_KNOCK",target=target)
    for r in slows:
        require(r["boss"]=="1" and 0<=float(r["effective"])<=15,"Boss slow cap broken")
        close(r["speed"],float(r["base"])*(1-float(r["effective"])/100),.03)
    for r in knocks:
        require(r["reason"]=="boss_immune","Boss was knocked back")
        close(r["distance"],0)
    for stage in range(1,4):
        attacks[stage]=len({w["group"] for w in events(rows,"BOSS_WARN",stage=stage)})
    evidence={}
    if kind=="campaign":
        require([r["to"] for r in changes]==["2","3"] and min(attacks.values())>=2,"Natural combat missed a stage window")
    else:
        lethal=one(rows,"BOSS_EDGE_LETHAL",target=target,hero_alive=0,boss_alive=0,warnings=0,shots=0)
        require(lethal["common_tick"]==death["tick"] and lethal["prior_phase"]==lethal["final_phase"]==death["phase"],
                "Same-tick lethal changed the current stage")
        one(rows,"UNIT_DIED",target=1,team="hero",tick=death["tick"])
        evidence["same_tick_terminal"]={"tick":int(death["tick"]),"phase":int(death["phase"]),
            "boss_native_hp":0,"last_hero_alive":False,"live_boss_shots":0,"unfired_warnings":0,
            "outcome":"win","reason":"boss_defeated"}
        if start["round"]=="2":
            skip=one(rows,"BOSS_EDGE_SKIP",target=target,**{"from":1,"to":3})
            require([r["to"] for r in changes]==["3"],"Jump did not go directly to phase 3")
            for key in skip["warnings"].split(","):
                one(rows,"BOSS_WARN_CANCEL",key=key,reason="phase",tick=skip["tick"])
                require(not events(rows,"BOSS_FIRE",key=key),"Cancelled windup still fired")
            for key in skip["surviving"].split(","):
                fire=one(rows,"BOSS_FIRE",key=key)
                end=one(rows,"BOSS_SHOT_END",key=key)
                require(int(fire["tick"])<int(skip["tick"])<int(end["tick"]),"Launched ray lost its life during transition")
            continued=events(rows,"BOSS_EDGE_FLIGHT")
            require(continued and all(r["key"] in skip["surviving"].split(",") and
                    (r["x"]!=r["before_x"] or r["y"]!=r["before_y"]) for r in continued),"No continued movement")
            for spell in ("SP_003","SP_007","SP_013"):require(damage[spell+"/spell"]>0,"Missing native boss spell hit: "+spell)
            warn=one(rows,"BOSS_RETURN_WARN",target=target)
            back=one(rows,"BOSS_RETURN",target=target,tick=warn["due"])
            require(int(back["tick"])-int(warn["tick"])==22,"Return lacked its window")
            arrival,=[r for r in events(rows,"BOSS_TEST_CASE") if r["name"]=="boss_returns_at_playable_range" and r["pass"]=="1"]
            close(arrival["distance"],860,.1)
            evidence["phase_skip"]={"tick":int(skip["tick"]),"before":float(skip["before"]),"after":float(skip["after"]),
                "cancelled":skip["warnings"].split(","),"retained":skip["surviving"].split(","),
                "continued_in_transition":[r["key"] for r in continued]}
            evidence["return_to_play"]={"initial_separation_cm":float(warn["distance"]),
                "notice_ticks":22,"arrival_separation_cm":float(arrival["distance"]),"reachable":True}
    return {"round":int(start["round"]),"max_hp":cap,"native_damage_receipts":dict(damage),
            "boss_death_tick":int(death["tick"]),"killer":int(death["source"]),"encounter_ticks":int(death["tick"])-int(start["tick"]),
            "thresholds":[r["threshold"] for r in events(rows,"BOSS_THRESHOLD",target=target)],
            "phase_changes":[{"from":a,"to":b,"hp":hp,"key":key} for a,b,key,hp in wanted],
            "warning_groups_per_phase":dict(attacks),"actual_clips":sorted({r["clip"] for r in native_animations}),
            "highest_observed_slow_percent":max((float(r["effective"]) for r in slows),default=0),
            "knock_immunity_hits":len(knocks),**evidence}


def equals_hero(source,owners):
    return source in {str(i) for i in range(1,owners+1)}


def verify(folder,clips):
    clients=[load(p) for p in sorted(folder.glob("*.log"))]
    seats=set(range(1,len(clients)+1))
    require(seats and {int(r[0]["client"]) for r in clients}==seats and len({r[0]["run"] for r in clients})==1,"Bad owner roster")
    shared=tokens=report=None
    for rows in clients:
        ready=one(rows,"READY",round=1,players=len(seats))
        peer={i:one(rows,"PEER",round=1,source=i)["token"] for i in seats}
        require((tokens is None or peer==tokens) and all(re.fullmatch(ready["session"]+rf"-1-{i}-\d+",v) for i,v in peer.items()),
                "Mixed multiplayer sessions")
        tokens=peer
        kind=one(rows,"BOSS_TEST_RUN")["type"]
        events_shared={"BOSS_SPAWN","BOSS_THRESHOLD","BOSS_PHASE","BOSS_DEATH","BOSS_ANIM","BOSS_CHASE","BOSS_RETURN",
                       "BOSS_RETURN_WARN","BOSS_FIRE","BOSS_WARN","BOSS_SHOT_END","BOSS_WARN_CANCEL","BOSS_EDGE_SKIP",
                       "BOSS_EDGE_LETHAL","BOSS_EDGE_FLIGHT","TRAINING_LOCK"}
        sequence=[{k:v for k,v in r.items() if k!="client"} for r in rows if r["event"] in events_shared]
        require(shared is None or sequence==shared,"Native owners disagree on boss encounter")
        shared=sequence
        rounds=sorted({r["round"] for r in events(rows,"BOSS_SPAWN")},key=int)
        require(rounds==(["1","2"] if kind=="edges" else ["1"]),"Missing required encounter")
        output=[encounter([r for r in rows if r["round"]==n],len(seats),kind,clips) for n in rounds]
        require(report is None or report==output,"Per-owner replay mismatch")
        report=output
    return {"run":clients[0][0]["run"],"seats":len(seats),"type":kind,"matching_events":len(shared),"rounds":report}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("logs",type=Path,nargs="+")
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    clips=assets()
    text=json.dumps({"passed":True,"rooms":[verify(folder,clips) for folder in a.logs]},indent=2,ensure_ascii=False)
    if a.out:
        a.out.parent.mkdir(parents=True,exist_ok=True)
        a.out.write_text(text+"\n",encoding="utf8")
    print(text)

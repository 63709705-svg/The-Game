"""Reconcile native boss battle, player rewards, settlement, and multiplayer event order."""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path

from verify_build import events, load, one, ordered, require


SHARED=set("""
EXPEDITION_STAGE EXPEDITION_BOSS_ENTER ENEMY_SPAWN UNIT_DIED DAMAGE_APPLIED
XP_PICKUP XP_TEAM XP_LEVEL SEAL_OPEN SEAL_BREAK SEAL_END CHOICE_OPEN CHOICE_APPLIED
CHOICE_CLOSE ATTUNE_APPLIED TRAINING_PHASE TRAINING_LOCK TRAINING_PAYLOAD TRAINING_SAVE
BOSS_SPAWN BOSS_THRESHOLD BOSS_PHASE BOSS_WARN BOSS_FIRE BOSS_SHOT_END BOSS_WARN_CANCEL BOSS_DEATH
""".split())


def common_stream(rows):
    return [dict(sorted((k,v) for k,v in r.items() if k not in ("_index","client","run","mode")))
            for r in rows if r["event"] in SHARED]


def attacks(rows):
    warns=events(rows,"BOSS_WARN")
    index={r["key"]:r for r in warns}
    require(index and len(index)==len(warns),"Duplicate or missing warning identities")
    fired={};ended={};cancelled={}
    for name,out in (("BOSS_FIRE",fired),("BOSS_SHOT_END",ended),("BOSS_WARN_CANCEL",cancelled)):
        for r in events(rows,name):
            require(r["key"] in index and r["key"] not in out, f"{name} lacks a unique matching warning")
            out[r["key"]]=r
    counts={"barrage":0,"tracking":0}
    timing={}
    fans={}
    for k,w in index.items():
        kind=w["kind"]
        require(kind in counts and float(w["radius"])>0 and float(w["span"])>0,
                f"Invalid native warning geometry for {k}")
        require(abs(math.hypot(float(w["dx"]),float(w["dy"]))-1)<.01,
                f"Nonunit telegraph direction for {k}")
        if kind=="barrage":
            fans.setdefault((w["stage"],w["group"]),[]).append(w)
        require((k in fired)!=(k in cancelled),f"Warning neither fired nor cancelled exactly once: {k}")
        if k in cancelled:
            ordered(w,cancelled[k])
            require(k not in ended,"Cancelled telegraph also produced a projectile")
            continue
        f=fired[k]
        require(k in ended, f"Outstanding boss projectile {k}")
        end=ended[k]
        ordered(w,f,end)
        require(int(w["tick"])<int(f["tick"])==int(w["fire_at"]) and int(end["tick"])>=int(f["tick"]),
                f"Warning and firing wall-clock diverged {k}")
        if kind=="barrage":
            for field in ("x","y","dx","dy","radius"):
                require(abs(float(w[field])-float(f[field]))<=.01,f"Locked {field} changed for {k}")
        shots=events(rows,"DAMAGE_APPLIED",key=k)
        if end["reason"]=="hit":
            require(len(shots)==1 and shots[0]["target"]==end["hit"] and shots[0]["source"]==w["source"]
                    and int(shots[0]["tick"])==int(end["tick"]) and float(shots[0]["before"])>float(shots[0]["actual"]),
                    "Native HP does not substantiate boss projectile contact")
        else:
            require(not shots,"Expired/cancelled projectile caused damage")
        counts[kind]+=1
        timing.setdefault(kind,[]).append(int(f["tick"])-int(w["tick"]))
    angles={}
    for (stage,_),rays in fans.items():
        expected={1:[-24,0,24],2:[-38,-18,0,18,38],3:[-42,-21,0,21,42]}[int(stage)]
        headings=[math.degrees(math.atan2(float(w["dy"]),float(w["dx"]))) for w in sorted(rays,key=lambda w:int(w["id"]))]
        middle=headings[len(headings)//2]
        observed=[round((angle-middle+180)%360-180,2) for angle in headings]
        require(len(observed)==len(expected) and all(abs(x-y)<.05 for x,y in zip(observed,expected)),
                "Native barrage directions differ from the stage fan")
        angles[stage]=observed
    return {"warnings":len(warns),"fired":counts,"cancelled":len(cancelled),"stage_fans_degrees":angles,
            "warning_ticks":{k:sorted(set(v)) for k,v in timing.items()},
            "terminal_reasons":{reason:sum(r["reason"]==reason for r in ended.values()) for reason in sorted({r["reason"] for r in ended.values()})}}


def stages(rows):
    spawn=one(rows,"BOSS_SPAWN")
    death=one(rows,"BOSS_DEATH")
    require(spawn["target"]==death["target"] and spawn["model"]==death["model"] and float(spawn["hp"])==float(spawn["max_hp"]),
            "The boss body changed between activation and death")
    phases=events(rows,"BOSS_PHASE")
    changes=[(int(p["from"]),int(p["to"])) for p in phases]
    require(changes in ([(1,2),(2,3)],[(1,3)]),"Duplicate or non-monotone stage transitions")
    threshold_hits=events(rows,"BOSS_THRESHOLD")
    require([r["threshold"] for r in threshold_hits]==["70","35"],"Incorrect stage thresholds")
    for phase in phases:
        limit=.70 if int(phase["to"])==2 else .35
        hp=float(phase["hp"]);maximum=float(phase["max_hp"])
        require(0<hp<=maximum*limit+.02 and phase["_index"]<death["_index"],
                "Stage switched at incorrect HP or after death")
        key=phase["key"]
        strike=one(rows,"DAMAGE_APPLIED",key=key,target=spawn["target"])
        require(abs(float(strike["actual"])-hp)<.02 and int(strike["tick"])==int(phase["tick"]),
                "Stage change lacks its matching native HP loss")
        require(float(strike["before"])>maximum*limit-.02,"Threshold did not cross on this hit")
    strike=one(rows,"DAMAGE_APPLIED",key=death["key"],target=spawn["target"])
    require(float(strike["actual"])<=.01 and int(strike["tick"])==int(death["tick"]),
            "Boss death lacks a fatal native damage receipt")
    require(not [r for r in rows if r["_index"]>death["_index"] and r["event"] in ("BOSS_WARN","BOSS_FIRE","BOSS_PHASE")],
            "New boss hazard or stage change after death")
    keys={r["key"] for r in events(rows,"BOSS_WARN")}
    require(not [r for r in events(rows,"DAMAGE_APPLIED") if r["key"] in keys and r["_index"]>death["_index"]],
            "An outstanding boss projectile hurt a player after death")
    anims=events(rows,"BOSS_ANIM")
    clips={r["clip"] for r in anims}
    require(anims and all(r["target"]==spawn["target"] and r["model"]==spawn["model"] for r in anims)
            and {"idle1","hit","die"}<=clips,"Missing motions or model changed during battle")
    return {"actor":int(spawn["target"]),"model":int(spawn["model"]),"native_animations":sorted(clips),"maximum_hp":float(spawn["max_hp"]),
            "stages":[1]+[b for _,b in changes],"spawn_tick":int(spawn["tick"]),"death_tick":int(death["tick"]),
            "changes":[{"from":int(p["from"]),"to":int(p["to"]),"tick":int(p["tick"]),"hp":float(p["hp"])} for p in phases]}


def native_round_action(rows,action,round_id):
    probe=one(rows,"ROUND_NATIVE_PROBE",source=1,action=action,round=round_id)
    sent=one(rows,"ROUND_INPUT_SENT",source=1,action=action,round=round_id,origin="ui")
    ack=one(rows,"ROUND_INPUT_SYNC",source=1,action=action,round=round_id,origin="ui",accepted=1)
    require(bool(probe["path"]),f"Missing native {action} control")
    ordered(probe,sent,ack)
    return probe


def native_owner(rows,seat,first):
    local=[r for r in rows if r["round"]==first["round"]]
    awards=events(local,"CHOICE_APPLIED",player=seat)
    require(awards and any(".level" in r["batch"] for r in awards),"Missing personal ordinary upgrade")
    require(any(".EV_002" in r["batch"] and r["option"].startswith("AU_") for r in awards),
            "Missing personal seal imprint")
    attunements=events(local,"ATTUNE_APPLIED",player=seat)
    require(attunements and all(r["element"] in ("EL_1","EL_4") for r in attunements),"Missing personal attunement")
    clicks=[]
    for award in awards:
        reward,batch=award["reward"],award["batch"]
        offer=one(local,"CHOICE_OFFER",player=seat,reward=reward,batch=batch)
        sent=one(local,"CHOICE_INPUT_SENT",source=seat,reward=reward,batch=batch,option=award["option"],origin="ui")
        probes=[r for r in events(local,"CHOICE_NATIVE_PROBE",source=seat,touch=0)
                if offer["_index"]<r["_index"]<sent["_index"]]
        require(len(probes)==1 and probes[0]["button"]==probes[0]["resolved"] and
                probes[0]["resolved"] not in ("nil","0") and award["origin"]=="ui","Missing native personal selection")
        sync=one(local,"CHOICE_INPUT_SYNC",source=seat,reward=reward,batch=batch,option=award["option"],
                 accepted=1,reason="applied")
        ordered(offer,probes[0],sent,award,sync)
        clicks.append({"reward":reward,"option":award["option"],"button":probes[0]["resolved"]})
    lock=one(local,"TRAINING_LOCK")
    payload=one(local,"TRAINING_PAYLOAD",player=seat,match=lock["match"])
    require(all(payload[k]==lock[k] for k in ("outcome","reason","ticks","kills","level","xp","total_xp")),
            "Player's result diverged from the locked team result")
    request=one(local,"TRAINING_SAVE_REQUEST",match=lock["match"],player=seat)
    acknowledgements=events(local,"TRAINING_ACK_SENT",match=lock["match"],player=seat,attempt=request["attempt"])
    receipt=one(local,"TRAINING_SAVE",match=lock["match"],player=seat,status="saved",attempt=request["attempt"])
    require(receipt["code"] in ("submitted","already_present"),"Missing accepted native save submission")
    ordered(lock,payload,request,receipt)
    if acknowledgements:
        require(len(acknowledgements)==1 and acknowledgements[0]["code"]==receipt["code"],
                "Duplicate or mismatched owner acknowledgement")
        ordered(request,acknowledgements[0],receipt)
    else:
        require(first["seats"]=="1","Missing local save acknowledgement for a multiplayer seat")
    result=one(local,"TRAINING_PHASE",phase="result")
    require(receipt["_index"]<result["_index"],"Result opened before the owner's save")
    visible=one(local,"BOSS_RESULT_VIEW",seat=seat,visible=1,outcome=lock["outcome"],
                reason=lock["reason"],match=lock["match"],saved="saved",reward=payload["reward"])
    require(visible["title"]=="远征胜利" and result["_index"]<visible["_index"],"Incorrect native result screen")
    bars=events(local,"BOSS_VIEW",seat=seat)
    require(bars and all(r["visible"]=="1" and abs(float(r["ratio"])-float(r["hp"])/float(r["max_hp"]))<.002
                         for r in bars),"Native boss health bar diverged from native HP")
    cues=events(local,"BOSS_ATTACK_CUE",viewer=seat)
    require(cues and all(int(r["sound"]) in {"barrage":{100026,134299890},"tracking":{100007,134299891}}[r["kind"]] for r in cues),
            "Boss attack used an unrecognized audio cue")
    return {"native_card_count":len(clicks),"native_selections":clicks,"attunements":[
        {"spell":r["spell"],"node":int(r["node"]),"element":r["element"]} for r in attunements],
            "personal_kills":int(payload["personal_kills"]),"reward":int(payload["reward"]),
            "receipt_status":receipt["code"],"local_ack_logged":bool(acknowledgements),
            "match":lock["match"],"result_title":visible["title"],
            "visible_boss_stages":sorted({int(r["phase"]) for r in bars}),
            "attack_sounds":sorted({int(r["sound"]) for r in cues}),
            "confirmed_sound_handles":sum(r["native"]=="1" for r in cues),"attack_cues":len(cues)}


def settlement(rows,first):
    r1=[r for r in rows if r["round"]==first["round"]]
    lock=one(r1,"TRAINING_LOCK")
    require(lock["outcome"]=="win" and lock["reason"]=="boss_defeated","Campaign did not end in boss victory")
    require(int(lock["ticks"])>=9600,"Settlement predates the handoff")
    phases=events(r1,"TRAINING_PHASE")
    names=[r["phase"] for r in phases]
    for name in ("prepare","battle","boss","confirm","saving","result"):
        require(names.count(name)==1,f"Missing or repeated round phase {name}")
    require([names.index(s) for s in ("prepare","battle","boss","confirm","saving","result")]==
            sorted(names.index(s) for s in ("prepare","battle","boss","confirm","saving","result")),
            "Incorrect campaign lifecycle")
    after=one(rows,"TRAINING_PHASE",round=int(first["round"])+1,phase="prepare")
    ordered(phases[-1],after)
    return {"reason":lock["reason"],"match":lock["match"],"battle_ticks":int(lock["ticks"]),
            "team_level":int(lock["level"]),"kills":int(lock["kills"]),"total_xp":int(lock["total_xp"]),
            "return_round":int(after["round"]),"phases":names}


def campaign(directory):
    paths=sorted(directory.glob("lua_player*.log"))
    require(len(paths) in (1,2,4),"Expect one, two or four engine logs per room")
    logs={};streams={};owners={}
    for path in paths:
        rows=load(path,"BOSS_TEST")
        host=one(rows,"BOSS_TEST_RUN",type="campaign",seats=len(paths))
        seat=rows[0]["client"]
        require(seat not in logs,"Duplicate native client")
        logs[seat]=rows
        owners[seat]=native_owner(rows,seat,host)
        one(rows,"BOSS_TEST_END",failures=0)
        stream=common_stream(rows)
        fingerprint=hashlib.sha256(json.dumps(stream,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        streams[seat]=fingerprint
    require(set(logs)==set(map(str,range(1,len(paths)+1))) and len(set(streams.values()))==1,
            f"Native roster or shared simulation mismatch: {streams}")
    rows=logs["1"]
    host=one(rows,"BOSS_TEST_RUN",type="campaign",seats=len(logs))
    require(not [r for r in rows if r["event"].startswith(("BOSS_EDGE_","BOSS_FIXTURE_"))],
            "Boundary setup records mixed with a natural campaign")
    one([r for r in rows if r.get("name")=="natural_eight_minutes"],"BOSS_TEST_CASE",**{"pass":1})
    ready=events(rows,"READY",round=host["round"])
    require(ready and all(int(r["players"])==len(logs) for r in ready),"Native room size mismatch")
    native_round_action(rows,"start",host["round"])
    # Y3 records the envelope after reset for a successful return; its probe and
    # request still belong to the original round. The callback uses the old token.
    ret=one([r for r in rows if r["round"]==host["round"]],"ROUND_NATIVE_PROBE",source=1,action="return")
    returned=[r for r in events(rows,"ROUND_INPUT_SYNC",source=1,action="return",origin="ui",accepted=1)
              if r["_index"]>ret["_index"]]
    require(bool(returned),"Host never returned through the native result button")
    settle=settlement(rows,host)
    combat=[r for r in rows if r["round"]==host["round"]]
    segments=events(combat,"EXPEDITION_STAGE")
    require([r["stage"] for r in segments]==["1","2","3","4"] and
            [int(r["tick"]) for r in segments]==[0,2400,4800,7200] and
            events(combat,"XP_PICKUP") and events(combat,"ENEMY_SPAWN"),
            "Campaign lacks all four native field stages, enemies, or XP pickups")
    require(sum(o["personal_kills"] for o in owners.values())==settle["kills"],
            "Individual kill totals do not reconcile to the team lock")
    boss=stages(combat)
    hazards=attacks(combat)
    seal=one(rows,"SEAL_END",round=host["round"],outcome="success")
    require(len(events(rows,"SEAL_BREAK",round=host["round"]))==3 and int(seal["left"])==0,
            "Campaign lacked three genuine seal breaks")
    handoff=one(rows,"EXPEDITION_BOSS_ENTER",round=host["round"],tick=9600)
    ordered(seal,handoff,ret)
    return {"run":rows[0]["run"],"seats":len(logs),"session":ready[0]["session"],
            "shared_events":len(common_stream(rows)),"shared_sha256":streams["1"],
            "owners":owners,"handoff_tick":int(handoff["tick"]),"boss":boss,"attacks":hazards,"result":settle}


def campaigns(directories):
    groups=[campaign(directory) for directory in directories]
    require(len({g["run"] for g in groups})==len(groups) and len({g["session"] for g in groups})==len(groups),
            "Two claimed campaigns reused the same room")
    if len(groups)==3:
        require({g["seats"] for g in groups}=={1,2,4},"Missing an independent 1-, 2-, or 4-seat room")
    return groups


def edge_claim(rows,pause,kind):
    """Verify a real owner click claimed the single award on this clock tick."""
    offer=one(rows,"CHOICE_OFFER",player=1,tick=pause["tick"],kind=kind)
    batch=offer["batch"]
    opened=one(rows,"CHOICE_OPEN",batch=batch)
    award=one(rows,"CHOICE_APPLIED",player=1,batch=batch,origin="ui")
    sent=one(rows,"CHOICE_INPUT_SENT",source=1,reward=award["reward"],option=award["option"],origin="ui")
    closed=one(rows,"CHOICE_CLOSE",batch=batch)
    probe=one([r for r in rows if offer["_index"]<r["_index"]<sent["_index"]],"CHOICE_NATIVE_PROBE",source=1,touch=0)
    require(probe["button"]==probe["resolved"] and probe["resolved"] not in {"nil","0"},"Invalid native choice control")
    frozen=one(rows,"CHOICE_WORLD",tick=pause["tick"],paused=1)
    resumed=one(rows,"CHOICE_WORLD",tick=pause["tick"],paused=0)
    ordered(offer,opened,frozen,probe,sent,award,closed,resumed)
    require(opened["tick"]==award["tick"]==closed["tick"],"Battle clock advanced during owner selection")
    return opened,closed


def tie(rows):
    fatal=one(rows,"BOSS_EDGE_LETHAL",hero_alive=0,boss_alive=0,warnings=0,shots=0)
    key=fatal["key"]
    death=one(rows,"BOSS_DEATH",target=fatal["target"],key=key)
    hit=one(rows,"DAMAGE_APPLIED",target=fatal["target"],key=key)
    lock=one(rows,"TRAINING_LOCK",reason="boss_defeated",outcome="win")
    require(fatal["tick"]==death["tick"]==hit["tick"]==fatal["common_tick"]==lock["tick"] and
            fatal["prior_phase"]==fatal["final_phase"] and float(hit["actual"])==0 and
            not events(rows,"BOSS_THRESHOLD",key=key) and not events(rows,"BOSS_PHASE",key=key),
            "Tie priority, fatal threshold or one-shot death failed")
    hero=one([r for r in rows if r["_index"]<lock["_index"]],"UNIT_DIED",team="hero",target=fatal["player"],tick=fatal["tick"])
    require(hero and not any(r["_index"]>death["_index"] for r in events(rows,"DAMAGE_APPLIED",source=fatal["target"])),
            "Boss damaged a hero after death")
    return {"key":key,"tick":int(fatal["tick"]),"phase":int(fatal["final_phase"]),"previous_hp":float(fatal["prior_hp"]),
            "remaining_hazards":0,"outcome":lock["outcome"],"reason":lock["reason"]}


def edge_run(path):
    if path.is_dir():
        matches=list(path.glob("lua_player*.log"))
        require(len(matches)==1,"Edge fixture expects a single native engine")
        path=matches[0]
    rows=load(path,"BOSS_TEST")
    # The engine's envelope uses event/mode too; retain these two payload values by position.
    raw=path.read_text(encoding="utf-8-sig").splitlines()
    for r in rows:
        if r["event"] in ("BOSS_FIELD_CLEARED","BOSS_EDGE_PROBE"):
            k="event" if r["event"]=="BOSS_FIELD_CLEARED" else "mode"
            r["prior_seal" if k=="event" else "side"]=re.findall(r"\b"+k+r"=([^\s]+)",raw[r["_index"]-1])[-1]
    fixture=one(rows,"BOSS_TEST_RUN",type="edges",seats=1)
    summary=one(rows,"BOSS_TEST_END",failures=0)
    sounds={}
    for kind,native,source in (("barrage",134299890,100026),("tracking",134299891,100007)):
        cues=events(rows,"BOSS_ATTACK_CUE",kind=kind)
        require(cues and all(r["sound"]==str(native) and r["native"]=="1" and r["path"]=="3d" for r in cues),
                "Native 3D audio handle missing in this edge run")
        sounds[kind]={"sound_object_id":native,"source_asset_id":source,"native_3d_instances":len(cues)}
    a=[r for r in rows if r["round"]==fixture["round"]]
    b=[r for r in rows if int(r["round"])==int(fixture["round"])+1]
    setup=one(a,"BOSS_EDGE_SETUP",seals=3)
    require(int(setup["drops"])>0,"Handoff lacked native XP drops")
    clear=one(a,"BOSS_FIELD_CLEARED",tick=9600,prior_seal="active",seals=3)
    require(int(clear["enemies"])>=1 and int(clear["pending"])>=1,"Handoff lacked an old enemy or unclaimed upgrade")
    ending=one(a,"SEAL_END",tick=9600,outcome="boss",left=3)
    removed=events(a,"SEAL_REMOVED",tick=9600,reason="boss")
    require({s["actor"] for s in events(a,"SEAL_SPAWN")}=={r["target"] for r in removed} and len(removed)==3
            and all(ending["_index"]<r["_index"]<clear["_index"] for r in removed),"Old seal actors were not released")
    opened,closed=edge_claim(a,clear,"level")
    spawn=one(a,"BOSS_SPAWN")
    require(opened["_index"]<spawn["_index"] and clear["_index"]<closed["_index"]<spawn["_index"] and
            spawn["tick"]=="9600","Boss started before the old field and its reward were cleared")
    for name in ("old_field_and_guide_removed","reward_holds_entry","edge_boss_1"):
        one([r for r in a if r.get("name")==name],"BOSS_TEST_CASE",**{"pass":1})
    ranges={}
    for direction in ("inside","outside"):
        probe=one(a,"BOSS_EDGE_PROBE",side=direction)
        key=probe["key"]
        w=one(a,"BOSS_WARN",key=key,kind="barrage")
        f=one(a,"BOSS_FIRE",key=key)
        end=one(a,"BOSS_SHOT_END",key=key)
        px,py=float(probe["x"])-float(w["x"]),float(probe["y"])-float(w["y"])
        dx,dy=float(w["dx"]),float(w["dy"])
        along=px*dx+py*dy; distance=abs(py*dx-px*dy); radius=float(w["radius"])
        require(0<along<float(w["span"]) and abs(distance-abs(float(probe["offset"])))<.02,
                "Actual player position and finite warned ray disagree")
        hp=events(a,"DAMAGE_APPLIED",key=key,target=probe["player"])
        case="boss_barrage_"+("inner" if direction=="inside" else "outer")+"_edge"
        checked=one([r for r in a if r.get("name")==case],"BOSS_TEST_CASE",**{"pass":1})
        if direction=="inside":
            require(distance<=radius and end["reason"]=="hit" and len(hp)==1 and
                    abs(float(probe["hp"])-float(hp[0]["actual"])-float(w["damage"]))<.02,"Missed inner edge")
        else:
            require(distance>radius and (int(checked["tick"])-int(f["tick"]))*float(w["speed"])>along+radius and
                    not [r for r in hp if int(r["tick"])<=int(checked["tick"])],"Outer edge incorrectly dealt damage")
            if hp:
                contact=one(a,"HIT_RESOLVED",key=key)
                require(math.hypot(float(contact["x"])-float(probe["x"]),float(contact["y"])-float(probe["y"]))>radius,
                        "Later contact happened at the supposedly safe original position")
        ranges[direction]={"key":key,"axis_distance_cm":round(distance,3),"radius_cm":radius,
                           "along_cm":round(along,3),"fire_tick":int(f["tick"]),"edge_checked_tick":int(checked["tick"]),
                           "damage_at_original_position":sum(float(h["amount"]) for h in hp if int(h["tick"])<=int(checked["tick"])),
                           "terminal_tick":int(end["tick"]),"terminal_reason":end["reason"]}
    paused={}
    for point in ("warning","projectile"):
        p=one(a,"BOSS_PAUSE_PROBE",point=point)
        require(p["start"]==p["finish"]==p["tick"] and p["x"]==p["after_x"] and p["y"]==p["after_y"],
                "Boss attack moved during paused control frames")
        paused[point]={"origin":p["origin"],"tick":int(p["tick"]),"key":p["key"],"position":[float(p["x"]),float(p["y"])]}
    p=one(a,"BOSS_PAUSE_PROBE",point="projectile",origin="attune")
    opened,closed=edge_claim(a,p,"attune")
    ordered(opened,p,closed)
    key=p["key"]
    fired=one(a,"BOSS_FIRE",key=key,kind="tracking")
    turned=one(a,"BOSS_TRACK_PROBE",key=key)
    expired=one(a,"BOSS_SHOT_END",key=key,reason="target_invalid",hit=0)
    lifetimes=one(a,"BOSS_ATTACK_CHECK_END")
    require(turned["life"]==lifetimes["old_life"] and int(lifetimes["life"])>int(turned["life"]) and
            abs(float(turned["dx"])*float(fired["dy"])-float(turned["dy"])*float(fired["dx"]))>.05 and
            not events(a,"DAMAGE_APPLIED",key=key),"Lost tracking target remained hazardous or did not turn")
    ordered(fired,p,closed,turned,expired)
    skip=one(b,"BOSS_EDGE_SKIP")
    key=skip["key"]
    cross=one(b,"DAMAGE_APPLIED",key=key,target=skip["target"])
    thr=events(b,"BOSS_THRESHOLD")
    change=one(b,"BOSS_PHASE",key=key)
    require(skip["from"]==change["from"]=="1" and skip["to"]==change["to"]=="3" and
            [r["threshold"] for r in thr]==["70","35"] and all(r["key"]==key and r["tick"]==change["tick"] for r in thr)
            and float(cross["before"])>.70*float(skip["max_hp"]) and float(cross["actual"])<.35*float(skip["max_hp"]),
            "One native hit did not cross both thresholds with a single transition")
    cancelled=skip["warnings"].split(","); retained=skip["surviving"].split(",")
    for k in cancelled:
        cx=one(b,"BOSS_WARN_CANCEL",key=k,tick=change["tick"])
        require(not events(b,"BOSS_FIRE",key=k) and cx["_index"]<skip["_index"],"Old windup fired after stage change")
    for k in retained:
        flight=one(b,"BOSS_FIRE",key=k); terminal=one(b,"BOSS_SHOT_END",key=k)
        require(flight["_index"]<change["_index"]<terminal["_index"],"Existing shot lost at transition")
    motion=events(b,"BOSS_EDGE_FLIGHT")
    require(motion and all(r["key"] in retained and math.hypot(float(r["before_x"])-float(r["x"]),
            float(r["before_y"])-float(r["y"]))>1 for r in motion),"No continuing native motion")
    return {"run":fixture["run"],"fixture_cases":int(summary["cases"]),"audio":sounds,"handoff":{
        "tick":9600,"unbroken_seals":int(clear["seals"]),"removed_seal_actors":[int(r["target"]) for r in removed],
        "old_enemies":int(clear["enemies"]),
        "owed_batches":int(clear["pending"]),"awards_before_boss":len(events(a,"CHOICE_APPLIED",tick=9600))},
        "barrage_boundary":ranges,"pauses":paused,"tracking":{"key":p["key"],"old_life":int(lifetimes["old_life"]),
        "new_life":int(lifetimes["life"]),"end":expired["reason"]},
        "threshold_skip":{"key":key,"tick":int(change["tick"]),"before":float(cross["before"]),"after":float(cross["actual"]),
        "cancelled_pending":cancelled,"surviving_in_flight":retained},"ties":[tie(a),tie(b)],
        "attacks_by_round":[attacks(a),attacks(b)]}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    inputs=parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--room",action="append",type=Path)
    inputs.add_argument("--edges",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    result={"passed":True,"edges":edge_run(args.edges)} if args.edges else {
        "passed":True,"campaigns":campaigns(args.room)}
    data=json.dumps(result,ensure_ascii=False,indent=2)+"\n"
    if args.out: args.out.write_text(data,encoding="utf-8")
    else: print(data,end="")


if __name__=="__main__":
    main()

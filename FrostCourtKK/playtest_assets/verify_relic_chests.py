"""Replay Y3 chest collisions, per-seat entitlement and the order of real parent/child rewards."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify_build import load
from verify_imprint import events, one, ordered, require


def case(rows,prefix,name):
    return one([r for r in rows if r.get("name")==name],prefix+"_CASE",**{"pass":1})


def native_pick(rows,seat,reward):
    applied=one(rows,"CHOICE_APPLIED",player=seat,reward=reward,origin="ui")
    match=dict(source=seat,reward=reward,batch=applied["batch"])
    sent=one(rows,"CHOICE_INPUT_SENT",origin="ui",option=applied["option"],**match)
    ack=one(rows,"CHOICE_INPUT_SYNC",origin="ui",option=applied["option"],accepted=1,reason="applied",**match)
    touches=[r for r in events(rows,"CHOICE_NATIVE_PROBE",**match) if r["_index"]<sent["_index"]]
    require(touches and touches[-1]["button"]==touches[-1]["resolved"] and touches[-1]["path"],"Missing resolved native card touch")
    ordered(touches[-1],sent,applied,ack)
    return applied


def physical_room(rows,seat):
    boxes=["ob014_1","ob014_2"]
    entries=[one(rows,"CHEST_SPAWN",id=id_,hp=16,object="OB_014",radius=60,open_radius=120) for id_ in boxes]
    require(len(events(rows,"CHEST_SPAWN"))==2 and len(events(rows,"CHEST_END"))==2 and len(events(rows,"CHEST_HIT"))==3,
            "Unexpected spawn, hit or interaction count")
    hits=[]
    for stage,id_,before,after,players in (("nonlethal",boxes[0],16,8,2),("weaken",boxes[1],16,8,0),("lethal",boxes[1],8,0,2)):
        setup=one(rows,"CHEST_CONTACT_SETUP",stage=stage,chest=id_,entrants=players,hp=before)
        hit=one(rows,"CHEST_HIT",id=id_,source=setup["source"],kind="EN_005",before=before,hp=after,damage=8)
        shot=hit["shot"]
        warn=one(rows,"SPIT_WARN",key=shot)
        fired=one(rows,"SPIT_FIRE",key=shot,speed=24)
        end=one(rows,"SPIT_END",key=shot,reason="chest")
        require(setup["expected_tick"]==hit["tick"]==end["tick"] and int(hit["tick"])==int(setup["tick"])+1,
                "Collision and entrants were not on the same simulation tick")
        ordered(warn,fired,setup,hit,end)
        hits.append(hit)
    require(len({r["shot"] for r in hits})==3,"Replayed projectile")
    opened=one(rows,"CHEST_END",id=boxes[0],outcome="opened",opener=1,hp=8)
    destroyed=one(rows,"CHEST_END",id=boxes[1],outcome="destroyed",opener=0,hp=0)
    require(opened["tick"]==hits[0]["tick"] and destroyed["tick"]==hits[2]["tick"],"Opening arbitration occurred on another tick")
    ordered(entries[0],hits[0],opened,entries[1],hits[1],hits[2],destroyed)
    fact=one(rows,"RELIC_CHEST_QUEUED",chest=boxes[0],opener=1)
    require(fact["tick"]==opened["tick"] and len(events(rows,"RELIC_CHEST_QUEUED"))==1,"Destroyed or duplicate chest emitted a fact")
    require(len(events(rows,"RELIC_ACQUIRED"))==2 and len(events(rows,"RELIC_REWARD_QUEUED"))==2,"Wrong reward count")
    panel=one(rows,"RELICCHEST_PANEL",stage="reward",seat=seat,chest=boxes[0],cards="RL_004,RL_005,RL_014")
    native_pick(rows,seat,panel["reward"])
    one(rows,"RELIC_ACQUIRED",player=seat,chest=boxes[0],option="RL_004" if seat==1 else "RL_005")
    require(case(rows,"RELICCHEST","duplicate_open")["reason"]=="duplicate_chest","Duplicate interaction not rejected")
    return {"opening_tick":int(opened["tick"]),"destruction_tick":int(destroyed["tick"]),"hits":[int(h["hp"]) for h in hits]}


def queue_room(rows,seat):
    boxes=[f"ob014_{i}" for i in range(1,5)]
    batches=[f"r1.chest.{id_}" for id_ in boxes]
    awards=[("RL_005","RL_004"),("RL_014","RL_005"),(None,"RL_014"),(None,None)]
    require(len(events(rows,"CHEST_SPAWN"))==len(events(rows,"CHEST_END"))==len(events(rows,"RELIC_CHEST_QUEUED"))==4,"Missing/duplicate chest")
    require(len(events(rows,"RELIC_ACQUIRED"))==5 and len(events(rows,"RELIC_REWARD_QUEUED"))==8,"Wrong total number of rewards")
    local=[]
    for i,(chest,batch) in enumerate(zip(boxes,batches)):
        spawn=one(rows,"CHEST_SPAWN",id=chest)
        end=one(rows,"CHEST_END",id=chest,outcome="opened")
        fact=one(rows,"RELIC_CHEST_QUEUED",chest=chest,batch=batch)
        queued=one(rows,"RELIC_REWARD_QUEUED",player=seat,chest=chest,batch=batch)
        ordered(spawn,end,fact,queued)
        expected=awards[i][seat-1]
        reward=queued["reward"]
        if expected:
            pick=native_pick(rows,seat,reward)
            require(pick["option"]==expected,"Wrong owned relic")
            one(rows,"RELIC_ACQUIRED",player=seat,reward=reward,chest=chest,option=expected)
            local.append(expected)
        else:
            reason=one(rows,"CHOICE_UNAVAILABLE",player=seat,batch=batch,kind="relic")["reason"]
            require(reason==("filtered_empty" if seat==1 else "relic_empty") and not events(rows,"CHOICE_APPLIED",player=seat,reward=reward),
                    "Empty chest paid the wrong seat")
    require(len(local)==len(set(local)) and not events(rows,"CHOICE_OPEN",batch=batches[3]),"Duplication or empty dialog")
    purchase=one(rows,"META_UI_SYNC",player=1,action="buy_banish",accepted=1)
    ban=one(rows,"CHOICE_BANISHED",player=1,pool="relic",option="RL_004",before=1,after=0)
    ack=one(rows,"CHOICE_CARD_ACTION_SYNC",source=1,action="banish",option="RL_004",accepted=1,reason="banished")
    ordered(purchase,ban,ack)
    initial=one(rows,"CHESTREWARDS_PANEL",seat=seat,stage="open",cards="RL_004,RL_005,RL_014")
    changed=one(rows,"CHESTREWARDS_PANEL",seat=seat,stage="after_banish")
    following=one(rows,"CHESTREWARDS_PANEL",seat=seat,stage="next")
    require(changed["cards"]==("RL_005,RL_014" if seat==1 else initial["cards"]) and
            following["cards"]==("RL_014" if seat==1 else "RL_005,RL_014")
            and int(changed["revision"])-int(initial["revision"])==(1 if seat==1 else 0),"Scope of banishment or ownership incorrect")
    for number,level,stage in ((2,2,"third"),(3,3,"fourth")):
        setup=one(rows,"CHEST_QUEUE_SETUP",stage=stage)
        event=one(rows,"RELIC_CHEST_QUEUED",chest=boxes[number])
        exp=one(rows,"XP_LEVEL",level=level)
        require(setup["expected_tick"]==event["tick"]==exp["tick"],"XP and opening did not coincide")
        if stage=="third":
            require(one(rows,"SPORE_END",outcome="success")["tick"]==event["tick"],"Nightspore success did not coincide")
    level2=one(rows,"CHOICE_CLOSE",batch="r1.level2")
    spore=one(rows,"CHOICE_OPEN",batch="r1.EV_001")
    spore_done=one(rows,"CHOICE_CLOSE",batch="r1.EV_001")
    third=one(rows,"CHOICE_OPEN",batch=batches[2],seats="2")
    ordered(level2,spore,spore_done,third)
    new=one(rows,"CHOICE_APPLIED",batch="r1.level3",player=1,option="SP_007")
    child=one(rows,"SPELL_UPGRADE_QUEUED",parent=new["reward"],spell="SP_007")
    upgraded=one(rows,"CHOICE_APPLIED",player=1,reward=child["reward"],option="SP_007_SIZE")
    level3=one(rows,"CHOICE_CLOSE",batch="r1.level3")
    skipped=one(rows,"CHOICE_UNAVAILABLE",player=seat,batch=batches[3])
    attune=one(rows,"ATTUNE_APPLIED",player=2,node=7,element="EL_1")
    ordered(new,child,upgraded,level3,skipped,attune)
    effects={}
    for stage,armor,heal in (("third",2 if seat==1 else 12,10 if seat==1 else 0),("fourth",3 if seat==1 else 13,10)):
        stats=case(rows,"CHESTREWARDS",f"{stage}_effects_{seat}")
        require(int(stats["armor"])==armor and abs(float(stats["heal"])-heal)<.02,"Wrong armor or healing")
        effects[stage]={"armor":int(stats["armor"]),"health_restored":float(stats["heal"])}
    return {"acquired":local,"same_tick_third_box":int(spore["tick"]),"same_tick_fourth_box":int(level3["tick"]),"effects":effects}


def verify(folder,suite):
    folder=Path(folder)
    logs=sorted(folder.glob("lua_player??_*.log"))
    require(len(logs)==2,"Two independent native player logs required")
    prefix=suite.upper()
    shared={"CHEST_SPAWN","CHEST_HIT","CHEST_END","SPIT_FIRE","SPIT_END","CHOICE_OPEN","CHOICE_CLOSE","CHOICE_OFFER",
            "CHOICE_UNAVAILABLE","RELIC_CHEST_QUEUED","RELIC_REWARD_QUEUED","RELIC_ACQUIRED","CHOICE_BANISHED","CHOICE_APPLIED",
            "CHOICE_CARD_ACTION_SYNC","SPORE_END","XP_LEVEL","ATTUNE_APPLIED",prefix+"_CASE",prefix+"_END"}
    prior=None
    owners={}
    for seat,path in enumerate(logs,1):
        rows=load(path,prefix)
        require(rows[0]["run"]==folder.name and rows[0]["client"]==str(seat),"Mismatched room/seat")
        ready=one(rows,"READY",players=2,roster="1,2")
        peers=tuple(one(rows,"PEER",source=id_)["token"] for id_ in (1,2))
        require(len(set(peers))==2,"Missing peer handshake")
        cases=events(rows,prefix+"_CASE")
        end=one(rows,prefix+"_END",owners=2,failures=0)
        require(len(cases)==int(end["cases"]) and all(r["pass"]=="1" for r in cases),"Missing native case")
        owners[seat]=(physical_room if suite=="relicchest" else queue_room)(rows,seat)
        sync=[{k:v for k,v in r.items() if k not in ("client","_index")} for r in rows if r["event"] in shared]
        current=ready["session"],peers,sync
        require(prior is None or current==prior,"Different clients or authoritative events")
        prior=current
    return {"passed":True,"room":folder.name,"suite":suite,"cases_per_seat":len(cases),"matching_events":len(sync),"owners":owners}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=("relicchest","chestrewards"))
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    result=json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2)
    if args.out:
        args.out.write_text(result+"\n",encoding="utf-8")
    print(result)

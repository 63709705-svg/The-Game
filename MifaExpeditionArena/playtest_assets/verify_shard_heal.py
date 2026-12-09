"""Reconstruct RL_018 healing from native acquisition, enemy drops, Y3 random rolls, HP and shared XP."""
import argparse
import json
from math import hypot, isclose
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_relic_chests import native_pick
from verify_relic_catalog import catalog


ITEM = "RL_018"
SHARED = set("""READY PEER RELIC_POOL CHOICE_APPLIED CHOICE_INPUT_SYNC RELIC_ACQUIRED XP_ORB_DROP XP_ATTRACT
XP_PICKUP XP_TEAM RELIC_SHARD_HEAL SHARD_HEAL_START SHARD_HEAL_EXPECT SHARD_HEAL_RESULT SHARD_HEAL_REPLAY
SHARD_HEAL_SEEDS SHARD_HEAL_CATALOG SHARD_HEAL_CHEST_SEED CHEST_SPAWN CHEST_END""".split())


def close(a, b):
    return isclose(float(a), float(b), abs_tol=.015)


def chest_claims(rows, seat, size):
    eligible = catalog(rows, "SHARD_HEAL_CATALOG", 6, size)
    held = set()
    for box in events(rows, "CHEST_SPAWN"):
        chest = box["id"]
        require(box["source"] == "natural", "Unexpected extra or fixture chest")
        opened = one(rows, "CHEST_END", id=chest, source="natural", outcome="opened")
        pool = one(rows, "RELIC_POOL", player=seat, chest=chest, source="natural", seats=size)
        panel = one(rows, "SHARD_HEAL_PANEL", player=seat, chest=chest, reward=pool["reward"], options=pool["options"])
        picked = native_pick(rows, seat, pool["reward"])
        grant = one(rows, "RELIC_ACQUIRED", player=seat, reward=pool["reward"], origin="choice", option=picked["option"], chest=chest)
        require(set(pool["pool"].split(",")) == eligible-held and picked["option"] in panel["options"].split(",")
                and picked["option"] == panel["pick"], "Wrong catalog, repeated relic or simulated acquisition")
        ordered(box, opened, pool, panel, picked, grant)
        held.add(picked["option"])
    return one(rows, "RELIC_ACQUIRED", player=seat, origin="choice", option=ITEM)


def inspect(rows, viewer, size):
    stages = ["nonowner", "hit", "miss", "cap", "full"] if size == 1 else ["nonowner", "tie", "nearer", "miss"]
    winners = [1]*5 if size == 1 else [2,1,2,1]
    gain_for = {"nonowner":0,"hit":1,"miss":0,"full":0,"cap":.5,"tie":1,"nearer":1}
    acquired = chest_claims(rows, viewer, size)
    seeds = one(rows, "SHARD_HEAL_SEEDS", expected_hit=15, expected_miss=16)
    require(seeds["hit"] != seeds["miss"], "Boundary rolls require different reproducible seeds")
    require(len(events(rows,"XP_ORB_DROP")) == len(events(rows,"XP_PICKUP")) == len(events(rows,"XP_TEAM")) == len(stages)
            and len(events(rows,"RELIC_SHARD_HEAL")) == len(stages)-1, "Unexpected shard, healing draw or experience credit count")
    samples = {}
    notices = 0
    for index, (stage,winner) in enumerate(zip(stages,winners)):
        face = 16 if stage=="miss" else 15
        start = one(rows,"SHARD_HEAL_START",stage=stage,seat=viewer,winner=winner)
        orb = start["shard"]
        expect = one(rows,"SHARD_HEAL_EXPECT",stage=stage,shard=orb,player=winner,face=face,
                     seed=seeds["miss" if face==16 else "hit"])
        held = bool(int(start["held"]))
        require(held == (acquired["_index"] < start["_index"]), "Fixture ownership disagrees with actual relic award time")
        drop = one(rows,"XP_ORB_DROP",id=orb,source=start["source"],kind="EN_001",amount=4)
        attraction = one(rows,"XP_ATTRACT",id=orb,player=winner,count=size,contenders="1" if size==1 else "1,2")
        picked = one(rows,"XP_PICKUP",id=orb,player=winner,count=size,contenders=attraction["contenders"],amount=4)
        xp = one(rows,"XP_TEAM",id=orb,player=winner,gained=4,total=4*(index+1))
        require(int(picked["tick"])-int(attraction["tick"])==6 and int(picked["tick"])==int(xp["tick"]),
                "Reward did not arrive after the standard six-tick shard flight")
        require(close(hypot(float(attraction["target_x"])-float(attraction["x"]),
                            float(attraction["target_y"])-float(attraction["y"])),140 if stage=="tie" or stage=="miss" and size==2 else 90),
                "Actual attraction positions do not match the designated contest")
        if size==2:
            contender = one(rows,"SHARD_HEAL_REPLAY",shard=orb,stage=stage,phase="contested",seat=3-winner,accepted=0,reason="another_collector")
            ordered(start,contender,attraction)
            distances = [int(one(rows,"SHARD_HEAL_START",stage=stage,seat=p)["distance"]) for p in (1,2)]
            require(distances == ([140,140] if stage in ("tie","miss") else [190,90]), "Wrong near/tied claim setup")
        flying = one(rows,"SHARD_HEAL_REPLAY",shard=orb,stage=stage,seat=viewer,phase="flying",accepted=0,reason="in_flight")
        duplicate = one(rows,"SHARD_HEAL_REPLAY",shard=orb,stage=stage,seat=viewer,phase="settled",accepted=0,reason="gone")
        result = one(rows,"SHARD_HEAL_RESULT",stage=stage,seat=viewer,shard=orb,
                     xp_before=4*index,xp_after=4*(index+1))
        ordered(drop,start,attraction,flying,expect,picked,xp,duplicate,result)
        gain = gain_for[stage]
        expected_local = gain if winner==viewer else 0
        require(close(result["before"],start["before"]) and close(result["gain"],expected_local)
                and close(float(result["after"])-float(start["before"]),expected_local),
                "Actual owner and teammate HP changes disagree with the verdict")
        decisions = events(rows,"RELIC_SHARD_HEAL",shard=orb)
        if stage=="nonowner":
            require(not decisions and not int(one(rows,"SHARD_HEAL_START",seat=winner,stage=stage)["held"]),
                    "A non-owner drew or healed")
        else:
            heal = one(rows,"RELIC_SHARD_HEAL",shard=orb,player=winner,roll=face,chance=15,
                       hit=int(face<=15),seed=expect["seed"])
            winner_start = one(rows,"SHARD_HEAL_START",seat=winner,stage=stage)
            require(len(decisions)==1 and int(winner_start["held"])==1 and close(heal["max"],winner_start["max"])
                    and close(heal["before"],winner_start["before"]) and close(heal["restored"],gain)
                    and close(heal["after"],float(heal["before"])+gain), "Wrong independent seeded verdict")
            ordered(picked,heal,xp)
        visible = events(rows,"SHARD_HEAL_NOTICE",orb=orb)
        require(len(visible)==int(expected_local>0) and all(r["viewer"]==str(viewer) and close(r["amount"],expected_local) for r in visible),
                "Local notice appeared for another seat, on a miss, or on a capped full-health hit")
        notices+=len(visible)
        samples[stage]={"shard":orb,"collector":winner,"roll":face if decisions else None,"seed":int(expect["seed"]),
                        "owner_hp_gain":gain,"viewer_hp_before":float(start["before"]),"viewer_hp_after":float(result["after"]),
                        "shared_xp_total":int(xp["total"]),"roll_count":len(decisions),"local_notice_count":len(visible),
                        "replay_in_flight":flying["reason"],"replay_after_arrival":duplicate["reason"],
                        "flight_ticks":int(picked["tick"])-int(attraction["tick"])}
        if size==2:
            samples[stage]["losing_seat_request"]=contender["reason"]
    require(len(events(rows,"SHARD_HEAL_NOTICE"))==notices, "Unmatched healing notice")
    return {"natural_relic_chest":acquired["chest"],"actual_rolls":len(stages)-1,"owner_notices":notices,"cases":samples}


def verify(folder, suite):
    folder=Path(folder)
    size=1 if suite=="shardhealsolo" else 2
    logs=sorted(folder.glob("lua_player??_*.log"))
    require(len(logs)==size,"Wrong client log count")
    prior,owners=None,{}
    for seat,path in enumerate(logs,1):
        prefix=suite.upper()
        rows=load(path,prefix)
        require(rows[0]["run"]==folder.name and rows[0]["client"]==str(seat) and not events(rows,"CHEST_FIXTURE_POOL"),"Wrong room, seat or catalog")
        one(rows,"READY",players=size,roster="1" if size==1 else "1,2")
        for p in range(1,size+1):
            one(rows,"PEER",source=p)
        end=one(rows,prefix+"_END",owners=size,failures=0)
        cases=events(rows,prefix+"_CASE")
        require(len(cases)==int(end["cases"]) and all(r["pass"]=="1" for r in cases),"Incomplete native checks")
        owners[seat]=inspect(rows,seat,size)
        sync=[{k:v for k,v in r.items() if k not in {"_index","client"}} for r in rows if r["event"] in SHARED|{prefix+"_END",prefix+"_CASE"}]
        require(prior is None or prior==sync,"Clients disagree on authoritative events")
        prior=sync
    return {"passed":True,"suite":suite,"room":folder.name,"cases_per_seat":len(cases),"authoritative_events":len(sync),"owners":owners}


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("suite",choices=("shardhealsolo","shardhealpair"))
    ap.add_argument("folder",type=Path)
    ap.add_argument("--out",type=Path)
    args=ap.parse_args()
    output=json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2)
    if args.out:
        args.out.write_text(output+"\n",encoding="utf-8")
    print(output)

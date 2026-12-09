"""Reconcile native potion drops, physical pickups, per-hero HP and dodge healing in one Y3 room."""
import argparse
import json
from math import hypot, isclose
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_potion_dodge import verify as verify_dodge
from verify_native_relic_pools import check_pools


SIZES = {"potionsolo": 1, "potionpair": 2, "potiontrio": 3}
SHARED = set("""POTION_ROLL POTION_DROP POTION_PICKUP POTION_SHARE POTION_MAX POTION_TEST_DEATH
    POTION_TEST_BEFORE POTION_TEST_AFTER POTION_TEST_WALK POTION_TEST_REQUEST POTION_TEST_RESTART POTION_TEST_DISTANCE
    RELIC_POOL RELIC_SCROLL_BONUS RELIC_ACQUIRED DODGE_HEAL_PROBE RELIC_DODGE_HEAL
    DODGE_HEAL_REPLAY HIT_DODGED CHOICE_APPLIED TRAINING_LOCK""".split())


def close(actual, expected):
    require(isclose(float(actual), float(expected), abs_tol=.002), f"Unexpected {actual}, expected {expected}")


def draw(seed, round_id, actor, life):
    h = (seed ^ (round_id * 0x9e3779b9) ^ (actor * 0x85ebca6b) ^ life) & 0xffffffff
    h = ((h ^ (h >> 16)) * 0x7feb352d) & 0xffffffff
    h = ((h ^ (h >> 15)) * 0x846ca68b) & 0xffffffff
    return ((h ^ (h >> 16)) % 1000) + 1


def inspect(rows, size):
    stages = ["miss", "walk"] + (["shared"] if size > 1 else []) + ["tie"] + (["nearer"] if size > 1 else []) + ["full"]
    require([r["stage"] for r in events(rows, "POTION_TEST_DEATH")] == stages, "Missing controlled kill")
    results = {}
    for case in events(rows, "POTION_TEST_DEATH"):
        stage = case["stage"]
        actor = case["actor"]
        id_ = f"r1.e{actor}.l{case['life']}.potion"
        death = one(rows, "UNIT_DIED", target=actor, life=case["life"], team="enemy")
        shard = one(rows, "XP_ORB_DROP", id=id_.removesuffix(".potion"), source=actor)
        roll = one(rows, "POTION_ROLL", id=id_, source=actor, killer=1, chance=55)
        expected_roll = draw(int(case["seed"]), 1, int(actor), int(case["life"]))
        require(expected_roll == int(case["face"]) == int(roll["roll"]) and case["seed"] == roll["seed"], "Drop RNG mismatch")
        ordered(case, death, shard, roll)
        require(not events(rows,"XP_TEAM",id=id_), "Potion gave shard experience")
        if stage == "miss":
            require(roll["hit"] == "0" and expected_roll == 56 and not events(rows, "POTION_DROP", id=id_), "Missed roll made a potion")
            continue
        item = one(rows, "POTION_DROP", id=id_, source=actor, art="FX-193", base=20, radius=96)
        winner = 2 if stage == "nearer" else 1
        p = one(rows, "POTION_PICKUP", id=id_, player=winner)
        ordered(roll, item, p)
        require(roll["hit"] == "1" and expected_roll == 55 and int(p["tick"]) > int(item["tick"]), "Pickup on wrong roll or time")
        contested = size > 1 and stage in ("tie", "nearer", "shared")
        require(p["contenders"] == ("1,2" if contested else str(winner)), "Wrong contenders")
        if contested:
            ds = [one(rows, "POTION_TEST_DISTANCE", id=id_, seat=i) for i in (1,2)]
            distances = [hypot(float(d["x"])-float(d["bx"]),float(d["y"])-float(d["by"])) for d in ds]
            require(max(distances)<96 and ((distances[1]<distances[0]) if stage=="nearer" else distances[0]==distances[1]),"Contenders had wrong distances")
            rejected = one(rows, "POTION_TEST_REQUEST", id=id_, phase="contested", seat=3-winner, ok=0, reason="another_collector")
            accepted = one(rows, "POTION_TEST_REQUEST", id=id_, phase="accept", seat=winner, ok=1, reason="picked")
            ordered(rejected, p, accepted)
            require(rejected["tick"] == p["tick"] == accepted["tick"], "Contest did not occur on one tick")
        if stage == "walk":
            full=one(rows,"POTION_TEST_REQUEST",id=id_,phase="full_without_growth",reason="no_collector",ok=0)
            ordered(item,full,p)
            w = one(rows, "POTION_TEST_WALK", id=id_)
            x0,y0,x1,y1,x,y=map(float,(w["x0"],w["y0"],w["x1"],w["y1"],w["x"],w["y"]))
            require(hypot(x0-x,y0-y)>96 and hypot(x1-x,y1-y)<=96.1 and hypot(x1-x0,y1-y0)>90, "No actual movement into radius")
        initial = [one(rows, "POTION_TEST_BEFORE", id=id_, seat=i) for i in range(1,size+1)]
        final = [one(rows, "POTION_TEST_AFTER", id=id_, seat=i) for i in range(1,size+1)]
        for i,a in enumerate(initial,1):
            expected_share=size>1 and stage!="walk" and (i==1 or (size==3 and i==2))
            expected_grow=i==1 and stage in ("tie","nearer","full")
            require((a["share"],a["grow"])==(str(int(expected_share)),str(int(expected_grow))),"Unexpected held relics "+stage)
        initial_winner = initial[winner-1]
        gain = min(20.,float(initial_winner["max"])-float(initial_winner["hp"]))
        close(p["before"],initial_winner["hp"]);close(p["max"],initial_winner["max"]);close(p["restored"],gain)
        share = initial_winner["share"]=="1"
        grows = initial_winner["grow"]=="1"
        shares = events(rows, "POTION_SHARE", id=id_)
        maximum = events(rows, "POTION_MAX", id=id_)
        expected_others = set(range(1,size+1))-{winner} if share else set()
        require({int(s["ally"]) for s in shares}==expected_others and len(shares)==len(expected_others), "Repeated or missing sharing")
        require(len(maximum)==int(grows),"Unexpected or repeated max HP change")
        for s in shares:
            i=int(s["ally"])-1
            ordered(p,s)
            require(s["player"]==str(winner) and s["ally"]!=s["player"],"Recursive or transferred share")
            close(s["requested"],gain/2);close(s["before"],initial[i]["hp"])
            close(s["restored"],min(gain/2,float(initial[i]["max"])-float(initial[i]["hp"])))
        if grows:
            m=maximum[0]
            require(m["player"]==str(winner),"Wrong max HP owner")
            close(m["before"],initial_winner["max"]);close(m["gain"],40);close(m["hp_before"],p["after"]);close(m["hp_after"],p["after"])
            ordered(p,m)
            for s in shares:ordered(s,m)
        per_seat=[]
        for i,(a,b) in enumerate(zip(initial,final),1):
            replay=one(rows,"POTION_TEST_REQUEST",id=id_,phase="replay",seat=i,ok=0,reason="gone")
            ordered(p,replay,b)
            delta=gain if i==winner else min(gain/2,float(a["max"])-float(a["hp"])) if share else 0
            close(float(b["hp"])-float(a["hp"]),delta)
            close(float(b["max"])-float(a["max"]),40 if grows and i==winner else 0)
            per_seat.append({"seat":i,"hp_before":float(a["hp"]),"hp_after":float(b["hp"]),"max_before":float(a["max"]),"max_after":float(b["max"])})
        results[stage]={"id":id_,"winner":winner,"gain":gain,"seats":per_seat}
    require(len(events(rows,"POTION_PICKUP"))==len(stages)-1,"Unplanned or repeated potion settlement")
    require(results["tie"]["seats"][0]["max_after"]+40==results["full"]["seats"][0]["max_after"],"Second pickup did not stack")
    for i in range(1,size+1):
        r=one(rows,"POTION_TEST_RESTART",round=2,seat=i,result="gone",remaining=0)
        close(r["original"],r["max"]);close(r["hp"],r["max"])
    return results


def verify(folder, suite):
    folder=Path(folder)
    size=SIZES[suite]
    paths=sorted(folder.glob("lua_player??_*.log"))
    require(len(paths)==size,"Missing client")
    shared=None
    for seat,path in enumerate(paths,1):
        rows=load(path,suite.upper())
        end=one(rows,suite.upper()+"_END",failures=0,owners=size)
        rows=[r for r in rows if r["_index"]<=end["_index"]]
        require(rows[0]["client"]==str(seat) and rows[0]["run"]==folder.name and not events(rows,"CHEST_FIXTURE_POOL"),"Wrong run or catalog")
        cases=events(rows,suite.upper()+"_CASE")
        require(len(cases)==int(end["cases"]) and all(r["pass"]=="1" for r in cases),"Native scenario case failure")
        pool_sources=check_pools(rows,seat,size,"POTION_TEST",("RL_007","RL_008","RL_009"))
        results=inspect(rows,size)
        dodge=verify_dodge(rows,seat,size)
        current=[{k:v for k,v in r.items() if k not in ("_index","client")} for r in rows if r["event"] in SHARED]
        require(shared is None or shared==current,"Shared potion/dodge events differ between seats")
        shared=current
    return {"passed":True,"room":folder.name,"suite":suite,"players":size,"cases_per_seat":len(cases),
            "shared_events":len(shared),"pool_sources":pool_sources,"potions":results,"dodge":dodge}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=SIZES)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    report=json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2)
    if args.out:args.out.write_text(report+"\n",encoding="utf-8")
    print(report)

"""Verify a four-owner -CheckImprint room, its shared XP, combat and rescue."""
import argparse
import json
from pathlib import Path

from verify_imprint import events, fixture, one, ordered, read, require, spell, verify


def shared_loot(rows):
    outcome=one(rows,"SEAL_END",outcome="success")
    tick=outcome["tick"]
    pickups=events(rows,"XP_PICKUP",tick=tick)
    require(len(pickups)==2 and len({p["id"] for p in pickups})==2 and
            sorted(int(p["amount"]) for p in pickups)==[4,6],"Expected two distinct shared shards")
    total=0
    for pickup in pickups:
        require(pickup["contenders"]=="1,2,3,4" and pickup["count"]=="4"
                and pickup["player"] in {"1","2","3","4"},"Shard was not contested by the four real seats")
        one(rows,"XP_ORB_DROP",id=pickup["id"],amount=pickup["amount"])
        one(rows,"XP_PICKUP",id=pickup["id"])
        team=one(rows,"XP_TEAM",id=pickup["id"],player=pickup["player"],gained=pickup["amount"],tick=tick)
        ordered(pickup,team)
        total+=int(pickup["amount"])
        require(int(team["total"])==total,"Shared XP was added other than once")
    level=one(rows,"XP_LEVEL",level=2,tick=tick)
    owner_options={}
    for i in range(1,5):
        reward=one(rows,"XP_REWARD_QUEUED",player=i,batch=level["batch"],tick=tick)
        chosen=one(rows,"CHOICE_APPLIED",player=i,reward=reward["reward"],batch=level["batch"])
        owner_options[str(i)]=chosen["option"]
    require(list(owner_options.values())==["UG_006","UG_007","UG_008","UG_006"],
            "Four independent native decisions did not produce the expected three distinct upgrades")
    return {"shared_xp":total,"level":2,"contenders_per_shard":4,
            "pickups":[{"id":p["id"],"winner":int(p["player"]),"amount":int(p["amount"]),"tick":int(p["tick"])} for p in pickups],
            "upgrades":owner_options}


def cooperation(rows):
    stages=events(rows,"COOP4_STATE")
    require([s["phase"] for s in stages]==["before","ghost","channel","returned"],"Missing cooperation snapshots")
    bodies=[one(rows,"HERO",player=i,round=1)["unit"] for i in range(1,5)]
    require(len(set(bodies))==4,"Expected four different native heroes")
    for stage,ghosts,living,remaining in zip(stages,["none","4","4","none"],["4","3","3","4"],["2","2","2","1"]):
        require(stage["bodies"].split(",")==bodies and stage["builds"]=="1.0.0.1,0.1.0.1,0.0.1.1,1.0.0.1"
                and stage["ghost_list"]==ghosts and stage["ghosts"]==str(int(ghosts!="none")) and stage["living"]==living
                and stage["remaining"]==remaining and stage["left"]=="0" and stage["level"]=="2" and stage["xp"]=="0"
                and stage["total"]=="10","Incorrect shared roster, build, XP or rescue charge")
    end=fixture(rows,"coop4_clean_handoff")
    start=stages[0]["_index"]
    window=[r for r in rows if start<=r["_index"]<=end["_index"]]
    damage=fixture(window,"coop4_upgraded_damage")
    require(damage["source"]=="4" and float(damage["actual"])==178 and float(damage["damage"])==11,
            "Expected 11 actual damage per upgraded P4 shot")
    dummy=damage["target"]
    volley=events(window,"CAST_COMMITTED",source=4,burst=damage["burst"],target=dummy,damage="11.000")
    require([s["shot"] for s in volley]==["1","2"] and int(volley[1]["tick"])-int(volley[0]["tick"])==3,
            "Upgraded P4 volley incomplete")
    hits=[spell(window,s,"enemy") for s in volley]
    require([(float(h["before"]),float(h["actual"])) for h in hits]==[(200,189),(189,178)],"P4 native HP mismatch")
    f=fixture(window,"coop4_one_friendly_death")
    cast=one(window,"CAST_COMMITTED",source=3,shot=1,key=f["key"],target=dummy)
    contact=one(window,"SPELL_CONTACT",cast=cast["cast"],source=3,target=4,aim=dummy,relation="ally")
    resolved=one(window,"HIT_RESOLVED",key=cast["key"],source=3,target=4,relation="ally")
    applied=one(window,"DAMAGE_APPLIED",key=cast["key"],source=3,target=4,relation="ally")
    fire=one(window,"FRIENDLY_FIRE",source=3,target=4,key=cast["key"],procs=0,relation="ally")
    require(len(events(window,"FRIENDLY_FIRE"))==1 and float(fire["ratio"])==.1 and
            abs(float(fire["amount"])-float(cast["damage"])*.1)<.01 and float(applied["actual"])==0
            and float(applied["before"])==float(fire["amount"]),"Friendly-fire damage did not match the real 10% lethal hit")
    death=one(window,"UNIT_DIED",target=4,source=3,kind="spell",team="hero",key=cast["key"],life=1)
    ghost=one(window,"GHOST_ENTER",player=4,cause="spell",source=3,body=bodies[3],life=1)
    ordered(cast,contact,resolved,applied,death,ghost,fire)
    avatar=ghost["avatar"]
    require(avatar not in bodies and all(s["controls"].split(",")==bodies[:3]+[avatar] for s in stages[1:3])
            and all(s["controls"].split(",")==bodies for s in (stages[0],stages[3])),"Native control did not follow P4's ghost and body")
    trail=one(window,"CAST_COMMITTED",source=3,shot=2,burst=cast["burst"],target=dummy)
    require(float(spell(window,trail,"enemy")["actual"])==168,"Remaining orb did not pass the ghost")
    begin=one(window,"RESCUE_START",player=4,life=1,helpers=2,radius=240)
    meter=fixture(window,"coop4_two_rescuers_one_meter")
    complete=one(window,"RESCUE_COMPLETE",player=4,life=2,helpers=2,remaining=1,landing="ghost")
    completed=int(complete["tick"])
    exit_ghost=one(window,"GHOST_EXIT",player=4,reason="revived")
    revived=one(window,"HERO_REVIVED",player=4,life=2)
    shield=one(window,"RESCUE_SHIELD_END",player=4,tick=completed+20)
    require(len(events(window,"RESCUE_COMPLETE"))==1 and len(events(window,"UNIT_DIED",team="hero"))==1
            and not events(window,"RESCUE_INTERRUPTED") and meter["progress"]=="25" and meter["helpers"]=="2"
            and abs(float(meter["ratio"])-25/60)<.015 and float(complete["hp"])==50 and meter["quota"]=="2"
            and int(meter["tick"])-int(begin["tick"])+1==25 and completed-int(begin["tick"])+1==60
            and int(complete["shield_until"])==completed+20
            and abs(float(complete["x"]))<2 and abs(float(complete["y"])-360)<2,"Rescue meter, HP, landing, shield or charge mismatch")
    removed=one(window,"ACTOR_REMOVED",target=dummy,reason="coop4_done")
    ordered(ghost,begin,meter,exit_ghost,revived,complete,removed,shield,end)
    require(not events(window,"XP_ORB_DROP") and not events(window,"XP_PICKUP"),"Fixture changed shared XP")
    return {"damaged_by_p4":[11,11],"native_target_hp":[200,189,178],
            "friendly_hit":{"source":3,"injured":4,"aim":int(dummy),"key":cast["key"],"tick":int(death["tick"]),
                            "damage":float(fire["amount"]),"ratio":float(fire["ratio"]),"death_cause":ghost["cause"]},
            "rescued":4,"native_bodies":[int(b) for b in bodies],"ghost_unit":int(avatar),
            "rescue_ticks":60,"helpers":2,"rescue_start":int(begin["tick"]),"rescue_completed":completed,
            "rescue_hp":50,"shared_charges":[2,1],"shield_ticks":20}


def random_sequence(rows):
    rng=one(rows,"COOP4_RNG",seed=100606,alternate=100607)
    sequences=[[int(v) for v in rng[k].split(",")] for k in ("first","repeat_values","other")]
    ok=all(len(s)==12 and len(set(s))>1 and all(0<=v<=65535 for v in s) for s in sequences)
    ok=ok and sequences[0]==sequences[1] and sequences[0]!=sequences[2] and rng["restored"]=="1"
    return {"fixed_seed":100606,"same_seed_repeats":sequences[0]==sequences[1],"alternate_seed":100607,
            "different_seed_changes":sequences[0]!=sequences[2],"restored_seed":rng["restored"]=="1",
            "passed":ok,"values":sequences[0],"alternate_values":sequences[2]}


def verify_room(paths):
    require(len(paths)==4,"Supply the four individual owner logs from the same room")
    # Retain the native room, peer identities, per-client button handles, mutually
    # observed sync receipts and one ordinary/one event selection per participant.
    imprint=verify(paths)
    reference=None
    for path in paths:
        owner,rows=read(path)
        for i in range(1,5):
            one(rows,"PEER",source=i)
        shared={"COOP4_STATE","COOP4_RNG","FRIENDLY_FIRE","GHOST_ENTER","GHOST_EXIT","HERO_REVIVED",
                "RESCUE_START","RESCUE_COMPLETE","RESCUE_INTERRUPTED","RESCUE_SHIELD_END"}
        stream=[{k:v for k,v in r.items() if k not in {"client","_index"}} for r in rows
                if r["event"] in shared or r["event"]=="IMPRINT_CASE" and r.get("name","").startswith("coop4_")]
        if reference is None: reference=stream
        else: require(reference==stream,f"Four-owner cooperation state or RNG diverged at P{owner}")
        loot=shared_loot(rows)
        combat=cooperation(rows)
        random=random_sequence(rows)
    return {"run":imprint["run"],"session":imprint["session"],"clients":4,
            "native_cases_per_client":imprint["fixture_checks_per_client"],"shared_imprint_events":imprint["shared_events"],
            "shared_cooperation_events":len(reference),"native_owner_receipts":imprint["owners"],
            "loot":loot,"combat":combat,"native_rng":random}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs",type=Path,nargs="+")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--require-rng",action="store_true",help="Also require the verified fixed-seed sequence for T01-06.")
    args=parser.parse_args()
    paths=sorted(args.logs[0].glob("lua_player*.log")) if len(args.logs)==1 and args.logs[0].is_dir() else args.logs
    report=verify_room(paths)
    if args.require_rng: require(report["native_rng"]["passed"],"Native Y3 fixed-seed replay did not pass")
    result=json.dumps(report,ensure_ascii=False,indent=2)
    if args.out: args.out.write_text(result+"\n",encoding="utf8")
    print(result)

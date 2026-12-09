"""Reconcile the T15-02 casting, XP, rescue and boss evidence from every native room participant."""
import argparse
from collections import Counter
import hashlib
import json
from math import hypot
from pathlib import Path

from verify_orb_mod import read
from verify_choices import events, one, require


PHASES = ("horde", "rescue", "boss")
GAMEPLAY = {
    "OVERLAP_BUILD","OVERLAP_CONFIG","OVERLAP_SEEK","OVERLAP_WAVE","EXPEDITION_STAGE","EXPEDITION_SPAWN",
    "ENEMY_CREATED","ACTOR_REMOVED","UNIT_DIED","CAST_COMMITTED","AREA_CAST","AREA_PULSE","AREA_END",
    "DAMAGE_APPLIED","FRIENDLY_FIRE","ELEMENT_APPLY","ELEMENT_REFRESH","ELEMENT_EXPIRE",
    "XP_ORB_DROP","XP_ATTRACT","XP_PICKUP","XP_TEAM","XP_LEVEL","CHOICE_APPLIED",
    "HERO_REVIVED","RESCUE_START","RESCUE_COMPLETE","RESCUE_SHIELD_END","EXPEDITION_BOSS_ENTER",
    "BOSS_SPAWN","BOSS_THRESHOLD","BOSS_PHASE","BOSS_WARN","BOSS_FIRE",
}


def pos(row, x="x", y="y"):
    return float(row[x]), float(row[y])


def receipt(rows, seats):
    seat = rows[0]["client"]
    run = rows[0]["run"]
    primers=events(rows,"HORDE_PRIME_COMPLETE")
    if primers:
        require(len(primers)==1 and primers[0]["group"] in ("empty","live"),"Unexpected paired first-round receipt")
        prime=primers[0]
        first,second=prime["first_round"],prime["second_round"]
        require(second==str(int(first)+1) and prime["round"]==second,"Invalid measured round")
        begin=one(rows,"HORDE_PRIME_BEGIN",round=first,group=prime["group"])
        exposure=one(rows,"HORDE_PRIME_EXPOSURE",round=first,group=prime["group"],active_ticks=240)
        clean=one(rows,"HORDE_PRIME_CLEAN",round=first,group=prime["group"],heroes=0,enemies=0,shots=0,areas=0,shards=0,ranged=0)
        require(440<=int(clean["elapsed"])<=441,"Unmatched preconditioning time")
        first_events=[r for r in rows if begin["_index"]<r["_index"]<exposure["_index"]]
        births=[r for r in events(first_events,"EXPEDITION_SPAWN") if r.get("result")=="ok"]
        if prime["group"]=="empty":
            require(not births and not events(first_events,"ENEMY_CREATED") and not events(first_events,"CAST_COMMITTED"),
                    "Empty first round ran combat")
        else:
            require(len(births)>=35 and len(events(first_events,"OVERLAP_WAVE"))==1 and events(first_events,"AREA_PULSE"),
                    "Live first round did not exercise native crowd and real area spells")
        rows=[r for r in rows if r["round"]==second or r["event"]=="PEER"]
    ready = one(rows,"READY",players=seats,roster=",".join(map(str,range(1,seats+1))))
    end = one(rows,"OVERLAP_END",failures=0,owners=seats)
    rows = [r for r in rows if r["_index"] <= end["_index"]]
    peers = {r["source"]:r["token"] for r in events(rows,"PEER")}
    require(len(peers)==len(set(peers.values()))==seats, "Missing independent room witnesses")
    require(all(r["pass"]=="1" for r in events(rows,"OVERLAP_CASE")), "A native case failed")
    begin, finish = events(rows,"OVERLAP_BEGIN"), events(rows,"OVERLAP_FINISH")
    require([r["phase"] for r in begin]==list(PHASES)==[r["phase"] for r in finish],"Incomplete measured phases")
    ranges, phase_rows = {}, {}
    for b,e in zip(begin,finish):
        phase = b["phase"]
        require(b["seats"]==e["seats"]==str(seats) and int(e["counter_ns"])>int(b["counter_ns"])
                and int(e["tick"])>int(b["tick"]), "Invalid native measurement interval")
        ranges[phase] = [int(b["tick"]),int(e["tick"])]
        phase_rows[phase] = [r for r in rows if b["_index"]<r["_index"]<e["_index"]]
    for i in range(2):
        require(finish[i]["_index"]<begin[i+1]["_index"], "Overlapping phase measurement windows")
    require([int(r["to"]) for r in events(rows,"OVERLAP_SEEK")]==[7199,9599],"Wrong fixture placement")
    config = one(rows,"OVERLAP_CONFIG",seats=seats,speed=1,director="production",hp="native")
    require(config.get("measure_active")=="1" and config["card_visible_ticks"]=="12",
            "This run predates active-combat interval measurement")
    awards=events(rows,"CHOICE_APPLIED")
    require(bool(awards)==bool(events(rows,"CHOICE_OPEN")) and all(r["origin"]=="ui" for r in awards),
            "A card was left unresolved or defaulted instead of clicked through native UI")
    if not awards:
        ledgers=events(rows,"XP_TEAM")
        require(ledgers and not events(rows,"XP_LEVEL") and not events(rows,"CHOICE_WORLD",paused=1)
                and all(r["level"]=="1" and int(r["total"])==int(r["xp"])<int(r["threshold"]) for r in ledgers),
                "A room without cards passed an XP threshold or entered a selection pause")
    for r in awards:
        one(rows,"CHOICE_INPUT_SYNC",source=r["player"],reward=r["reward"],batch=r["batch"],origin="ui",accepted=1)
    modal_counts={}
    for name,window in phase_rows.items():
        world=[(r["tick"],r["paused"]) for r in events(window,"CHOICE_WORLD")]
        markers=[(r["tick"],r["paused"]) for r in events(window,"OVERLAP_MODAL",phase=name)]
        require(markers==world and [s for _,s in world]==["1","0"]*(len(world)//2),
                "The active combat windows do not account for every native card pause")
        modal_counts[name]=len(world)//2
    witness = config["witness"]
    require(float(config["witness_hp"])==9000, "Incorrect target fixture")
    for id in range(1,seats+1):
        one(rows,"OVERLAP_BUILD",seat=id,orb=1,mark=1,vortex=7,element="EL_1" if id%2 else "EL_4",max_hp="100.00")
    horde, rescue, boss = (phase_rows[k] for k in PHASES)
    one(horde,"EXPEDITION_STAGE",stage=4,tick=7200,director="groups",shared_volley=1)
    wave = one(horde,"OVERLAP_WAVE",target=witness)
    wx,wy = pos(wave)
    hits = events(horde,"DAMAGE_APPLIED",target=witness)
    direct = {}
    for id in range(1,seats+1):
        p=str(id)
        orb=one(horde,"CAST_COMMITTED",tick=wave["tick"],source=p,target=witness,spell="SP_003")
        tx,ty=pos(orb,"tx","ty")
        require(hypot(tx-wx,ty-wy)<=.1,"Orb was aimed at a different point")
        for spell in ("SP_007","SP_013"):
            zone=one(horde,"AREA_CAST",tick=wave["tick"],source=p,spell=spell)
            x,y=pos(zone)
            require(hypot(x-wx,y-wy)<=1.0,f"Seat {p}'s {spell} did not overlap the same center")
            pulse=one(horde,"AREA_PULSE",id=zone["id"],pulse=1,source=p,spell=spell)
            hit=one(hits,"DAMAGE_APPLIED",source=p,spell=spell,key=f'r{wave["round"]}.a{zone["id"]}.p1.t{witness}')
            require(pulse["tick"]==hit["tick"] and float(hit["before"])>float(hit["actual"]),"Area hit was not resolved")
        direct[p]=one(hits,"DAMAGE_APPLIED",source=p,key=orb["key"],spell="SP_003")["amount"]
        elem="EL_1" if id%2 else "EL_4"
        applies=events(horde,"ELEMENT_APPLY",target=witness,source=p,element=elem,spell="SP_013")
        require(applies and all(any(h["key"]==a["hit"] for h in hits) for a in applies),"Unbacked elemental status")
    native = {r["actor"]:r for r in events(horde,"EXPEDITION_SPAWN",stage=4,result="ok")}
    require(witness not in native and native, "No production director births")
    ordinary,ordinary_peak=set(),0
    for r in horde:
        if r["event"]=="EXPEDITION_SPAWN" and r["result"]=="ok": ordinary.add(r["actor"])
        elif r["event"] in {"UNIT_DIED","ACTOR_REMOVED"}: ordinary.discard(r["target"])
        ordinary_peak=max(ordinary_peak,len(ordinary))
    existing={actor for actor,r in native.items() if r["_index"]<wave["_index"]}
    removed={r["target"] for r in horde if r["_index"]<wave["_index"] and r["event"] in {"UNIT_DIED","ACTOR_REMOVED"}}
    at_wave=len(existing-removed)
    require(at_wave==int(wave["ordinary_alive"]) and at_wave>=8,"Synchronous three-spell wave did not carry director load")
    capacities=sorted({int(r["cap"]) for r in native.values()})
    require(capacities==[32+3*(seats-1)], "Director did not apply full live roster")
    for actor,row in native.items():
        created=one(horde,"ENEMY_CREATED",target=actor,kind=row["selected"],tick=row["tick"])
        require(float(created["hp"])=={"EN_001":30,"EN_005":40,"EN_012":40}[row["selected"]],"Ordinary enemy vitality changed")
    deaths={r["target"]:r for r in events(horde,"UNIT_DIED",team="enemy")}
    drops={r["id"]:r for r in events(horde,"XP_ORB_DROP")}
    attracts={r["id"]:r for r in events(horde,"XP_ATTRACT")}
    credits=events(horde,"XP_TEAM")
    total=0
    delayed=0
    for credit in credits:
        oid=credit["id"]
        drop,attract=drops[oid],attracts[oid]
        pickup=one(horde,"XP_PICKUP",id=oid,player=attract["player"])
        actor=drop["source"]
        require(actor in native and actor in deaths and deaths[actor]["tick"]==drop["tick"],
                "A credited shard did not originate from a director enemy death")
        source=deaths[actor]["source"]
        one(horde,"DAMAGE_APPLIED",key=deaths[actor]["key"],target=actor,source=source,actual="0.00")
        delta=int(pickup["tick"])-int(attract["tick"])
        x,y=pos(attract);tx,ty=pos(attract,"target_x","target_y")
        moved=hypot(x-tx,y-ty)
        require(0<=delta<=6 and credit["tick"]==pickup["tick"] and
                drop["_index"]<attract["_index"]<pickup["_index"]<credit["_index"], "Invalid flight or settlement order")
        delayed+=int(delta>0 and moved>.01)
        amount={"EN_001":4,"EN_005":6,"EN_012":6}[native[actor]["selected"]]
        total+=amount
        require(int(credit["gained"])==int(pickup["amount"])==int(drop["amount"])==amount and
                int(credit["total"])==total,"Shared XP does not reconcile")
    require(delayed>0 and total>0 and len({c["id"] for c in credits})==len(credits),"No genuine flying shard or duplicate credit")
    rescue_setup=one(rescue,"OVERLAP_RESCUE_SETUP")
    victim=rescue_setup["player"]
    require(1<=int(victim)<=seats and rescue_setup["trigger"] in {"existing_down","native_kill"},"Invalid rescue setup")
    search=rescue if rescue_setup["trigger"]=="native_kill" else rows[:rows.index(finish[1])]
    death=one(search,"UNIT_DIED",team="hero",target=victim)
    saved=one(rescue,"RESCUE_COMPLETE",player=victim,remaining=1,hp="50.00")
    start=one(search,"RESCUE_START",player=victim,tick=int(saved["tick"])-59)
    revive=one(rescue,"HERO_REVIVED",player=victim)
    require(death["_index"]<start["_index"]<revive["_index"]<saved["_index"] and
            int(saved["tick"])-int(start["tick"])==59 and int(saved["helpers"])>=1 and
            int(saved["shield_until"])==int(saved["tick"])+20,"The ordinary 60-tick rescue was bypassed")
    one(boss,"EXPEDITION_BOSS_ENTER",tick=9600)
    spawned=one(boss,"BOSS_SPAWN",phase=1,seats=seats)
    target=spawned["target"]
    cap=2600+1950*(seats-1)
    require(float(spawned["hp"])==int(spawned["max_hp"])==cap, "Boss did not enter at native scaled HP")
    threshold=one(boss,"BOSS_THRESHOLD",target=target,threshold=70)
    changed=one(boss,"BOSS_PHASE",target=target,**{"from":1,"to":2})
    resolved=one(boss,"DAMAGE_APPLIED",target=target,key=threshold["key"])
    require(resolved["key"]==changed["key"] and float(resolved["before"])>.70*cap>=float(resolved["actual"])
            and changed["hp"]==resolved["actual"] and resolved["kind"] in {"spell","status"},"No phase-changing real hit")
    previous=cap
    for hit in events(boss,"DAMAGE_APPLIED",target=target):
        require(abs(float(hit["before"])-previous)<=.02 and 1<=int(hit["source"])<=seats
                and hit["kind"] in {"spell","status"} and abs(float(hit["before"])-float(hit["amount"])-float(hit["actual"]))<=.02,
                "Boss health ledger contains an injected or missing change")
        previous=float(hit["actual"])
    sample_rows=events(rows,"PERF_OBJECTS")
    end_perf=one(rows,"PERF_END")
    next_sample=1
    peaks={k:{} for k in PHASES}
    columns=("enemies","projectiles","particles","hero_shots","spit_shots","boss_shots","areas","shards","flying_shards")
    for r in sample_rows:
        label=r["phase"];a,b=ranges[label];number=int(r["samples"])
        require(int(r["first"])==next_sample and int(r["last"])==next_sample+number-1 and
                1<=number<=20 and a<=int(r["first_tick"])<=int(r["last_tick"])<=b,
                "Discontinuous or out-of-phase 20 Hz object sampling")
        next_sample+=number
        for key in columns:peaks[label][key]=max(peaks[label].get(key,0),int(r[key]))
    require(next_sample-1==int(end_perf["samples"]) and all(peaks[k].get("particles",0)>0 for k in PHASES)
            and peaks["horde"]["flying_shards"]>0 and peaks["horde"]["projectiles"]>0 and peaks["horde"]["areas"]>0,
            "Missing native sampled object or flying shard load")
    stream=[{k:v for k,v in r.items() if k not in {"_index","client"}} for r in rows if r["event"] in GAMEPLAY]
    digest=hashlib.sha256(json.dumps(stream,sort_keys=True).encode()).hexdigest()
    shared={"run":run,"seats":seats,"session":ready["session"],"peers":peers,"phase_ticks":ranges,
            "native_card_awards":len(awards),"modal_pauses_excluded":modal_counts,
            "gameplay_events":len(stream),"shared_sha256":digest,"same_point":{"tick":int(wave["tick"]),"actor":int(witness),
            "center":[wx,wy],"ordinary_alive":at_wave,"direct_hits":len(hits),"orb_actual_damage_by_seat":direct},
            "horde":{"births":len(native),"kinds":dict(Counter(r["selected"] for r in native.values())),"cap":capacities[0],
                     "peak_director_enemies_without_witness":ordinary_peak,
                     "deaths":len(deaths),"credits":len(credits),"flights_with_elapsed_ticks":delayed,"credited_xp":total},
            "rescue":{"seat":int(victim),"trigger":rescue_setup["trigger"],"down":int(death["tick"]),"start":int(start["tick"]),"revived":int(saved["tick"]),
                      "helpers":int(saved["helpers"]),"remaining":int(saved["remaining"])},
            "boss":{"max_hp":cap,"phase_two_tick":int(changed["tick"]),"key":changed["key"],"hp_after":float(changed["hp"])}}
    return seat,shared,peaks


def verify(directory,seats):
    paths=sorted(directory.glob("lua_player??_*.log"))
    require(len(paths)==seats,"Expected independent renderer logs for every seat")
    all_peaks={}
    baseline=None
    for path in paths:
        seat,shared,peaks=receipt(read(path),seats)
        if baseline is None: baseline=shared
        require(shared==baseline and seat not in all_peaks and shared["run"]==directory.name,"Room peers diverged")
        all_peaks[seat]=peaks
    require(set(all_peaks)=={str(i) for i in range(1,seats+1)},"Missing player client")
    return {**baseline,"by_seat_object_peaks":all_peaks}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    parser.add_argument("seats",type=int,choices=(2,4))
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    payload=json.dumps(verify(args.room,args.seats),ensure_ascii=False,indent=2)
    if args.out:args.out.write_text(payload+"\n",encoding="utf-8")
    else:print(payload)

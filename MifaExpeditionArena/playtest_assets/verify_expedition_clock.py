"""Check the rendered expedition HUD against the director, selection pause and eight-minute handoff."""
import argparse
import json
from math import ceil
from pathlib import Path

from verify_orb_mod import read
from verify_choices import events, one, require


def verify(log):
    rows=read(log)
    first=one(rows,"PACE_RUN",players=1)
    rows=[r for r in rows if r["round"]==first["round"]]
    stages=events(rows,"EXPEDITION_STAGE")
    boss=one(rows,"EXPEDITION_BOSS_ENTER",tick=9600)
    require([int(r["tick"]) for r in stages]==[0,2400,4800,7200],"Missing director stage boundary")
    clock=events(rows,"EXPEDITION_CLOCK_VIEW")
    titles=["追击初至","破除封像","混合攻势","最后备战"]
    require(clock and clock[-1]["_index"]<boss["_index"],"Battle HUD never rendered or still reported after the handoff")
    for r in clock:
        tick=int(r["tick"])
        i=min(3,tick//2400)
        seconds=(9600-tick+19)//20
        expect=titles[i]+("_·_暂停_" if r["paused"]=="1" else "_")+f"{seconds//60:02d}:{seconds%60:02d}"
        require(r["seat"]==r["client"] and int(r["stage"])==i+1 and r["caption"]==expect and int(r["seconds"])==seconds,
                f"Incorrect clock caption at tick {tick}")
        x,y,w,h=(float(r[k]) for k in ("x","y","width","height"))
        require(r["visible"]=="1" and w/2<x<w and h*.75<y<h,f"Native HUD outside upper right at tick {tick}")
    for i,stage in enumerate(stages,1):
        first_view=next(r for r in clock if int(r["stage"])==i)
        require(first_view["tick"]==stage["tick"] and stage["_index"]<first_view["_index"],
                f"Stage {i} caption appeared late")
    # Check every scheduled opportunity on combat time, including those adjacent to a modal pause.
    encounters=[]
    spawned=events(rows,"EXPEDITION_SPAWN")
    grouped = all(r.get("director") == "groups" for r in stages)
    ranged_limit = all(r.get("ranged_limit") == "1" for r in stages)
    volley_checked = 0
    if stages[0].get("shared_volley") == "1":
        last_warning, releases = {}, {}
        for r in rows:
            if r["_index"] >= boss["_index"]:
                break
            if r["event"] == "SPIT_WARN":
                target, tick = r["target"], int(r["tick"])
                require(tick - last_warning.get(target, -35) >= 35 and int(r["fire_at"]) == tick + 30,
                        "Missing shared warning spacing or full 1.5-second windup")
                last_warning[target] = tick
                releases[r["key"]] = r["fire_at"]
            elif r["event"] == "SPIT_WARN_CANCEL":
                require(r["key"] in releases, "Cancelled an unknown ranged warning")
                del releases[r["key"]]
            elif r["event"] == "SPIT_FIRE":
                require(releases.pop(r["key"], None) == r["tick"], "Shot bypassed its visible warning")
                volley_checked += 1
        require(volley_checked > 0, "No native ranged projectile tested")
    if ranged_limit:
        live_ranged = set()
        live_sentries = set()
        latest_swing = {}
        for r in rows:
            event = r["event"]
            if event == "ENEMY_CREATED" and r["kind"] in ("EN_005", "EN_012"):
                live_ranged.add(r["target"])
                if r["kind"] == "EN_012":
                    live_sentries.add(r["target"])
                    require(len(live_sentries) == 1, "Second live flower sentry")
            elif event in ("UNIT_DIED","ACTOR_REMOVED"):
                live_ranged.discard(r["target"])
                live_sentries.discard(r["target"])
            elif event == "EXPEDITION_SPAWN":
                incoming = r["result"] == "ok" and r["selected"] in ("EN_005", "EN_012")
                require(int(r["ranged_alive"]) + int(incoming) == len(live_ranged), "Wrong back-line population")
                if "sentry_alive" in r:
                    new_sentry = incoming and r["selected"] == "EN_012"
                    require(int(r["sentry_alive"]) + int(new_sentry) == len(live_sentries), "Wrong sentry population")
            elif event == "ENEMY_MELEE_WINDUP":
                require(int(r["resolve"]) == int(r["tick"])+10, "Incorrect melee warning time")
                latest_swing[r["enemy"]] = (r["player"], r["resolve"])
            elif event in ("ENEMY_MELEE","ENEMY_MELEE_MISS"):
                require(latest_swing.pop(r["enemy"],None) == (r["player"],r["tick"]),
                        "Melee contact or miss lacks matching windup")
    settings = ([(18,0,12,8,3),(16,8,18,14,4),(14,12,25,19,5),(12,16,32,25,6)] if grouped
                else [(72,0,5,0,1),(62,20,6,0,1),(54,32,7,0,1),(46,40,8,0,1)])
    for i,(period,ranged,cap,floor,pack) in enumerate(settings):
        beats=[r for r in spawned if int(r["stage"])==i+1]
        expected_tick = i*2400 or 10
        counts={"EN_001":0,"EN_005":0}
        if any("sentry_alive" in r for r in beats):
            counts["EN_012"]=0
        credit=100-ranged if ranged else 0
        slot=1
        for r in beats:
            require(int(r["tick"])==expected_tick and int(r["interval"])==period, "Skipped or duplicated spawn slot")
            gap = ceil(period/3) if grouped and int(r["alive_before"])<floor else period
            expected_tick += gap
            require(int(r["next_tick"])==expected_tick, "Incorrect refill interval")
            if grouped:
                require((int(r["floor"]),int(r["pack"]),int(r["slot"]))==(floor,pack,slot), "Wrong pack or slot")
            kind="EN_005" if credit+ranged>=100 else "EN_001"
            if ranged_limit:
                require(int(r["ranged_cap"]) == (0,2,3,4)[i], "Incorrect solo back-line cap")
                if int(r["ranged_alive"]) >= int(r["ranged_cap"]):
                    kind="EN_001"
                elif kind=="EN_005" and i>=2 and r.get("sentry_alive")=="0":
                    kind="EN_012"
            require((int(r["ranged"]),int(r["melee"]),int(r["cap"]),r["selected"])==(ranged,100-ranged,cap,kind),
                    "Spawn opportunity differs from stage limits or weighted order")
            if r["result"]=="ok":
                native=one(rows,"ENEMY_CREATED",tick=r["tick"],target=r["actor"],kind=kind)
                point=one(rows,"ENEMY_SPAWN",tick=r["tick"],target=r["actor"],kind=kind)
                require(native["_index"]<point["_index"]<r["_index"] and float(point["nearest"])>=650
                        and float(r["road_cm"])>155 and int(point["alive"])<=cap,"Unsafe or unconfirmed native spawn")
                counts[kind]+=1
                credit=(credit+ranged)%100
                slot=slot%pack+1
        require(expected_tick >= (i+1)*2400, f"Missing last opportunity in stage {i+1}")
        require(counts["EN_001"]>0 and (counts["EN_005"]+counts.get("EN_012",0)>0)==(i>0),"Missing expected enemies")
        encounters.append({"stage":i+1,"decisions":len(beats),"interval":period,"cap":cap,"ranged_weight":ranged,
                           "native_creations":counts})
    seal=one(rows,"SEAL_OPEN",tick=3000)
    require(len(events(rows,"SEAL_OPEN"))==1 and len(events(rows,"SEAL_SPAWN",tick=seal["tick"]))==3,
            "The 2–4 minute stage did not produce a single three-target seal event")
    pauses=events(rows,"CHOICE_WORLD",paused=1)
    require(pauses,"No native world pauses")
    for pause in pauses:
        tick=pause["tick"]
        frozen=one(clock,"EXPEDITION_CLOCK_VIEW",tick=tick,paused=1)
        resumed=one(clock,"EXPEDITION_CLOCK_VIEW",tick=tick,paused=0)
        require(frozen["_index"]<resumed["_index"] and frozen["seconds"]==resumed["seconds"],
                f"Clock moved or hid during selection at tick {tick}")
    return {"run":first["run"],"profile":first["profile"],"stages":titles,"thresholds":[int(r["tick"]) for r in stages],
            "director":encounters,"shared_volley_releases_checked":volley_checked,"single_seal_tick":int(seal["tick"]),
            "readable_native_hud_samples":len(clock),"frozen_and_resumed_choices":len(pauses),"handoff_tick":int(boss["tick"])}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs",nargs="+",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    output=json.dumps([verify(log) for log in args.logs],indent=2,ensure_ascii=False)
    if args.out: args.out.write_text(output+"\n",encoding="utf-8")
    print(output)

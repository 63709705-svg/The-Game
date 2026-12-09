"""Verify a four-client MP_001 population probe against native spawns, vitality and the director's battle clock."""
import argparse
import hashlib
import json
from math import ceil
from pathlib import Path

from verify_orb_mod import read
from verify_choices import events,one,require


def inspect(rows):
    end=one(rows,"SCALE_END",native_clients=4)
    rr=end["round"]
    rows=[r for r in rows if r["round"]==rr and r["_index"]<=end["_index"]]
    observed=events(rows,"SCALE_DECISION")
    labels=["base","ghost","revived","left_cap","left_spawn"]
    require([r["stage"] for r in observed]==labels,"Missing or repeated population probe")
    expected=[(4,4,"ok"),(4,3,"ok"),(4,4,"ok"),(3,3,"cap"),(3,3,"ok")]
    records=events(rows,"EXPEDITION_SPAWN")
    by_tick={int(r["tick"]):r for r in records}
    require(len(by_tick)==len(records),"Duplicate spawn decision in one battle tick")
    def exclusive_after(a,b):
        return [r for r in records if a["_index"]<r["_index"]<b["_index"]]
    report=[]
    for marker,(online,living,why) in zip(observed,expected):
        r=by_tick[int(marker["at"])]
        a,b=online-1,living-1
        if "floor" in r:
            interval,cap,ranged=16-a-b,18+a+2*b,8+2*a+b
            require(int(r["floor"])==14+b and int(r["pack"])==4, "Incorrect multiplayer formation")
            if "ranged_cap" in r:
                require(int(r["ranged_cap"]) == 2+b and (r["selected"] not in ("EN_005","EN_012") or
                        int(r["ranged_alive"]) < int(r["ranged_cap"])), "Incorrect multiplayer ranged limit")
            gap=ceil(interval/3) if int(r["alive_before"])<14+b else interval
        else:
            interval,cap,ranged=62-3*a-6*b,6+a+b,20+2*a+b
            gap=interval
        require(r["stage"]=="2" and (int(r["online"]),int(r["living"]),r["result"])==(online,living,why),
                "Director did not use the actual online/living roster")
        require((int(r["interval"]),int(r["cap"]),int(r["ranged"]),int(r["melee"]))==(interval,cap,ranged,100-ranged)
                and int(r["next_tick"])==int(r["tick"])+gap,"Spawn cadence, weights or cap incorrect")
        if why=="ok":
            spawn=one(rows,"ENEMY_SPAWN",tick=r["tick"],attempt=r["attempt"],target=r["actor"],point=r["point"],kind=r["selected"])
            native=one(rows,"ENEMY_CREATED",target=r["actor"],tick=r["tick"],kind=r["selected"])
            require(native["_index"]<spawn["_index"]<r["_index"]<marker["_index"] and int(spawn["alive"])<=cap
                    and float(spawn["nearest"])>=650 and float(r["road_cm"])>155,"Native actor or safe spawning proof missing")
        else:
            skip=one(rows,"ENEMY_SPAWN_SKIP",tick=r["tick"],attempt=r["attempt"],reason="cap")
            require(int(r["alive_before"])>cap and r["actor"]=="0" and skip["_index"]<r["_index"],"Excess enemies were evicted")
        report.append({"phase":marker["stage"],"tick":int(r["tick"]),"online":online,"living":living,"interval":interval,
                       "ranged_percent":ranged,"cap":cap,"result":why,"actor":int(r["actor"])})
    death=one([r for r in rows if observed[0]["_index"]<r["_index"]<observed[1]["_index"]],"UNIT_DIED",team="hero",target=4)
    revive=one([r for r in rows if death["_index"]<r["_index"]<observed[2]["_index"]],"HERO_REVIVED",player=4)
    left=one(rows,"HERO_LEFT",player=4,reason="native_disconnect")
    injection=one(rows,"SCALE_DISCONNECT",player=4,origin="production_handler")
    require(injection["_index"]<left["_index"],"Missing production disconnect ingress")
    on=one(rows,"SCALE_ROAD",stage="before_leave",player=4,phase="road",painted=1)
    off=one(rows,"SCALE_ROAD",stage="left",player=4,phase="off",painted=1)
    cleanup=one(rows,"ROAD_SPEED",player=4,reason="left",phase="off")
    bonus=float(on["bonus"])
    require(on["_index"]<injection["_index"]<left["_index"]<cleanup["_index"]<off["_index"] and off["tick"]==left["tick"]
            and on["x"]==off["x"] and on["y"]==off["y"] and bonus>0 and abs(bonus-float(on["base"])*.25)<.01
            and float(off["bonus"])==0 and abs(float(on["actual"])-float(off["actual"])-bonus)<.01,
            "Departure did not remove the live native road bonus on the same tick")
    for transition,marker in [(death,observed[1]),(revive,observed[2]),(left,observed[3])]:
        subsequent=exclusive_after(transition,marker)
        require(len(subsequent)==1 and subsequent[0]["tick"]==marker["at"],"Roster change missed the first following decision")
    def health(stage):
        samples=events(rows,"SCALE_HEALTH",stage=stage)
        require(len(samples)==len({r["target"] for r in samples}),"Duplicate vitality sample")
        return {r["target"]:(float(r["hp"]),float(r["max_hp"])) for r in samples}
    first=health("before_ghost");full=health("before_leave");over=health("left_cap");retained=health("before_replacement")
    sentinel=end["sentinel"]
    require(len(full)==report[2]["cap"] and full==over and len(retained)==report[4]["cap"]-1
            and sentinel in first and first[sentinel][0]<first[sentinel][1],
            "Incumbent count, wound or over-cap preservation failed")
    for initial,later in [(first,health("ghost")),(first,health("revived")),(retained,health("left_spawn"))]:
        require(initial.keys()<=later.keys() and all(v==later[id] for id,v in initial.items()),"Existing native HP or max HP shifted")
    require(health("left_spawn")[sentinel]==first[sentinel],"Sentinel was healed or damaged by changing difficulty")
    return {"decisions":report,"incumbents_at_departure":len(full),"surviving_existing_at_replacement":len(retained),
            "sentinel":int(sentinel),"sentinel_actual_and_max_hp":first[sentinel],"road_speed_before_after":[float(on["actual"]),float(off["actual"])],
            "disconnect":"production callback, four clients remain observers"}


def verify(directory):
    paths=sorted(directory.glob("lua_player*.log"))
    require(len(paths)==4,"Supply the four independent logs of a single room")
    results=[]
    sessions=set();clients=set();fingerprints=set()
    for path in paths:
        rows=read(path)
        require(rows[0]["run"]==directory.name,"Wrong log directory")
        clients.add(rows[0]["client"])
        ready=next(r for r in rows if r["event"]=="READY")
        require(ready["players"]=="4" and ready["roster"]=="1,2,3,4","Native roster mismatch")
        sessions.add(ready["session"])
        peers={r["source"]:r["token"] for r in events(rows,"PEER",round=1)}
        require(set(peers)=={"1","2","3","4"} and len(set(peers.values()))==4,"Missing independent peer witnesses")
        result=inspect(rows);results.append(result)
        stream=[{k:v for k,v in r.items() if k not in {"client","_index"}} for r in rows
                if r["event"] in {"EXPEDITION_STAGE","EXPEDITION_SPAWN","SCALE_DECISION","SCALE_HEALTH","SCALE_ROAD","SCALE_DISCONNECT","SCALE_END"}]
        fingerprints.add(hashlib.sha256(json.dumps([peers,stream],sort_keys=True).encode()).hexdigest())
    require(len(sessions)==len(fingerprints)==1 and clients=={"1","2","3","4"} and all(r==results[0] for r in results),"Peer divergence")
    return {"run":directory.name,"native_clients":4,"session":sessions.pop(),"shared_sha256":fingerprints.pop(),**results[0]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    output=json.dumps(verify(args.directory),ensure_ascii=False,indent=2)
    if args.out: args.out.write_text(output+"\n",encoding="utf-8")
    print(output)

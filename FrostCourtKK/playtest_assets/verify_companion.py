"""Recalculate companion armor from native centers, enemy HP, synchronized input and physical movement."""
import argparse
import json
import math
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_relic_chests import native_pick
from verify_relic_catalog import catalog


SHARED = set("""READY PEER COMPANION_CATALOG CHEST_SPAWN CHEST_END RELIC_POOL RELIC_ACQUIRED COMPANION_BOX_SEED CHOICE_APPLIED
CHOICE_INPUT_SYNC COMPANION_ARMOR ARMOR_EDGE COMPANION_DISTANCE INPUT CAST_COMMITTED DAMAGE_APPLIED
HIT_RESOLVED COMPANION_HIT COMPANION_WALK COMPANION_WALK_READY COMPANION_EXIT_ARMED HERO_LEFT""".split())


def near(value, want, tolerance, label):
    require(abs(float(value)-want)<=tolerance,f"{label}: expected {want}, found {value}")


def expected(r):
    distance=math.hypot(float(r["x"])-float(r["x1"]),float(r["y"])-float(r["y1"]))
    return distance,max(0,min(20,math.floor((500_000-math.floor(distance*1000+.5))/20_000))) if int(r["live"]) else 0


def shared(rows):
    return [{k:v for k,v in r.items() if k not in {"client","_index"}} for r in rows if r["event"] in SHARED]


def chests(rows,seat,size):
    pool=catalog(rows,"COMPANION_CATALOG",9,size)
    awards=[]
    for n,target in enumerate(("RL_021","RL_019") if seat==1 else ("RL_014","RL_018"),1):
        chest=f"ob014_{n}"
        box=one(rows,"CHEST_SPAWN",id=chest,source="natural")
        seed=one(rows,"COMPANION_BOX_SEED",chest=chest)
        opened=one(rows,"CHEST_END",id=chest,source="natural",outcome="opened")
        hand=one(rows,"RELIC_POOL",player=seat,seats=size,chest=chest,source="natural")
        local=one(rows,"COMPANION_BOX_PANEL",seat=seat,chest=chest,target=target,cards=hand["options"],reward=hand["reward"])
        pick=native_pick(rows,seat,hand["reward"])
        award=one(rows,"RELIC_ACQUIRED",player=seat,reward=hand["reward"],option=target,origin="choice")
        require(set(hand["pool"].split(","))==pool and pick["option"]==target and target in hand["options"].split(","),"Natural catalog/selection mismatch")
        ordered(box,seed,opened,hand,local,pick,award)
        awards.append({"chest":chest,"seed":int(seed["seed"]),"picked":target})
        pool.remove(target)
    require(len(events(rows,"RELIC_ACQUIRED"))==2*size,"Unexpected grant count")
    return awards


def spatial(rows,stage,tag,size):
    data=events(rows,"COMPANION_DISTANCE",stage=stage,tag=tag)
    seen={}
    for r in data:
        tick=int(r["tick"])
        require(int(r["seat"]) not in seen.setdefault(tick,{}),"Repeated position in the same sample")
        seen[tick][int(r["seat"])]=r
    require(seen,f"Missing synchronized coordinates at {stage}/{tag}")
    for group in seen.values():
        require(set(group)==set(range(2,size+1)), "Incomplete ally positions")
        total=sum(expected(r)[1] for r in group.values())
        for seat,r in group.items():
            require(int(r["part"])==expected(r)[1] and int(r["total"])==total
                    and int(r["live"])==int(stage!="departed" or seat!=3),"Native centers do not reproduce individual armor")
    return seen


def steady(rows,viewer,size,stage,armor,travel,live):
    states=spatial(rows,stage,"steady",size)
    group=next(iter(states.values()))
    require(len(states)==1 and int(group[2]["total"])==armor,"Incorrect steady armor")
    if stage.startswith("d") and stage[1:].isdigit():
        near(expected(group[2])[0],float(stage[1:]),.001,"Boundary radius")
    output={"armor":armor,"distances":{s:round(expected(r)[0],5) for s,r in group.items()},
            "contribution":{s:expected(r)[1] for s,r in group.items()},"players":{}}
    for seat in range(1,live+1):
        active=armor if seat==1 else 0
        z=one(rows,"COMPANION_HIT",seat=seat,stage=stage)
        attack=one(rows,"HIT_RESOLVED",key=z["melee"],kind="melee",source=z["enemy"],target=seat)
        hit=one(rows,"DAMAGE_APPLIED",key=z["melee"],kind="melee",source=z["enemy"],target=seat)
        shot=one(rows,"CAST_COMMITTED",key=z["shot"],source=seat,target=z["enemy"],spell="SP_003")
        orb=one(rows,"DAMAGE_APPLIED",key=z["shot"],source=seat,target=z["enemy"],spell="SP_003",relation="enemy")
        ordered(attack,hit,shot,orb,z)
        loss=float(z["h0"])-float(z["h1"])
        dealt=float(z["e0"])-float(z["e1"])
        near(loss,40*.99**active,.023,"Native hero HP loss")
        near(float(hit["actual"]),float(z["h1"]),.012,"Post-hit native hero HP")
        near(hit.get("companion_armor",0),active,0,"Defensive companion component")
        near(hit.get("armor",0),active,0,"Effective defensive armor")
        near(dealt,10*(1+active/100),.016,"Native enemy HP loss")
        near(shot["damage"],10*(1+active/100),.001,"Cast damage")
        near(float(orb["actual"]),float(z["e1"]),.012,"Post-hit native enemy HP")
        output["players"][seat]={"hero_hp_loss":round(loss,5),"enemy_hp_loss":round(dealt,5)}
    if not travel:
        return output
    walk_ticks=spatial(rows,stage,"walk_tick",size)
    require(len(walk_ticks)==20,"Need twenty consecutive position measurements")
    for seat in range(1,live+1):
        z=one(rows,"COMPANION_WALK",stage=stage,seat=seat,ticks=20)
        start,end=int(z["from"]),int(z["tick"])
        if size==3 or events(rows,"COMPANION_WALK_READY"):
            ready=one(rows,"COMPANION_WALK_READY",stage=stage,seat=seat,tick=start)
            require(float(ready["dx"])>=32 and abs(float(ready["x"])-float(ready["start_x"])-float(ready["dx"]))<.001
                    and abs(float(ready["x"])-float(z["x0"]))<.001,"Actual owner movement was not established at sample start")
        require(list(walk_ticks)==list(range(start+1,end+1)) and end==start+20,"Wrong native time interval")
        for group in walk_ticks.values():
            require(int(group[2]["total"])==armor,"Armor changed mid-walk")
        speed=200*(1-(armor if seat==1 else 0)*.0025)
        near(z["road"],0,.0001,"Road contamination")
        near(z["speed"],speed,.02,"Speed attribute")
        dx,dy=float(z["x1"])-float(z["x0"]),float(z["y1"])-float(z["y0"])
        near(dx,speed,.22,"One second of forward displacement")
        near(dy,0,.12,"Cross-lane displacement")
        if seat==viewer:
            down=one(rows,"COMPANION_KEY",stage=stage,seat=viewer,key="W",down=1)
            up=one(rows,"COMPANION_KEY",stage=stage,seat=viewer,key="W",down=0)
            ingress=[r for r in events(rows,"INPUT",player=viewer,source="injected",mask=1) if down["_index"]<r["_index"]<z["_index"]]
            release=[r for r in events(rows,"INPUT",player=viewer,source="injected",mask=0) if r["_index"]>up["_index"]]
            require(len(ingress)==1 and release and int(ingress[0]["tick"])<start and int(release[0]["tick"])>=end,"Missing owner key synchronization")
        output["players"][seat].update(speed=speed,actual_cm=round(math.hypot(dx,dy),5))
    return output


def route(rows,viewer,size):
    result={}
    stages=[("approach","S",4,True),("separate","W",1,False)]
    if size==3: stages.append(("return_close","S",4,True))
    for stage,key,mask,inward in stages:
        trace=spatial(rows,stage,"move",size)
        samples=[(expected(group[size])[0],int(group[size]["part"])) for group in trace.values()]
        if size==3:
            require(all(int(group[2]["part"])==20 for group in trace.values()),"Stationary P2 contribution changed during P3 travel")
        ds=[entry[0] for entry in samples]
        require((ds[0]>500 and ds[-1]<=90) if inward else (ds[0]<100 and ds[-1]>=535), "Incomplete actual approach/retreat")
        require(all((b<=a+.001 if inward else b>=a-.001) for a,b in zip(ds,ds[1:])) and min(ds)<100 and max(ds)>500,"Direction/coverage mismatch")
        require(set(n for d,n in samples)==set(range(21)), "Walking did not traverse all 21 armor values")
        if viewer==size:
            a=one(rows,"COMPANION_KEY",stage=stage,key=key,seat=size,down=1)
            b=one(rows,"COMPANION_KEY",stage=stage,key=key,seat=size,down=0)
            require(any(a["_index"]<r["_index"]<b["_index"] for r in events(rows,"INPUT",source="injected",player=size,mask=mask)),
                    "Peer did not submit the movement intent")
        result[stage]={"ticks":len(samples),"first_cm":round(ds[0],3),"last_cm":round(ds[-1],3),"contributions_seen":sorted(set(n for d,n in samples))}
    return result


def verify(folder,suite):
    folder=Path(folder)
    size={"companionpair":2,"companiontrio":3}[suite]
    prefix=suite.upper()
    logs=sorted(folder.glob("lua_player??_*.log"))
    require(len(logs)==size,"Missing original client logs")
    base=surviving=None
    exit_counter=None
    report={}
    for viewer,path in enumerate(logs,1):
        rows=load(path,prefix)
        require(rows[0]["run"]==folder.name and rows[0]["client"]==str(viewer) and not events(rows,"CHEST_FIXTURE_POOL"),"Wrong room/run/catalog")
        one(rows,"READY",players=size,roster=",".join(map(str,range(1,size+1))))
        for seat in range(1,size+1):
            one(rows,"PEER",source=seat)
        leaving=size==3 and viewer==3
        if not leaving:
            end=one(rows,prefix+"_END",failures=0,owners=size)
            rows=[r for r in rows if r["_index"]<=end["_index"]]
        report[viewer]={"ordinary_chests":chests(rows,viewer,size)}
        stages=([(f"d{d}",max(0,min(20,(500-d)//20)),False,2) for d in [500,481,480,300,120,101,100]]
                +[("far",0,True,2),("near",20,True,2)] if size==2 else [("mixed",30,False,3),("stack",40,True,3),("before_exit",30,False,3)])
        report[viewer]["synchronized_routes"]=route(rows,viewer,size)
        if size==3:
            armed=one(rows,"COMPANION_EXIT_ARMED",seat=3)
            if leaving:
                call=one(rows,"COMPANION_NATIVE_EXIT",seat=3,api="player.exit_game")
                ordered(armed,call)
                exit_counter=int(call["counter_ns"])
            else:
                departures=events(rows,"HERO_LEFT",player=3)
                require(len(departures)==1 and departures[0]["reason"] in ("native_leave","native_disconnect","offline_status"),
                        "No real seat-departure notification on surviving client")
                ordered(armed,departures[0],one(rows,"COMPANION_DISTANCE",stage="departed",tag="steady",seat=3,live=0,part=0))
                stages.append(("departed",10,True,2))
                after=shared([r for r in rows if r["_index"]>armed["_index"]])
                require(surviving is None or surviving==after,"Survivors disagree after P3 departed")
                surviving=after
            current=shared([r for r in rows if r["_index"]<=armed["_index"]])
        else:
            current=shared(rows)
        report[viewer]["stages"]={s:steady(rows,viewer,size,s,a,w,n) for s,a,w,n in stages}
        require(base is None or base==current,"Clients disagree before exit")
        base=current
    result={"passed":True,"room":folder.name,"suite":suite,"shared_events":len(base),"survivor_events":len(surviving or []),"owners":report}
    if size==3:
        proof=json.loads((folder/"companion-exit.json").read_text(encoding="utf-8-sig"))
        require(proof["run"]==folder.name and proof["suite"]==suite and int(proof["seat"])==3
                and int(proof["pid"])>0 and int(proof["creation_filetime"])>0 and int(proof["job_root_pid"])>0
                and Path(proof["log_file"]).name==logs[2].name and proof["exit_code"]==0
                and int(proof["native_call_counter_ns"])==exit_counter and proof["method"]
                and proof["before_cleanup"] is True and 0<float(proof["marker_observed_qpc_s"])<=float(proof["observed_exit_qpc_s"]),
                "Missing OS-confirmed voluntary exit of the exact P3 client before cleanup")
        if proof["actions"]:
            peers=proof["peer_pids"]
            require(set(peers)=={"1","2"} and len({int(proof["pid"]),int(peers["1"]),int(peers["2"])})==3,
                    "Native exit confirmation must target a different PID from both surviving clients")
        result["departed_process"]=proof
    return result


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("suite",choices=("companionpair","companiontrio"));ap.add_argument("folder",type=Path);ap.add_argument("--out",type=Path)
    a=ap.parse_args()
    evidence=json.dumps(verify(a.folder,a.suite),ensure_ascii=False,indent=2)
    if a.out: a.out.write_text(evidence+"\n",encoding="utf-8")
    print(evidence)

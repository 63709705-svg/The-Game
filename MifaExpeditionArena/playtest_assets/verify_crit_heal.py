"""Reconcile native enemy damage, recipient HP, critical rolls and replay refusals."""
import argparse
import json
from pathlib import Path

from verify_build import load
from verify_companion import near
from verify_imprint import events, one, ordered, require
from verify_relic_catalog import catalog
from verify_relic_chests import native_pick


SHARED = set("""READY PEER CRIT_CATALOG CHEST_SPAWN CHEST_END RELIC_POOL RELIC_ACQUIRED CHOICE_INPUT_SYNC
CHOICE_APPLIED CRIT_BOX_SEED RELIC_CRIT_HEAL CRIT_OBS CRIT_SEED DAMAGE_APPLIED HIT_RESOLVED HIT_REJECTED
CRIT_REPLAY CRIT_FOLLOW BACKWATER_ARMOR CAST_COMMITTED AREA_CAST AREA_PULSE AREA_END""".split())
SOLO = ["ordinary", "critical", "high_crit", "overkill", "near_cap", "full"]
PAIR = ["single_owner", "both_owners", "pulse1", "pulse2", "pulse3"]


def chests(rows, viewer, size):
    pool=catalog(rows,"CRIT_CATALOG",11,size)
    targets=(["RL_024","RL_023","RL_014"] if viewer==1 else ["RL_014","RL_018","RL_024"])[:1 if size==1 else 3]
    result=[]
    for n,target in enumerate(targets,1):
        chest=f"ob014_{n}"
        opened=one(rows,"CHEST_END",id=chest,source="natural",outcome="opened")
        hand=one(rows,"RELIC_POOL",player=viewer,chest=chest,source="natural",seats=size)
        panel=one(rows,"CRIT_BOX_PANEL",seat=viewer,chest=chest,target=target,reward=hand["reward"],cards=hand["options"])
        pick=native_pick(rows,viewer,hand["reward"])
        grant=one(rows,"RELIC_ACQUIRED",player=viewer,reward=hand["reward"],option=target,origin="choice")
        seed=one(rows,"CRIT_BOX_SEED",chest=chest)
        ordered(one(rows,"CHEST_SPAWN",id=chest,source="natural"),seed,opened,hand,panel,pick,grant)
        require(set(hand["pool"].split(","))==pool and pick["option"]==target and target in panel["cards"].split(","),
                "Wrong native offer, chosen card or owner")
        pool.remove(target)
        result.append({"item":target,"chest":chest,"reward":hand["reward"],"seed":int(seed["seed"])})
    require(len(events(rows,"RELIC_ACQUIRED"))==size*len(targets),"Multiple relic grants")
    return result


def stage(rows,label,size):
    seed=one(rows,"CRIT_SEED",stage=label,chance=12)
    observations=events(rows,"CRIT_OBS",stage=label)
    num=size if label in ("single_owner","both_owners") else 1
    require([int(o["seat"]) for o in observations]==list(range(1,num+1)), "Missing owner observation")
    observed_rolls=[]
    out={}
    for o in observations:
        seat=int(o["seat"]); key=o["key"]; target=o["enemy"]
        hit=one(rows,"DAMAGE_APPLIED",key=key,source=seat,target=target,relation="enemy",kind="spell")
        resolved=one(rows,"HIT_RESOLVED",key=key,source=seat,target=target,relation="enemy")
        raw=float(hit["raw"])
        if label.startswith("pulse"):
            pulse=int(label[-1])
            zone=one(rows,"AREA_CAST",source=seat,spell="SP_013",target=target)
            triggered=one(rows,"AREA_PULSE",source=seat,id=zone["id"],pulse=pulse)
            require(key==f"r{zone['round']}.a{zone['id']}.p{pulse}.t{target}" and int(hit["tick"])==int(zone["tick"])+pulse*10,
                    "Wrong native vortex pulse")
            near(raw,float(zone["damage"]),.000002,"Area damage snapshot")
            ordered(zone,seed,triggered,resolved,hit,o)
        else:
            cast=one(rows,"CAST_COMMITTED",key=key,source=seat,target=target,spell="SP_003")
            near(raw,10,.00001,"Base orb damage")
            ordered(cast,seed,resolved,hit,o)
        critical=int(hit["critical"])
        roll=int(hit["crit_roll"])
        require(int(resolved["critical"])==critical==int(roll<=12)==int(label!="ordinary"),"Missing requested crit or miss")
        observed_rolls.append((hit["_index"],roll,int(hit["tick"])))
        hp0,hp1,foe0,foe1,maximum=[float(o[k]) for k in ("hp0","hp1","foe0","foe1","max")]
        # Reconstruct from the target's own native HP and the spell's damage snapshot.
        loss=foe0-foe1
        factor=2 if seat==2 or size==1 and label in ("high_crit","overkill","near_cap","full") else 1.5
        near(loss,min(foe0,raw*(factor if critical else 1)),.00001,label+" actual target HP")
        near(hit["before"],foe0,.006,"Damage ledger before")
        near(hit["actual"],foe1,.006,"Damage ledger after")
        held=seat==1 or label=="both_owners"
        require(bool(int(o["held"]))==held,"Incorrect observed ownership")
        delta=min(maximum-hp0,loss*.003) if critical and held else 0
        near(hp1-hp0,delta,.000001,label+" actual personal HP")
        payments=events(rows,"RELIC_CRIT_HEAL",key=key)
        if critical and held:
            require(len(payments)==1,"Valid critical contact paid zero or more than once")
            pay=payments[0]
            require(int(pay["player"])==seat and pay["target"]==target and float(pay["rate_pct"])==.3,"Wrong recipient/target/rate")
            for field,value in (("loss",loss),("before",hp0),("after",hp1),("max",maximum),("restored",delta)):
                near(pay[field],value,.000001,"Heal ledger "+field)
            ordered(hit,pay,o)
        else:
            require(not payments,"Noncritical or unowned hit paid")
        rep=one(rows,"CRIT_REPLAY",stage=label,seat=seat,key=key,ok=0)
        ordered(o,rep)
        require(rep["reason"] in ("duplicate","ineligible","closed_area","stale_actor"), "Unexpected replay refusal")
        near(rep["hp"],hp1,.000001,"Replay changed recipient HP")
        near(rep["foe"],foe1,.000001,"Replay changed enemy HP")
        if not label.startswith("pulse"):
            rejected=one(rows,"HIT_REJECTED",key=key,source=seat,target=target,reason=rep["reason"])
            ordered(o,rejected,rep)
        out[str(seat)]={"key":key,"enemy":int(target),"tick":int(hit["tick"]),"hp0":hp0,"hp1":hp1,"foe0":foe0,"foe1":foe1,
                        "loss":round(loss,9),"restored":round(hp1-hp0,9),"roll":roll,"critical":bool(critical),"held":held,
                        "armor0":int(o["armor0"]),"armor1":int(o["armor1"]),"duplicate_reason":rep["reason"],"seed":int(seed["seed"])}
    require([n[1] for n in sorted(observed_rolls)]==list(map(int,seed["rolls"].split(","))),"Observed rolls differ from seeded stream")
    require(len(set(n[2] for n in observed_rolls))==1,"The two native impacts must occur on the same tick")
    return out


def verify(folder,suite):
    folder=Path(folder)
    size={"crithealsolo":1,"crithealpair":2}[suite]
    logs=sorted(folder.glob("lua_player??_*.log"))
    require(len(logs)==size,"Wrong number of active clients")
    report={"passed":True,"suite":suite,"room":folder.name,"ordinary_chests":{}}
    previous=None
    for viewer,path in enumerate(logs,1):
        rows=load(path,suite.upper())
        require(rows[0]["run"]==folder.name and rows[0]["client"]==str(viewer) and not events(rows,"CHEST_FIXTURE_POOL"),"Wrong room/catalog")
        one(rows,"READY",players=size,roster="1" if size==1 else "1,2")
        end=one(rows,suite.upper()+"_END",failures=0,owners=size)
        rows=[r for r in rows if r["_index"]<=end["_index"]]
        report["ordinary_chests"][str(viewer)]=chests(rows,viewer,size)
        stages={s:stage(rows,s,size) for s in (SOLO if size==1 else PAIR)}
        payments=sum(x["critical"] and x["held"] for part in stages.values() for x in part.values())
        require(len(events(rows,"RELIC_CRIT_HEAL"))==payments,"Extra unaccounted healing payment")
        if size==1:
            near(stages["overkill"]["1"]["loss"],5,0,"Overkill must cap at five actual HP")
            require(stages["full"]["1"]["hp0"]==stages["full"]["1"]["hp1"]==stages["near_cap"]["1"]["hp1"]==100,
                    "Ceiling cases must finish at full health")
            require(0<stages["near_cap"]["1"]["restored"]<stages["high_crit"]["1"]["restored"],"Partial cap not exercised")
        else:
            holder=stages["single_owner"]["1"]
            require(holder["armor0"]==90 and holder["armor1"]==60 and holder["hp0"]<20<holder["hp1"],"No real tier crossing")
            f=one(rows,"CRIT_FOLLOW",seat=1,prior=60,current=90)
            attack=one(rows,"DAMAGE_APPLIED",key=f["key"],kind="melee",target=1,armor=60,backwater_armor=60)
            near(float(f["before"]),holder["hp1"],.000001,"Immediate follow-up starts at healed HP")
            near(float(f["before"])-float(f["after"]),.99**60,.000001,"Follow-up uses reduced armor")
            ordered(one(rows,"RELIC_CRIT_HEAL",key=holder["key"]),attack,f)
            require(int(attack["tick"])==holder["tick"],"Follow-up hit was not in the actual healing tick")
            pulse_hits=[stages[f"pulse{i}"]["1"] for i in (1,2,3)]
            require(all(a["enemy"]==b["enemy"] and b["tick"]==a["tick"]+10 and a["hp1"]==b["hp0"] for a,b in zip(pulse_hits,pulse_hits[1:])),
                    "Three pulses must hit one enemy on consecutive intervals")
            report["followup"]={"tick":int(f["tick"]),"key":f["key"],"hp0":float(f["before"]),"hp1":float(f["after"]),"armor_used":60,"armor_after":90}
        current=[{k:v for k,v in r.items() if k not in {"client","_index"}} for r in rows if r["event"] in SHARED]
        require(previous is None or current==previous,"Clients disagree on authoritative damage/healing")
        report["stages"]=stages
        previous=current
    report["shared_events"]=len(previous)
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("suite",choices=("crithealsolo","crithealpair"))
    p.add_argument("folder",type=Path)
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    result=json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2)
    if args.out: args.out.write_text(result+"\n",encoding="utf-8")
    print(result)

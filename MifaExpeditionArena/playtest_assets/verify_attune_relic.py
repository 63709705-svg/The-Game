"""Replay the actual native HP lost to each burn pulse and reconcile the native owner submissions."""
import argparse
import json
from pathlib import Path

from verify_build import load
from verify_companion import near
from verify_imprint import events, one, ordered, require
from verify_relic_chests import native_pick


ORB, VORTEX, FIRE, ICE = "SP_003", "SP_013", "EL_1", "EL_4"
SHARED = set("""TUNE_BUILD TUNE_HIT TUNE_BURN_HP CHOICE_INPUT_SYNC CHOICE_APPLIED RELIC_ACQUIRED
ATTUNE_THRESHOLD ATTUNE_QUEUED ATTUNE_APPLIED RELIC_POOL CHEST_END CAST_COMMITTED ELEMENT_APPLY
ELEMENT_TICK ELEMENT_SLOW ELEMENT_KNOCK DAMAGE_APPLIED TRAINING_LOCK""".split())


def read_choices(rows, viewer, size):
    labels = ["orb_first", "chest1", "vortex_first"]
    if size == 2:
        labels += ["orb_second", "chest2", "reset_first"]
    panels = events(rows, "TUNE_PANEL", seat=viewer)
    require([p["stage"] for p in panels] == labels, "Missing or repeated native owner panel")
    for p in panels:
        reward, target = p["reward"], p["wanted"]
        picked = native_pick(rows, viewer, reward)
        require(picked["option"] == target and target in p["options"].split(","), "Wrong native input")
        if p["stage"].startswith("chest"):
            require(target == ("RL_001" if viewer == 1 else "RL_014"), "Wrong relic")
            pool = one(rows, "RELIC_POOL", round=p["round"], player=viewer, reward=reward, source="natural")
            chest = one(rows, "CHEST_END", round=p["round"], id=pool["chest"], source="natural", outcome="opened")
            require(pool["options"] == p["options"], "Wrong displayed chest options")
            grant = one(rows, "RELIC_ACQUIRED", reward=reward, player=viewer, option=target, origin="choice")
            ordered(chest, pool, p, picked, grant)
        else:
            spell = VORTEX if p["stage"] == "vortex_first" else ORB
            node = 14 if p["stage"] == "orb_second" else 7
            expected = FIRE if p["stage"] in {"orb_first", "reset_first"} else ICE
            require(target == expected and p["spell"] == spell and int(p["node"]) == node, "Wrong element or spell")
            threshold = one(rows, "ATTUNE_THRESHOLD", round=p["round"], player=viewer, spell=spell, node=node)
            grant = one(rows, "ATTUNE_APPLIED", player=viewer, reward=reward, spell=spell, node=node, element=target)
            ordered(threshold, p, picked, grant)
            if size == 2 and p["stage"] == "vortex_first":
                first = one(rows, "CHOICE_INPUT_SYNC", source=viewer,reward=reward,reason="already_submitted",accepted=1)
                old = one(rows, "CHOICE_INPUT_SYNC", source=viewer,reward=reward,reason="wrong_round",accepted=0)
                ordered(grant,first,old)
                require(first["round"] == "1" and old["round"] == "2", "Wrong round on replay")
    require(len(events(rows, "ATTUNE_APPLIED")) == size * (2 if size == 1 else 4), "Duplicate or missing attunement")
    require(len(events(rows, "RELIC_ACQUIRED")) == size * (1 if size == 1 else 2), "Duplicate or missing relic")
    return [dict(stage=p["stage"],reward=p["reward"],option=p["wanted"]) for p in panels]


def check_build(rows, seat, size):
    # Reconstruct every slot from successful applications rather than trusting the reported count.
    slots, held, rn = {}, False, None
    for r in rows:
        if r["round"] != rn:
            slots, held, rn = {}, False, r["round"]
        if r.get("player") == str(seat):
            if r["event"] == "ATTUNE_APPLIED":
                key = (r["spell"], int(r["node"]))
                require(key not in slots, "Threshold applied twice")
                slots[key] = r["element"]
            if r["event"] == "RELIC_ACQUIRED" and r["option"] == "RL_001":
                held = True
        if r["event"] == "TUNE_BUILD" and r["seat"] == str(seat):
            require(int(r["count"]) == len(slots) and bool(int(r["held"])) == held
                    and int(r["bonus"]) == (10*len(slots) if held else 0), "Slot count or player bonus does not match receipts")
            for name, spell in [("orb", ORB), ("vortex", VORTEX)]:
                expected = [element for (s,_),element in sorted(slots.items()) if s == spell]
                require(r[name] == (",".join(expected) or "none"), "Personal spell elements do not match receipts")
    before=one(rows,"TUNE_BUILD",round=1,stage="before_relic",seat=seat,held=0,count=1,bonus=0)
    took=one(rows,"TUNE_BUILD",round=1,stage="took",seat=seat,held=int(seat==1),count=1,bonus=10 if seat==1 else 0)
    two=one(rows,"TUNE_BUILD",round=1,stage="two",seat=seat,count=2,orb=FIRE,vortex=ICE,bonus=20 if seat==1 else 0)
    ordered(before,took,two)
    if size==2:
        replayed=one(rows,"TUNE_BUILD",round=1,stage="already_submitted",seat=seat,count=2,orb=FIRE,vortex=ICE)
        finish=one(rows,"TRAINING_LOCK",round=1,outcome="loss",reason="all_down")
        start=one(rows,"TUNE_BUILD",round=2,stage="start",seat=seat,level=1,held=0,count=0,bonus=0,orb="none",vortex="none")
        reacquired=one(rows,"TUNE_BUILD",round=2,stage="took",seat=seat,held=int(seat==1),count=0,bonus=0)
        refused=one(rows,"TUNE_BUILD",round=2,stage="wrong_round",seat=seat,count=0,bonus=0)
        fresh=one(rows,"TUNE_BUILD",round=2,stage="reset_one",seat=seat,count=1,orb=FIRE,vortex="none",bonus=10 if seat==1 else 0)
        ordered(two,replayed,finish,start,reacquired,refused,fresh)


def damage(rows,label,seat):
    o = one(rows, "TUNE_HIT", stage=label, seat=seat)
    rn,key,target,level = int(o["round"]),o["key"],o["enemy"],int(o["level"])
    combo = label == "combo"
    burning = label not in {"plain","reset_zero"}
    bonus = {"one":10,"two":20,"combo":30,"reset_one":10}.get(label,0) if seat==1 else 0
    require(level == (14 if combo else 7) and int(o["bonus"]) == bonus
            and o["elements"] == (FIRE+","+ICE if combo else FIRE if burning else "none"), "Wrong cast snapshot")
    cast=one(rows,"CAST_COMMITTED",round=rn,key=key,source=seat,target=target,spell=ORB)
    hit=one(rows,"DAMAGE_APPLIED",round=rn,key=key,target=target,source=seat,kind="spell",relation="enemy")
    require(int(hit.get("critical",0))==0 and int(cast["level"])==level and cast["element1"]==(FIRE if burning else "none")
            and cast["element2"]==(ICE if combo else "none"),"Native spell or crit differs from comparison")
    a,b=float(o["before"]),float(o["after"])
    loss=a-b
    near(hit["before"],a,.006,"Initial HP")
    near(hit["actual"],b,.006,"HP after direct damage")
    near(cast["damage"],loss,.000002,"Actual direct hit")
    ordered(cast,hit,o)
    ticks=events(rows,"TUNE_BURN_HP",stage=label,seat=seat,hit=key,enemy=target)
    require(len(ticks)==(3 if burning else 0),"Missing or extra native HP samples")
    states=events(rows,"ELEMENT_APPLY",round=rn,hit=key,source=seat,target=target,spell=ORB)
    require(len(states)==(2 if combo else 1 if burning else 0),"Unexpected number of elemental states")
    deltas=[]
    if burning:
        fire=one(states,"ELEMENT_APPLY",element=FIRE,state=o["state"])
        prev=b
        for pulse,t in enumerate(ticks,1):
            key2=f"r{rn}.e{fire['state']}.p{pulse}"
            receipt=one(rows,"ELEMENT_TICK",round=rn,pulse=pulse,key=key2,element=FIRE,state=fire["state"],target=target,source=seat)
            applied=one(rows,"DAMAGE_APPLIED",round=rn,pulse=pulse,key=key2,kind="status",source=seat,target=target,spell=ORB)
            require(int(t["pulse"])==pulse and int(t["tick"])==int(hit["tick"])+pulse*10
                    and receipt["tick"]==applied["tick"]==t["tick"],"Unexpected burn schedule")
            ordered(fire,receipt,applied,t)
            x,y=float(t["before"]),float(t["after"])
            near(x,prev,.000001,"HP continuity")
            near(applied["before"],x,.006,"Status damage ledger before")
            near(applied["actual"],y,.006,"Status damage ledger after")
            near(x-y,loss/3*(1+bonus/100),.00001,"Actual native burn pulse")
            deltas.append(round(x-y,8))
            prev=y
    if combo:
        slow=one(states,"ELEMENT_APPLY",element=ICE)
        near(o["slow"],34,0,"Matched spell level frost strength")
        near(slow["strength"],34,0,"Native frost ledger")
        near(o["speed"],float(o["base"])*.66,1,"Slowed native speed")
        knock=one(rows,"ELEMENT_KNOCK",round=rn,hit=key,source=seat,target=target)
        near(o["knock"],120,1,"Actual displacement")
        near(knock["distance"],float(o["knock"]),.002,"Knock ledger")
    else:
        near(o["knock"],0,0,"Single element knock")
        near(o["slow"],0,0,"Single element slow")
    return {"key":key,"level":level,"elements":o["elements"],"bonus_pct":bonus,"direct":round(loss,8),
            "pulses":deltas,"base_speed":float(o["base"]),"speed":float(o["speed"]),"slow_pct":float(o["slow"]),"knock_cm":float(o["knock"])}


def verify(folder,suite):
    folder=Path(folder)
    size={"attunerelicsolo":1,"attunerelicpair":2}[suite]
    logs=sorted(folder.glob("lua_player??_*.log"))
    require(len(logs)==size,"Incorrect client count")
    result={"passed":True,"room":folder.name,"suite":suite,"choices":{}}
    previous=None
    for viewer,path in enumerate(logs,1):
        rows=load(path,suite.upper())
        end=one(rows,suite.upper()+"_END",owners=size,failures=0)
        rows=[r for r in rows if r["_index"]<=end["_index"]]
        require(rows[0]["run"]==folder.name and rows[0]["client"]==str(viewer) and not events(rows,"CHEST_FIXTURE_POOL"),"Wrong room or reward pool")
        result["choices"][str(viewer)]=read_choices(rows,viewer,size)
        labels=["plain","baseline","one","two"]+(["combo","reset_zero","reset_one"] if size==2 else [])
        stages={}
        for seat in range(1,size+1):
            check_build(rows,seat,size)
            for label in labels:
                stages.setdefault(label,{})[str(seat)]=damage(rows,label,seat)
            baseline=stages["baseline"][str(seat)]
            for label in ["plain","one","two"]+(["reset_zero","reset_one"] if size==2 else []):
                obs=stages[label][str(seat)]
                near(obs["direct"],baseline["direct"],.000002,"Matched level direct damage")
                for actual,base in zip(obs["pulses"],baseline["pulses"]):
                    near(actual/base,1+obs["bonus_pct"]/100,.000003,"Measured pulse multiplier versus same build")
        if size==2:
            for label in labels:
                a,b=stages[label]["1"],stages[label]["2"]
                near(a["direct"],b["direct"],.000002,"Peer direct damage")
                for key in ("base_speed","speed","slow_pct","knock_cm"):
                    near(a[key],b[key],.005,"Peer native control "+key)
                for mine,peer in zip(a["pulses"],b["pulses"]):
                    near(mine/peer,1+a["bonus_pct"]/100,.000003,"Actual burn ratio versus unowned peer")
        require(len(events(rows,"ELEMENT_TICK"))==sum(len(o["pulses"]) for part in stages.values() for o in part.values()),
                "Extra unmeasured burn pulse")
        shared=[{k:v for k,v in r.items() if k not in {"client","_index"}} for r in rows if r["event"] in SHARED]
        require(previous is None or previous==shared,"Clients disagree on attunement, damage or native HP")
        previous=shared
        result["stages"]=stages
    result["shared_events"]=len(previous)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("suite",choices=("attunerelicsolo","attunerelicpair"))
    p.add_argument("folder",type=Path)
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    out=json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2)
    if args.out: args.out.write_text(out+"\n",encoding="utf-8")
    print(out)

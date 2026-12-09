"""Check RL_023 damage and recovery against native contacts, HP, inputs and positions."""
import argparse
import json
import math
from pathlib import Path

from verify_build import load
from verify_companion import near
from verify_imprint import events, one, ordered, require
from verify_relic_catalog import catalog
from verify_relic_chests import native_pick


SHARED = set("""READY PEER BACK_CATALOG CHEST_SPAWN CHEST_END RELIC_POOL RELIC_ACQUIRED CHOICE_INPUT_SYNC
CHOICE_APPLIED BACK_BOX_SEED BACKWATER_ARMOR ARMOR_EDGE BACK_HIT DAMAGE_APPLIED HIT_RESOLVED
HERO_REGEN BACK_HEAL CAST_COMMITTED BACK_STRIKE BACK_WALK INPUT""".split())
STAGES = {"baseline":0, "down60":30, "down40":60, "low":90, "restored":0}


def points(hp, maximum):
    if hp * 100 <= maximum * 20:
        return 90
    if hp * 100 <= maximum * 40:
        return 60
    return 30 if hp * 100 <= maximum * 60 else 0


def chests(rows, viewer, size):
    pool = catalog(rows, "BACK_CATALOG", 10, size)
    targets = ("RL_023", "RL_019") if viewer == 1 else ("RL_014", "RL_018")
    awards = []
    for n, target in enumerate(targets[:size], 1):
        box = f"ob014_{n}"
        spawn = one(rows, "CHEST_SPAWN", id=box, source="natural")
        seed = one(rows, "BACK_BOX_SEED", chest=box)
        opened = one(rows, "CHEST_END", id=box, source="natural", outcome="opened")
        hand = one(rows, "RELIC_POOL", player=viewer, seats=size, chest=box, source="natural")
        panel = one(rows, "BACK_BOX_PANEL", seat=viewer, chest=box, target=target, cards=hand["options"], reward=hand["reward"])
        pick = native_pick(rows, viewer, hand["reward"])
        award = one(rows, "RELIC_ACQUIRED", player=viewer, reward=hand["reward"], option=target, origin="choice")
        require(set(hand["pool"].split(",")) == pool and pick["option"] == target and target in hand["options"].split(","),
                "Native hand differs from eligible catalog or desired item")
        ordered(spawn, seed, opened, hand, panel, pick, award)
        pool.remove(target)
        awards.append({"chest":box, "item":target, "seed":int(seed["seed"])})
    require(len(events(rows,"RELIC_ACQUIRED")) == size*size, "Extra or missing chest grant")
    return awards


def hits(rows, seat):
    reports = []
    for bound in (60, 40, 20):
        marks = []
        for label in ("above", "exact", "below"):
            stage = f"{label}{bound}"
            r = one(rows, "BACK_HIT", stage=stage, seat=seat)
            marks.append(r)
            hp0, hp1, maximum, raw = (float(r[k]) for k in ("hp0", "hp1", "max", "raw"))
            pre = points(hp0, maximum) if seat == 1 else 0
            post = points(hp1, maximum) if seat == 1 else 0
            require(int(r["prior"])==(pre if seat==1 else -1) and int(r["current"])==(post if seat==1 else -1),
                    "Cached armor disagrees with native pre/post HP")
            attack = one(rows, "HIT_RESOLVED", key=r["key"], kind="melee", source=r["enemy"], target=seat)
            damage = one(rows, "DAMAGE_APPLIED", key=r["key"], kind="melee", source=r["enemy"], target=seat)
            ordered(attack, damage, r)
            for e in (attack,damage):
                require(int(e.get("armor",0))==int(e.get("backwater_armor",0))==pre, "Wrong armor sampled by attack")
            if pre: near(damage["raw"], raw, .000002, stage+" raw")
            near(damage["before"], hp0, .006, stage+" before")
            near(damage["actual"], hp1, .006, stage+" native HP")
            near(hp0-hp1, raw*.99**pre, .003, stage+" damage using pre-hit armor")
            if label=="below":
                near(raw,1,0,"Same follow-up raw damage")
                require(hp1<maximum*bound/100,"Follow-up did not pass boundary")
            else:
                near(hp1,maximum*bound/100+(label=="above"),.00001,"Exact boundary or one point above")
            reports.append({"stage":stage,"tick":int(r["tick"]),"raw":raw,"hp0":hp0,"hp1":hp1,"max":maximum,
                            "armor_before":pre,"armor_after":post,"hp_loss":round(hp0-hp1,6)})
        ordered(*marks)
        require(len({r["tick"] for r in marks})==1 and all(float(a["hp1"])==float(b["hp0"]) for a,b in zip(marks,marks[1:])),
                "Crossing and follow-up did not use uninterrupted same-tick HP")
    require(len(events(rows,"BACK_HIT",seat=seat))==9, "Wrong number of measured incoming hits")
    return reports


def heals(rows, seat, previous):
    sampled = events(rows,"BACK_HEAL",seat=seat)
    actual = events(rows,"HERO_REGEN",player=seat)
    require(len(actual)==len(sampled)>0, "Every observed healing step requires a production heal")
    report=[]
    changes=[]
    for h,z in zip(actual,sampled):
        ordered(h,z)
        hp0,hp1,maximum=(float(z[k]) for k in ("hp0","hp1","max"))
        near(hp0,previous,.00001,"Unbroken healing progression")
        near(hp1,min(maximum,hp0+4),.002,"Native 4 HP regeneration")
        near(h["before"],hp0,.0006,"Regen start")
        near(h["after"],hp1,.0006,"Regen end")
        require(int(h["rate"])==4 and int(z["tick"])-int(h["tick"]) in (0,1), "Healing observer was stale")
        before=points(hp0,maximum) if seat==1 else 0
        after=points(hp1,maximum) if seat==1 else 0
        require(int(z["current"])==(after if seat==1 else -1),"Healing did not refresh cached armor")
        report.append({"tick":int(h["tick"]), "hp0":hp0, "hp1":hp1, "armor_before":before, "armor_after":after})
        if before!=after: changes.append((before,after))
        previous=hp1
    require(previous==maximum and changes==([(90,60),(60,30),(30,0)] if seat==1 else []),"Missing healing tier or full recovery")
    require(all(b["tick"]-a["tick"]==20 for a,b in zip(report,report[1:])),"Regen cadence")
    return report


def combined(rows, seat, viewer):
    out={}
    for stage,level in STAGES.items():
        armor=level if seat==1 else 0
        z=one(rows,"BACK_STRIKE",stage=stage,seat=seat,armor=armor)
        cast=one(rows,"CAST_COMMITTED",key=z["key"],source=seat,target=z["enemy"],spell="SP_003")
        hit=one(rows,"DAMAGE_APPLIED",key=z["key"],source=seat,target=z["enemy"],spell="SP_003",relation="enemy")
        ordered(cast,hit,z)
        loss=float(z["hp0"])-float(z["hp1"])
        damage=10*(1+armor/100)
        near(cast["damage"],damage,.001,stage+" cast")
        near(hit["actual"],float(z["hp1"]),.006,stage+" target HP")
        near(hit.get("armor_edge",0),armor,0,stage+" snapshotted armor")
        near(loss,damage,.013,stage+" enemy damage")
        samples=events(rows,"BACK_WALK",stage=stage,seat=seat)
        require([int(r["n"]) for r in samples]==list(range(21)), "Incomplete measured second")
        start=int(samples[0]["tick"])
        require([int(r["tick"]) for r in samples]==list(range(start,start+21)), "Non-consecutive movement ticks")
        speed=200*(1-armor*.0025)
        require(float(samples[0]["x"])-float(samples[0]["start_x"])>=32, "Walk measured before confirmed movement")
        for r in samples:
            near(r["road"],0,0,"Unexpected road contribution")
            near(r["speed"],speed,.015,stage+" move speed")
            require(int(r["armor"])==armor,"Armor changed inside a walk window")
        dx=float(samples[-1]["x"])-float(samples[0]["x"])
        dy=float(samples[-1]["y"])-float(samples[0]["y"])
        near(dx,speed,.08,stage+" measured second")
        near(dy,0,.02,stage+" lateral drift")
        frames=0
        for a,b in zip(samples,samples[1:]):
            step=float(b["x"])-float(a["x"])
            n=round(step/(speed/30))
            require(n in (1,2) and abs(step-n*speed/30)<.022,"Unexpected native frame increment")
            frames+=n
        require(frames==30,"Full-second window did not span 30 actual movement frames")
        if seat==viewer:
            down=one(rows,"BACK_KEY",stage=stage,seat=viewer,down=1)
            up=one(rows,"BACK_KEY",stage=stage,seat=viewer,down=0)
            require(any(down["_index"]<e["_index"]<samples[0]["_index"] for e in events(rows,"INPUT",source="injected",player=seat,mask=1)) and
                    any(up["_index"]<e["_index"] for e in events(rows,"INPUT",source="injected",player=seat,mask=0)), "No synchronized W input")
        out[stage]={"armor":armor, "enemy_hp_loss":round(loss,5), "speed":speed, "actual_cm":round(math.hypot(dx,dy),5),
                    "from_tick":start, "to_tick":start+20, "native_frames":frames}
    return out


def verify(folder,suite):
    folder=Path(folder)
    size={"backsolo":1,"backpair":2}[suite]
    logs=sorted(folder.glob("lua_player??_*.log"))
    require(len(logs)==size,"Wrong number of clients")
    reports={}
    prior=None
    for viewer,p in enumerate(logs,1):
        rows=load(p,suite.upper())
        require(rows[0]["run"]==folder.name and rows[0]["client"]==str(viewer) and not events(rows,"CHEST_FIXTURE_POOL"),"Wrong room or fixture catalog")
        one(rows,"READY",players=size,roster="1" if size==1 else "1,2")
        end=one(rows,suite.upper()+"_END",failures=0,owners=size)
        rows=[r for r in rows if r["_index"]<=end["_index"]]
        owned=chests(rows,viewer,size)
        for stage,armor in STAGES.items():
            caption=one(rows,"BACK_HUD",stage=stage,seat=viewer)["caption"]
            require((f"背水甲_+{armor}" in caption) if viewer==1 else ("背水甲" not in caption),"Wrong owner HUD")
        fixed_start=one(rows,"BACK_FIXED_BEGIN",seat=1,maximum="203.25") if size==1 else end
        ordinary=[r for r in rows if r["_index"]<fixed_start["_index"]]
        armor_events=events(ordinary,"BACKWATER_ARMOR")
        require([int(z["armor"]) for z in armor_events]==[0,30,60,90,60,30,0] and
                all(z["player"]=="1" and z["active"]=="1" for z in armor_events),"Unexpected personal tier transitions")
        measured=hits(rows,viewer)
        reports[viewer]={"ordinary_chests":owned, "hits":measured, "healing":heals(ordinary,viewer,measured[-1]["hp1"])}
        if size==1:
            checks=events(rows,"BACK_FIXED")
            require(len(checks)==3 and len({z["tick"] for z in checks})==1,"Missing same-tick fixed-point checks")
            ordered(one(rows,"BACK_HUD",stage="restored",seat=1),fixed_start,*checks,end)
            fixed=[]
            for z,(hp,armor) in zip(checks,((81.301,30),(81.3,60),(81.299,60))):
                near(z["requested"],hp,0,"Controlled decimal HP")
                near(z["hp"],hp,.000001,"Native HP near fractional boundary")
                near(z["max"],203.25,.000001,"Native fractional HP cap")
                require(int(z["armor"])==int(z["effective"])==armor,"Fractional 40% boundary disagrees")
                fixed.append({"requested_hp":hp,"native_hp":float(z["hp"]),"maximum":float(z["max"]),"armor":armor})
            reports[viewer]["fractional_cap"]=fixed
            require([int(x["armor"]) for x in events(rows,"BACKWATER_ARMOR") if x["_index"]>fixed_start["_index"]]==[30,60],
                    "Unexpected fractional tier transitions")
        if size==2:
            reports[viewer]["combined"]=combined(rows,viewer,viewer)
        current=[{k:v for k,v in r.items() if k not in {"_index","client"}} for r in rows if r["event"] in SHARED]
        require(prior is None or prior==current,"Native synchronized evidence differs between clients")
        prior=current
    return {"passed":True,"suite":suite,"room":folder.name,"shared_events":len(prior),"owners":reports}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("suite",choices=("backsolo","backpair"))
    p.add_argument("folder",type=Path)
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    result=json.dumps(verify(a.folder,a.suite),ensure_ascii=False,indent=2)
    if a.out: a.out.write_text(result+"\n",encoding="utf-8")
    print(result)

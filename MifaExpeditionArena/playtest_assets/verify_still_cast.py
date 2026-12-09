"""Rebuild RL_002's cast clock from successive unit coordinates and native committed casts."""
import argparse
import json
from collections import defaultdict
from math import hypot, isclose
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_relic_chests import native_pick


SHARED = set("""STCAST_TICK STCAST_ORDER CAST_COMMITTED DAMAGE_APPLIED TRAINING_LOCK CHEST_END
RELIC_POOL RELIC_ACQUIRED CHOICE_INPUT_SYNC STATIONARY_CAST""".split())
SOLO_WINDOWS = ("baseline", "stand", "walk", "rest")
PAIR_WINDOWS = ("peerwalk", "peerstop", "restart")


def receipt(rows, viewer, size):
    panel = one(rows, "STCAST_PANEL", seat=viewer, round=1)
    reward = panel["reward"]
    target = "RL_002" if viewer == 1 else "RL_014"
    pool = one(rows, "RELIC_POOL", reward=reward, player=viewer, source="natural")
    box = one(rows, "CHEST_END", id=panel["chest"], source="natural", outcome="opened")
    click = native_pick(rows, viewer, reward)
    grant = one(rows, "RELIC_ACQUIRED", reward=reward, player=viewer, option=target, origin="choice")
    require(target == panel["wanted"] == click["option"] and target in panel["cards"].split(",")
            and panel["cards"] == pool["options"] and len(events(rows, "RELIC_ACQUIRED")) == size,
            "Wrong native relic panel, choice or award count")
    ordered(box, pool, panel, click, grant)
    return reward


def per_seat(rows, seat, size):
    samples = events(rows, "STCAST_TICK", seat=seat)
    casts = defaultdict(list)
    for cast in events(rows, "CAST_COMMITTED", source=seat, spell="SP_003"):
        casts[(cast["round"],int(cast["tick"]))].append(cast)
    windows = SOLO_WINDOWS + (PAIR_WINDOWS if size == 2 else ())
    grouped = defaultdict(list)
    edges = []
    paused = []
    prev = None
    for s in samples:
        stage, tick, rn = s["stage"], int(s["tick"]), int(s["round"])
        held = rn == 1 and seat == 1 and stage != "baseline"
        if stage == "anchor":
            prev = s
            continue
        require(prev and s["round"] == prev["round"] and int(s["held"]) == int(held) and int(s["level"]) == 1,
                "Owner, level or round differs from the controlled comparison")
        dx,dy = (int(s[k])-int(prev[k]) for k in ("x","y"))
        distance = hypot(dx,dy)/1000
        previous_credit,credit = int(prev["credit"]),int(s["credit"])
        if stage == "pause":
            require(tick == int(prev["tick"]) and credit == previous_credit and distance == 0
                    and s["hp"] == prev["hp"], "Selection-style pause advanced the clock, damage or motion")
            paused.append(credit)
            prev = s
            continue
        require(tick == int(prev["tick"])+1 and s["target"] == prev["target"] and float(s["hp"]) > 0,
                "Sample skipped a combat tick or lost its live target")
        bonus = 20 if held and not distance else 0
        rate = 100 + bonus
        due,expected_credit = divmod(previous_credit+rate,2000)
        require(int(s["bonus"]) == bonus and isclose(float(s["freq"]),rate/100)
                and credit == expected_credit, f"{stage} P{seat} tick {tick}: wrong displacement/frequency/credit "
                f"(move {distance:.3f} cm, {previous_credit}+{rate} -> {credit}, observed bonus {s['bonus']})")
        batch = casts[(s["round"],tick)]
        require(len(batch) == due and all(c["target"] == s["target"] and int(c["level"]) == 1
                and c["shot"] == "1" and isclose(float(c["frequency"]),rate/100) for c in batch),
                f"{stage} P{seat} tick {tick}: actual committed casts differ from integrated clock")
        if int(prev["bonus"]) != bonus and stage.endswith("_edge"):
            edges.append({"stage":stage,"tick":tick,"before_credit":previous_credit,"after_credit":credit,
                          "before_pct":int(prev["bonus"]),"after_pct":bonus,"distance_cm":round(distance,3)})
        if stage in windows:
            grouped[stage].append((s,tick,distance,bool(batch)))
        prev = s
    require(len(paused)==15 and 0<=min(paused)==max(paused)<2000, "Paused cast credit changed")
    if seat==1:
        require(paused[0]>0, "Owner paused with an empty cast clock")
        require([e["stage"] for e in edges] == ["walk_edge","rest_edge"] and all(e["before_credit"]>0 for e in edges),
                "Expected two measured transitions with a nonempty running clock")
    else:
        require(not edges, "Teammate gained the owner's stationary bonus")
    out = {}
    for label in windows:
        values = grouped[label]
        require(len(values)==100 and [int(s["n"]) for s,*_ in values]==list(range(1,101)),
                f"Missing samples for {label}")
        walking = (label=="walk" and seat==1) or (label=="peerwalk" and seat==2)
        require(all((cm>0)==walking for _,_,cm,_ in values),f"{label} did not maintain native motion state")
        expected_fast = seat==1 and label in {"stand","rest","peerwalk","peerstop"}
        freq = 1.2 if expected_fast else 1
        hits = [t for _,t,_,committed in values if committed]
        gaps = [b-a for a,b in zip(hits,hits[1:])]
        require(len(hits)==int(5*freq) and set(gaps)==({16,17} if expected_fast else {20}),
                f"{label} actual counts/intervals do not match movement")
        require(float(values[-1][0]["hp"]) < float(values[0][0]["hp"]),f"{label} target never took damage")
        out[label] = dict(ticks=100,casts=len(hits),cast_ticks=hits,gaps=gaps,frequency=freq,
                          distance_cm=round(sum(cm for _,_,cm,_ in values),3))
    return out,edges,paused[0]


def verify(folder,suite):
    folder=Path(folder)
    size={"stillcastsolo":1,"stillcastpair":2}[suite]
    files=sorted(folder.glob("lua_player??_*.log"))
    require(len(files)==size,"Wrong client count")
    result=dict(passed=True,room=folder.name,suite=suite,stages={},choices={},edges={},pause_credit={},pause_frames=15)
    previous=None
    for viewer,path in enumerate(files,1):
        rows=load(path,suite.upper())
        end=one(rows,suite.upper()+"_END",failures=0,owners=size)
        rows=[r for r in rows if r["_index"]<=end["_index"]]
        require(rows[0]["run"]==folder.name and rows[0]["client"]==str(viewer) and not events(rows,"CHEST_FIXTURE_POOL"),
                "Wrong native room or pool")
        result["choices"][str(viewer)] = receipt(rows,viewer,size)
        if size==2:
            ordered(one(rows,"TRAINING_LOCK",round=1,outcome="loss",reason="all_down"),
                    one(rows,"STCAST_TICK",round=2,stage="anchor",seat=viewer,held=0,bonus=0))
        for seat in range(1,size+1):
            measured,edges,rem = per_seat(rows,seat,size)
            for label,values in measured.items():
                result["stages"].setdefault(label,{})[str(seat)]=values
            result["edges"][str(seat)] = edges
            result["pause_credit"][str(seat)] = rem
        shared = [{k:v for k,v in r.items() if k not in {"client","_index"}} for r in rows if r["event"] in SHARED]
        require(previous is None or previous==shared,"Synchronized positions, casts or receipt records disagree")
        previous=shared
    result["shared_events"]=len(previous)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=("stillcastsolo","stillcastpair"))
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    report=json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2)
    if args.out: args.out.write_text(report+"\n",encoding="utf8")
    print(report)

"""Verify an isolated movement-control run against the supervisor's monotonic process samples."""
import argparse
import json
from itertools import pairwise
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
PROJECT = Path.cwd() / "MifaExpeditionArena"
sys.path[:0] = [str(HERE), str(HERE.parent), str(PROJECT / "playtest_assets"), str(PROJECT)]
from verify_choices import events, one, read_native, require
from verify_soak30 import read_csv
from verify_unit_lifetime import read_point

DESIGN = [
    ("idle", "point", "move", "path"), ("point", "path", "idle", "move"),
    ("path", "move", "point", "idle"), ("move", "idle", "path", "point"),
]
UNITS, TICKS = 12, 800
DOSE = UNITS * TICKS


def distribution(values):
    return dict(values=values, median=median(values), minimum=min(values), maximum=max(values))


def verify(folder):
    logfile, = folder.glob("lua_player01_*.log")
    rows = read_native(logfile)
    require(len({r["run"] for r in rows}) == 1, "mixed run identifiers in native log")
    run = rows[0]["run"]
    one(rows, "MOVEMEM_END", failures=0, owners=1)
    require(one(rows, "MOVEMEM_CASE", **{"pass": 1})["name"] == "fixed_native_units_retired", "retirement case missing")
    fixture = one(rows, "MOVEMEM_FIXTURES", created=UNITS, warm_ticks=60, warm_orders=720)
    require(len(set(fixture["ids"].split(","))) == UNITS and int(fixture["moved"]) > 0, "warm-up/IDs incorrect")
    identity = json.loads((folder / "performance" / "target.json").read_text(encoding="utf-8"))
    cleanup = json.loads((folder / "cleanup.json").read_text(encoding="utf-8"))
    samples = read_csv(folder / "performance" / "process.csv")
    require(identity["run"] == cleanup["run"] == run and identity["pid"] == cleanup["pid"]
            and identity["creation_filetime"] > 0 and cleanup["remaining"] == 0
            and cleanup["verified_after_supervisor_cleanup"] and
            {int(s["pid"]) for s in samples} == {identity["pid"]}, "inconsistent process identity or cleanup")
    require(all(float(a["qpc_s"]) < float(b["qpc_s"]) for a,b in pairwise(samples)), "unordered OS samples")
    lanes=sorted(events(rows,"MOVEMEM_LANE"),key=lambda item:int(item["index"]))
    require([int(line["index"]) for line in lanes] == list(range(1,UNITS+1)) and
            [line["id"] for line in lanes] == fixture["ids"].split(","),"Native lane identities disagree")
    stamps={}
    value=0
    for tick in range(1,TICKS+1):
        for index,line in enumerate(lanes,1):
            x,y,dx,dy=[int(line[k]) for k in ("x","y","dx","dy")]
            sign=1 if ((tick-1)//30+index)%2==0 else -1
            scale=64+(tick*17+index*7)%25
            gx,gy=x+sign*(dx*scale//64),y+sign*(dy*scale//64)
            value=(value*31+x*3+y*5+gx*7+gy*11+index)%100000007
        if tick%100==0: stamps[tick]=value
    blocks = events(rows, "MOVEMEM_BLOCK")
    require([int(b["block"]) for b in blocks] == list(range(1,17)), "incomplete or duplicate measured blocks")
    require(len({b["stamp"] for b in blocks}) == 1 and len(events(rows, "LIFETIME_WINDOW")) == 32
            and len(events(rows, "LIFETIME_WINDOW_END")) == 32, "coordinate stream/stable window count changed")
    trials, paired, idle, prior_end = [], {}, {}, 0
    for group, order in enumerate(DESIGN, 1):
        measured = blocks[(group-1)*4:group*4]
        require(tuple(b["arm"] for b in measured) == order, "crossover order changed")
        effects = {}
        for b in measured:
            block, arm = int(b["block"]), b["arm"]
            actual = tuple(int(b[k]) for k in ("group","ticks","bundles","points","queries","reachable","orders"))
            path = DOSE if arm in ("path","move") else 0
            reachable,unreachable=int(b["reachable"]),int(b["unreachable"])
            expected = (group,TICKS,DOSE,0 if arm == "idle" else 2*DOSE,path,reachable,DOSE if arm=="move" else 0)
            require(actual==expected and 0<=reachable<=path and unreachable==path-reachable and int(b["stamp"])==stamps[TICKS],
                    f"workload or native query receipts differ in {block}")
            progress=[r for r in events(rows,"MOVEMEM_PROGRESS") if int(r["block"])==block]
            require([int(r["ticks"]) for r in progress]==list(stamps),f"Incomplete raw inputs for {block}")
            prev_yes,prev_no=0,0
            for r in progress:
                tick=int(r["ticks"]); yes,no=int(r["reachable"]),int(r["unreachable"])
                query_count=tick*UNITS if arm in ("path","move") else 0
                require(r["arm"]==arm and int(r["stamp"])==stamps[tick] and int(r["queries"])==yes+no==query_count and
                        yes>=prev_yes and no>=prev_no and int(r["orders"])==(tick*UNITS if arm=="move" else 0) and
                        int(r["points"])==(0 if arm=="idle" else 2*tick*UNITS),f"Raw milestone mismatch {block}/{tick}")
                prev_yes,prev_no=yes,no
            require((prev_yes,prev_no)==(reachable,unreachable),f"Return tally mismatch in {block}")
            maximum=[float(x) for x in one(rows,"MOVEMEM_TRAVEL",block=block,arm=arm)["max_cm"].split(",")]
            require(len(maximum)==UNITS and all(v>=0 for v in maximum) and
                    sum(v>4.001 for v in maximum)<=int(b["moved"])<=sum(v>=3.999 for v in maximum),f"Physical travel receipts differ in {block}")
            before = read_point(rows,samples,block,arm,"before")
            after = read_point(rows,samples,block,arm,"after")
            start,finish = int(b["start_ns"])/1e9, int(b["finish_ns"])/1e9
            require(prior_end <= before["start_qpc_s"] < before["end_qpc_s"] <= start < finish
                    <= after["start_qpc_s"] < after["end_qpc_s"], f"overlapping work/stable windows in {block}")
            for window in (before,after):
                timeline = [float(s["qpc_s"]) for s in samples if window["end_qpc_s"]-4 <= float(s["qpc_s"]) <= window["end_qpc_s"]]
                require(timeline[-1] - timeline[0] >= 1.9 and max(b-a for a,b in pairwise(timeline)) <= 2.1,
                        f"OS sample gap in block {block}")
            active_end = int(b["active_end_ns"])/1e9
            require(start < active_end <= finish and 41.999 <= finish-start <= 42.5,
                    f"42-second wall window exceeded its 0.5-second tolerance in {block}")
            prior_end = after["end_qpc_s"]
            fields = ("private_MiB","working_set_MiB")
            deltas = {k:after[k]-before[k] for k in fields}
            lua = {s:float(one(rows,"MOVEMEM_LUA",block=block,arm=arm,stage=s)["heap_KiB"]) for s in ("before","after")}
            deltas["lua_KiB"] = lua["after"] - lua["before"]
            trials.append(dict(block=block,group=group,arm=arm,native_points=int(b["points"]),queries=path,
                               orders=int(b["orders"]),reachable=reachable,unreachable=unreachable,max_travel_cm=maximum,moving_actors=int(b["moved"]),work_seconds=finish-start,active_work_seconds=active_end-start,
                               stable_before=before,stable_after=after,lua_KiB=lua,delta=deltas))
            effects[arm] = deltas
            if arm == "idle":
                for key,v in deltas.items():
                    idle.setdefault(key,[]).append(v)
        for a,b in [("point","idle"),("path","point"),("move","path")]:
            pair = paired.setdefault(f"{a}_minus_{b}", {})
            for metric, value in effects[a].items():
                pair.setdefault(metric,[]).append((value-effects[b][metric])*1000/DOSE)
    return dict(run=run,identity=identity,cleanup=cleanup,grid_calls_per_arm=38400,
                physical_move_blocks=[{"block":b["block"],"moving_actors":b["moving_actors"]} for b in trials if b["arm"]=="move"],
                point_native_calls_per_active_arm=76800,fixture_ids=fixture["ids"],blocks=trials,
                duration_seconds_by_arm={a:distribution([t["work_seconds"] for t in trials if t["arm"]==a]) for a in DESIGN[0]},
                idle_delta_per_block={k:distribution(v) for k,v in idle.items()},
                paired_delta_per_1000={pair:{k:distribution(v) for k,v in metrics.items()} for pair,metrics in paired.items()},
                denominator={"point_minus_idle":"1,000 coordinate pairs (2,000 dynamic point constructions)",
                             "path_minus_point":"1,000 native can_walk_to calls",
                             "move_minus_path":"1,000 move_to_pos submissions including native path/movement updates"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args()
    result = verify(args.folder)
    args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(result["paired_delta_per_1000"],ensure_ascii=False))

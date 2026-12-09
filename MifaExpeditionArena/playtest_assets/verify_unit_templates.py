"""Reconcile a counterbalanced unit-template probe with Windows samples from the same PID."""
import argparse
import json
from pathlib import Path
from statistics import mean, median

from verify_memory_attribution import difference, points, read_json, require, unique
from verify_resource_memory import evidence


ORDERS = [
    ("swap", "direct", "idle"), ("direct", "idle", "swap"), ("idle", "swap", "direct"),
    ("idle", "direct", "swap"), ("direct", "swap", "idle"), ("swap", "idle", "direct"),
]
METRICS = ("process_private_B", "private_commit_B", "process_ws_B", "lua_heap_B")


def verify(log, performance):
    target = read_json(performance / "target.json")
    require(target["image"].lower() == "game_x64h.exe" and target["pid"] > 0
            and target["creation_filetime"] > 0, "Missing native game identity")
    events = evidence(log, target)
    start = unique(events["RESOURCE_BEGIN"], blocks="18", pairs="0", unit_model_probe="1")
    case = unique(events["RESOURCE_CASE"], name="isolated_camp_unchanged", blocks="18", **{"pass": "1"})
    end = unique(events["RESOURCE_END"], cases="1", failures="0", owners="1")
    require(all(start[k] == case[k] for k in ("hero", "hp", "balance", "revision")), "Camp changed")
    rows = points(events, performance, target, ("resource_before", "resource_after"))
    require(len(rows) == 36 and len(events["RESOURCE_GC"]) == 36 and len(events["RESOURCE_BLOCK"]) == 18,
            "Incomplete collection")
    require(start["sequence"] < rows[0]["native"]["sequence"] and
            events["MEMDIAG_POINT_END"][-1]["sequence"] < case["sequence"] < end["sequence"], "Incorrect session order")
    groups, blocks, direct_keys = [], [], set()
    for group_index, order in enumerate(ORDERS, 1):
        group = {}
        for position, arm in enumerate(order, 1):
            block = (group_index-1)*3 + position
            before, after = rows[2*block-2:2*block]
            for row, stage in ((before, "resource_before"), (after, "resource_after")):
                require(row["stage"] == stage and row["cycle"] == 0 and row["round"] == 1 and
                        row["native"]["phase"] == "prepare" and row["snapshot"]["sink"] == arm and
                        row["snapshot"]["block"] == block, f"Wrong arm or phase in block {block}")
            ids = dict(block=str(block), pair=str(group_index), rep=str(position), sink=arm)
            load = unique(events["RESOURCE_LOAD_BEGIN"], **ids)
            receipt = unique(events["RESOURCE_BLOCK"], **ids)
            pre_gc = unique(events["RESOURCE_GC"], side="before", **ids)
            post_gc = unique(events["RESOURCE_GC"], side="after", **ids)
            markers = [pre_gc, before["native"], events["MEMDIAG_POINT_END"][before["point"]-1], load, receipt,
                       post_gc, after["native"], events["MEMDIAG_POINT_END"][after["point"]-1]]
            require(all(a["sequence"] < b["sequence"] for a,b in zip(markers, markers[1:])), "Unexpected GC order")
            require(receipt["family"] == "units" and receipt["mode"] == "burst" and
                    receipt["keys"] == "203042,203042,101479", "Unit mix changed")
            made = 0 if arm == "idle" else 80
            expected = dict(work_ticks=160, ttl_ticks=10, requested=80, attempts=80, schedule_updates=80,
                            scheduled_peak=5, scoped_after=0, alive_after=0, peak=0 if not made else 5,
                            created=made, updated=made, released=made, observed_dead=made, model_matches=made,
                            replacements=made if arm == "swap" else 0)
            require(all(int(receipt[k]) == value for k,value in expected.items()), f"Unit lifecycle mismatch, block {block}")
            keys = (int(receipt["crawler_type"]), int(receipt["spitter_type"]))
            if arm == "direct":
                require(keys[0] != keys[1] and 201339863 not in keys, "Incorrect derived templates")
                direct_keys.add(keys)
            else:
                require(keys == (201339863, 201339863), "Unexpected base template")
            delta = difference(before, after)
            group[arm] = {k: delta[k] for k in METRICS}
            blocks.append(dict(block=block, group=group_index, arm=arm, change=group[arm],
                               before={k:before["values"][k] for k in METRICS},
                               after={k:after["values"][k] for k in METRICS},
                               native=expected, template_keys=keys, window_samples=[before["window_samples"],after["window_samples"]]))
        groups.append(group)
    require(len(direct_keys) == 1, "Derived unit definitions changed between groups")
    contrasts = {}
    for left, right in (("swap", "direct"), ("direct", "idle"), ("swap", "idle")):
        metrics = {}
        for k in METRICS:
            values = [g[left][k]-g[right][k] for g in groups]
            metrics[k] = dict(paired_values=values, median=median(values), mean=mean(values),
                              median_excluding_first_group=median(values[1:]), mean_excluding_first_group=mean(values[1:]),
                              positive=sum(v > 0 for v in values), negative=sum(v < 0 for v in values))
        contrasts[f"{left}_minus_{right}"] = metrics
    return dict(target=target, duration_seconds=(int(case["counter_ns"])-int(start["counter_ns"]))/1e9,
                ordered_arms=ORDERS, checked_blocks=len(blocks), checked_windows=len(rows), blocks=blocks,
                comparisons=contrasts, native_units_created=960, native_removals_confirmed=960)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--performance", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.log, args.performance)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(f'Verified {report["checked_blocks"]} unit-template blocks and {report["checked_windows"]} memory windows.')

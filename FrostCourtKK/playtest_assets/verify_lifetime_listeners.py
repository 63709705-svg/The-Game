"""Compare per-life native death listener replacement with a stable per-unit dispatcher."""
import argparse
import json
from pathlib import Path
from statistics import median
from verify_unit_lifetime import read_point
from verify_choices import events, one, read_native, require
from verify_soak30 import read_csv



def verify_regions(folder, rows, target):
    path = folder / "performance" / "listener_regions.jsonl"
    if not path.exists():
        note = folder / "performance" / "listener_region_unavailable.json"
        return {"status": "no_metadata_file", "reason": json.loads(note.read_text(encoding="utf-8")) if note.exists() else None}
    raw = [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s.strip()]
    valid, rejected, reasons = {}, [], set()
    for r in raw:
        key = int(r["block"]), r["arm"], r["stage"]
        guard = dict(block=key[0], arm=key[1], stage=key[2])
        start = int(one(rows, "LISTENER_REGION_BEGIN", **guard)["counter_ns"]) / 1e9
        end = int(one(rows, "LISTENER_REGION_END", **guard)["counter_ns"]) / 1e9
        if (r["pid"], r["run"], r["creation_filetime"]) != (target["pid"], target["run"], target["creation_filetime"]):
            raise ValueError("Unmatched original-handle identity")
        if r["status"] != "sampled":
            reasons.add(r.get("reason", r["status"]))
            continue
        if not (start <= r["scan_start_qpc_s"] <= r["scan_end_qpc_s"] <= end):
            rejected.append(key)
            continue
        valid[key] = r
    deltas = []
    for (block, arm, stage), after in valid.items():
        before = valid.get((block, arm, "before"))
        if stage != "after" or before is None:
            continue
        a, b = before["private_allocations"], after["private_allocations"]
        keep, new, gone = set(a)&set(b), set(b)-set(a), set(a)-set(b)
        deltas.append({"block": block, "arm": arm, "existing_bases": len(keep), "new_bases": len(new), "gone_bases": len(gone),
                       "existing_net_commit_B": sum(b[k]["committed_B"]-a[k]["committed_B"] for k in keep),
                       "new_base_commit_B": sum(b[k]["committed_B"] for k in new),
                       "gone_base_commit_B": -sum(a[k]["committed_B"] for k in gone)})
    return {"guards_logged": len(raw), "valid_snapshots": len(valid), "outside_guard": rejected,
            "unavailable_or_skipped_reasons": sorted(reasons), "deltas": sorted(deltas,key=lambda item:item["block"])}

def verify(folder):
    log, = folder.glob("lua_player01_*.log")
    rows = read_native(log)
    done = one(rows, "LIFETIME_END", owners=1, failures=0)
    target = json.loads((folder / "performance" / "target.json").read_text(encoding="utf-8"))
    cleanup = json.loads((folder / "cleanup.json").read_text(encoding="utf-8"))
    samples = read_csv(folder / "performance" / "process.csv")
    require(done["run"] == target["run"] == cleanup["run"] and target["creation_filetime"] > 0 and
            target["pid"] == cleanup["pid"] and cleanup["remaining"] == 0 and cleanup["verified_after_supervisor_cleanup"]
            and {int(s["pid"]) for s in samples} == {target["pid"]}, "Unexpected process identity or exit receipt")
    blocks = events(rows, "LISTENER_BLOCK")
    expected = [(-2, "rebind"), (-1, "stable"), *enumerate(
        ("rebind", "stable", "stable", "rebind", "stable", "rebind", "rebind", "stable"), 1)]
    require([(int(b["block"]), b["arm"]) for b in blocks] == expected, "Incomplete or out-of-order treatment")
    all_ids, output = set(), []
    for b in blocks:
        key, arm = int(b["block"]), b["arm"]
        waves = 2 if key < 0 else 16
        lives = waves * 12
        require(tuple(int(b[k]) for k in ("made", "removed", "revived", "deaths", "drops", "cleared", "binds", "unbinds")) ==
                (12, 12, lives-12, lives, lives, lives, lives if arm == "rebind" else 12, lives if arm == "rebind" else 12),
                f"Native/drop count mismatch in block {key}")
        low = one(rows, "LIFETIME_WINDOW_END", stage="before", block=key, arm=arm)["_index"]
        drops = [r for r in events(rows, "XP_ORB_DROP") if low < r["_index"] < b["_index"]]
        ids = {r["id"] for r in drops}
        expected_ids = {f'r1.e{100000+(key+3)*192+n}.l1' for n in range(1,lives+1)}
        require(ids == expected_ids and len(drops) == lives and not all_ids.intersection(ids) and
                sum(int(r["amount"]) for r in drops) == waves * 52, f"Actual unique XP drops do not match block {key}")
        all_ids.update(ids)
        before = read_point(rows, samples, key, arm, "before")
        after = read_point(rows, samples, key, arm, "after")
        if key > 0:
            output.append({"block": key, "arm": arm, "deaths": lives, "unique_drops": len(ids), "binds": int(b["binds"]),
                           "host": {k: int(b[k]) for k in ("host_entries","max_host","unique_valid","unique_removed","weak_lives_after_gc","weak_hosts_after_gc","weak_triggers_after_gc")},
                           "before": before, "after": after,
                           "private_delta_MiB": after["private_MiB"] - before["private_MiB"],
                           "working_set_delta_MiB": after["working_set_MiB"] - before["working_set_MiB"]})
    pairs = []
    for index in range(0, len(output), 2):
        values = {b["arm"]: b["private_delta_MiB"] for b in output[index:index+2]}
        pairs.append(values["rebind"]-values["stable"])
    return {"run": done["run"], "pid": target["pid"], "blocks": output, "exit": cleanup, "regional_metadata": verify_regions(folder, rows, target),
            "rebind_minus_stable_MiB": pairs, "paired_median_MiB": median(pairs)}


def compare_gc_fix(original, fixed):
    before, after = original["blocks"], fixed["blocks"]
    require(len(before) == len(after) == 8 and original["run"] != fixed["run"], "Need independent eight-block runs")
    summary = []
    for old, new in zip(before, after):
        require(all(old[k] == new[k] for k in ("block", "arm", "deaths", "unique_drops", "binds")),
                "Native functional workload changed between SDK versions")
        old_host, new_host = old["host"], new["host"]
        removed_key = "unique_removed"
        for host in (old_host, new_host):
            require(host["unique_valid"] == 12 and all(host[k] == 0 for k in (
                "weak_lives_after_gc", "weak_hosts_after_gc", "weak_triggers_after_gc")), "Unexpected host or weak lifetime")
        if new["arm"] == "rebind":
            require(new_host["host_entries"] < old_host["host_entries"] and new_host[removed_key] < old_host[removed_key]
                    and new_host["max_host"] <= 10, "Periodic compaction did not reduce per-host stale entries")
        else:
            require(old_host == new_host and new_host["host_entries"] == 12, "Stable-dispatch control changed")
        require(new_host["host_entries"] == new_host["unique_valid"] + new_host[removed_key],
                "Duplicate trigger references survived current compaction")
        summary.append({"block": new["block"], "arm": new["arm"], "deaths_checked": new["deaths"],
                        "old_host": old_host, "fixed_host": new_host})
    return {"original_run": original["run"], "fixed_run": fixed["run"], "blocks": summary}


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--compare-original", type=Path,
                        help="Compare retained host entries against a verified listener run from before the GC fix")
    args=parser.parse_args()
    report=verify(args.folder)
    if args.compare_original:
        previous = json.loads(args.compare_original.read_text(encoding="utf-8"))
        report["gc_fix_comparison"] = compare_gc_fix(previous, report)
    args.out.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    print(report["rebind_minus_stable_MiB"], report["paired_median_MiB"])

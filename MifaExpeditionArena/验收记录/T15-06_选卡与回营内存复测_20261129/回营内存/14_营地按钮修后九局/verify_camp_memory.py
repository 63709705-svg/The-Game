"""Reconcile natural expeditions, camp reloads and same-process Windows memory counters."""
import argparse
import csv
import json
from pathlib import Path
from statistics import median
import sys

ASSETS = Path(__file__).resolve().parent
sys.path[:0] = [str(ASSETS), str(ASSETS.parent)]
from verify_choices import events, one, read_native, require
from verify_soak30 import CLEAN, qpc, read_csv, scenario
from verify_soak_rules import check_rules


def read_windows(rows, counters, count):
    starts = events(rows, "CAMP_MEMORY_BEGIN")
    ends = events(rows, "CAMP_MEMORY_END")
    expected = list(range(count + 1))
    require([int(r["cycle"]) for r in starts] == [int(r["cycle"]) for r in ends] == expected,
            "Need the initial camp and each reloaded camp exactly once")
    windows = []
    for cycle, (start, end) in enumerate(zip(starts, ends)):
        first, last = qpc(start), qpc(end)
        require(start["phase"] == end["phase"] == "prepare" and int(end["revision"]) == cycle and
                10 <= last - first < 12 and int(end["heroes"]) == int(end["tracked_units"]) == 1 and
                all(int(end[k]) == 0 for k in CLEAN), f"Unstable camp or missing cleanup after round {cycle}")
        within = [r for r in counters if first <= float(r["qpc_s"]) <= last]
        tail = [r for r in within if float(r["qpc_s"]) >= last - 4]
        require(len(tail) >= 3 and len(within) >= 7, f"Too few process samples for camp {cycle}")
        result = dict(cycle=cycle, window_qpc_start_s=first, window_qpc_end_s=last,
                      window_samples=len(within), final_four_s_samples=len(tail),
                      gc_lua_kib=float(start["lua_kib"]), revision=int(end["revision"]), balance=int(end["balance"]))
        for column, key in (("private_B", "private"), ("working_set_B", "working_set")):
            values = [int(r[column]) for r in tail]
            result[key + "_median_B"] = median(values)
            result[key + "_range_B"] = max(values) - min(values)
        windows.append(result)
    return windows


def trend(windows, key):
    values = [item[key + "_median_B"] / 1048576 for item in windows]
    changes = [v - p for p, v in zip(values, values[1:])]
    return {"cycles": [item["cycle"] for item in windows], "first_MiB": values[0], "last_MiB": values[-1],
            "last_minus_first_MiB": values[-1] - values[0], "min_MiB": min(values), "max_MiB": max(values),
            "range_MiB": max(values) - min(values), "changes_MiB": changes,
            "positive_intervals": sum(d > 0 for d in changes), "negative_intervals": sum(d < 0 for d in changes)}


def verify_ordinary_lifetimes(rows):
    seen, live, free, occupied, dead_ticks, dropped = set(), {}, {}, {}, {}, set()
    created = reused = retired = peak = 0
    results = []
    for row in rows:
        event = row["event"]
        cycle = int(row["round"])
        if event == "ENEMY_CREATED":
            actor = cycle, int(row["target"])
            unit = int(row["unit"])
            kind = row["kind"]
            require(actor not in seen and unit not in live, f"Reused active actor or physical unit: {actor}/{unit}")
            seen.add(actor)
            live[unit] = actor
            managed = row["managed"] == "1"
            occupied[actor] = unit, managed, kind
            if row["reused"] == "1":
                require(managed and free.pop(unit, None) == (cycle, kind), f"Missing clean retirement: {actor}/{unit}")
                reused += 1
            elif managed:
                require(unit not in free, f"Duplicate physical unit allocation: {actor}/{unit}")
                created += 1
            peak = max(peak, sum(entry[1] for entry in occupied.values()) + len(free))
        elif event in ("UNIT_DIED", "XP_ORB_DROP"):
            actor = cycle, int(row["source" if event == "XP_ORB_DROP" else "target"])
            if actor in occupied:
                if event == "UNIT_DIED":
                    require(actor not in dead_ticks, f"Duplicate death: {actor}")
                    dead_ticks[actor] = int(row["tick"])
                else:
                    require(actor in dead_ticks and actor not in dropped, f"Missing death or duplicate orb: {actor}")
                    dropped.add(actor)
        elif event == "ACTOR_REMOVED":
            actor = cycle, int(row["target"])
            if actor not in occupied:
                continue
            unit, managed, kind = occupied.pop(actor)
            require(live.pop(unit) == actor and unit == int(row["unit"]), f"Wrong unit retired for {actor}")
            if row["retained"] == "1":
                require(managed and actor in dropped and int(row["tick"]) >= dead_ticks[actor] + 20
                        and row["reason"] == "retired" and unit not in free, f"Early retirement: {actor}")
                free[unit] = cycle, kind
                retired += 1
        elif event == "ENEMY_LIFETIME_FALLBACK":
            unit = int(row["unit"])
            require(unit in free, f"Removed an unknown idle unit: {unit}")
            del free[unit]
        elif event == "ENEMY_LIFETIME_CLEAR":
            require(not live and not occupied and int(row["remaining"]) == 0, f"Ordinary enemy survived clear: {cycle}")
            require((created, reused, retired, len(free), peak) == tuple(int(row[k]) for k in
                    ("created", "reused", "retired", "inactive_removed", "peak")) and peak <= int(row["limit"]),
                    f"Native lifetime totals do not match individual receipts in round {cycle}")
            results.append(dict(round=cycle, reason=row["reason"], native_created=created, reused=reused,
                                retired=retired, inactive_removed=len(free), peak=peak, limit=int(row["limit"])))
            free.clear()
            created = reused = retired = peak = 0
    require(not live and not occupied and not free, "Ordinary units survived final camp return")
    return results


def verify(root):
    log, = root.glob("lua_player01_*.log")
    rows = read_native(log)
    start, _, _, _, native = scenario(rows)
    comparison = one(rows, "SOAK30_COMPARISON", seed=150628, enemy_models="direct", shard_labels="reuse")
    native["comparison"] = {k: comparison[k] for k in ("seed", "enemy_models", "shard_labels")}
    require(start.get("minimum_rounds") == "9" and int(native["rounds"]) == 9 and
            not events(rows, "SOAK30_CYCLE_DEFEAT") and not events(rows, "SOAK30_CAPTURE"),
            "The workload must cover exactly nine natural rounds without screenshot captures")
    decisions = [row for row in events(rows, "SOAK30_CASE", **{"pass": 1}) if row["name"] == "natural_field_end"]
    require([int(r["round"]) for r in decisions] == list(range(1, native["rounds"] + 1)),
            "A round did not end naturally")
    rules, _ = check_rules(log, rows)
    require(len(rules["rounds"]) == native["rounds"], "Missing gameplay settlements")
    for cycle, hit, decision in zip(native["cycles"], rules["rounds"], decisions):
        payload = one(rows, "TRAINING_PAYLOAD", match=cycle["match"])
        cycle.update(outcome=payload["outcome"], reason=payload["reason"], field_ticks=int(decision["field_ticks"]),
                     unique_damage_events=hit["unique_hits"])
    perf = root / "performance"
    identity = json.loads((perf / "target.json").read_text(encoding="utf-8"))
    exited = json.loads((root / "cleanup.json").read_text(encoding="utf-8"))
    counters = read_csv(perf / "process.csv")
    stamps = [float(r["qpc_s"]) for r in counters]
    require(identity["run"] == exited["run"] == start["run"] and identity["creation_filetime"] > 0 and
            identity["image"].lower() == "game_x64h.exe" and identity["pid"] == exited["pid"] and
            exited["remaining"] == 0 and exited["verified_after_supervisor_cleanup"] and
            {int(r["pid"]) for r in counters} == {identity["pid"]} and stamps and
            all(a < b for a, b in zip(stamps, stamps[1:])) and stamps[-1] < exited["qpc_s"],
            "Missing or conflicting process identity, sample order or exit evidence")
    windows = read_windows(rows, counters, native["rounds"])
    for round_data, window in zip(native["cycles"], windows[1:]):
        require(round_data["balance"] == window["balance"] and round_data["revision"] == window["revision"],
                "Camp memory reading is not associated with the reloaded settlement")
    segments = {"all_completed": windows[1:], "last_five": windows[-5:]}
    if events(rows, "ENEMY_LIFETIME_CLEAR"):
        lifetimes = verify_ordinary_lifetimes(rows)
        require({entry["round"] for entry in lifetimes if entry["reused"] > 0} == set(range(1, native["rounds"] + 1)),
                "A natural round did not exercise ordinary-unit reuse")
        native["ordinary_enemy_lifetimes"] = lifetimes
    return {"run": start["run"], "process": identity, "exit": exited, "gameplay": native,
            "camp_windows": windows, "memory_trends": {
                name: {key: trend(values, key) for key in ("private", "working_set")} for name, values in segments.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--csv", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.evidence)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    windows = report["camp_windows"]
    with args.csv.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=windows[0].keys())
        writer.writeheader()
        writer.writerows(windows)
    print(f"{report['gameplay']['rounds']} natural settlements, {len(windows)} camp windows, confirmed process cleanup.")


if __name__ == "__main__":
    main()

"""Compare two verified ten-round natural expeditions with the same camp sampling protocol."""
import argparse
import json
from pathlib import Path


def read(path):
    report = json.loads(path.read_text(encoding="utf-8"))
    windows, games = report["camp_windows"], report["gameplay"]["cycles"]
    assert [int(w["cycle"]) for w in windows] == list(range(11))
    assert [int(g["round"]) for g in games] == list(range(1, 11))
    assert report["exit"]["remaining"] == 0 and all(g["field_ticks"] >= 1 for g in games)
    return report


TRACE_EVENTS = {"UNIT_ACTION", "ENEMY_SPAWN", "ENEMY_TARGET", "CAST_COMMITTED", "SPELL_CONTACT",
                "HIT_RESOLVED", "DAMAGE_APPLIED", "UNIT_DIED", "XP_ORB_DROP", "XP_PICKUP", "EXPEDITION_SPAWN"}


def encounter_evidence(folder):
    log, = folder.glob("lua_player01_*.log")
    rounds, trace, ordinary, configurations = {}, {}, set(), []
    with log.open("rb") as stream:
        for line in stream:
            if b"[MIFA]" not in line:
                continue
            msg = line.split(b"[MIFA]", 1)[1]
            event = msg.split(b" event=", 1)[1].split(None, 1)[0].decode()
            if event == "SOAK30_COMPARISON":
                parts = dict(item.split(b"=", 1) for item in msg.split() if b"=" in item)
                configurations.append(tuple(parts[k] for k in (b"seed", b"enemy_models", b"shard_labels")))
                continue
            if event not in {"ENEMY_CREATED", "UNIT_DIED", "XP_PICKUP", "PACE_CHOICE", "SPIT_FIRE"} and not (
                    b" round=1 " in msg and event in TRACE_EVENTS):
                continue
            values = dict(item.split("=", 1) for item in msg.decode("utf-8").split() if "=" in item)
            cycle, tick = int(values["round"]), int(values["tick"])
            if not 1 <= cycle <= 10 or tick == 0:
                continue
            counts = rounds.setdefault(cycle, dict(ordinary_spawns=0, fresh_units=0, reused_units=0,
                                      ordinary_deaths=0, enemy_deaths_including_boss=0, pickups=0, choices=0, acid_shots=0))
            if event == "ENEMY_CREATED":
                counts["ordinary_spawns"] += 1
                counts["reused_units" if values.get("reused") == "1" else "fresh_units"] += 1
                ordinary.add((cycle, values["target"]))
                if cycle == 1 and values.get("reused") == "1" and "first_reuse" not in trace:
                    trace["first_reuse"] = {k: values[k] for k in ("tick", "target", "unit", "model", "kind")}
            elif event == "UNIT_DIED" and values["team"] == "enemy":
                counts["enemy_deaths_including_boss"] += 1
                counts["ordinary_deaths"] += (cycle, values["target"]) in ordinary
            elif event in ("XP_PICKUP", "PACE_CHOICE", "SPIT_FIRE"):
                counts[{"XP_PICKUP": "pickups", "PACE_CHOICE": "choices", "SPIT_FIRE": "acid_shots"}[event]] += 1
            if cycle == 1 and tick <= 1500 and event in TRACE_EVENTS:
                trace.setdefault(event, []).append({k: v for k, v in values.items()
                        if k not in ("client", "round", "mode", "run", "unit", "template", "counter_ns")})
    assert set(rounds) == set(range(1, 11))
    assert configurations == [(b"150628", b"direct", b"reuse")], "Natural workload settings do not match"
    return rounds, trace


def compare_first_field(old, new):
    differences = {}
    for event in sorted(TRACE_EVENTS):
        a, b = old.get(event, []), new.get(event, [])
        common = 0
        for prev, curr in zip(a, b):
            if prev != curr:
                break
            common += 1
        differences[event] = {"matching_leading_records": common, "baseline_records": len(a),
                              "candidate_records": len(b), "baseline_first_difference": a[common] if common < len(a) else None,
                              "candidate_first_difference": b[common] if common < len(b) else None}
    if "first_reuse" in new:
        first = new["first_reuse"]
        differences["first_reuse"] = dict(first)
        for label, trace in (("baseline", old), ("candidate", new)):
            walks = [r for r in trace["UNIT_ACTION"] if r["actor"] == first["target"] and r["action"] == "walk"]
            differences["first_reuse"][label + "_first_walk_tick"] = int(walks[0]["tick"]) if walks else None
    return differences


def compare(old, new):
    result = {"baseline_run": old["run"], "candidate_run": new["run"], "rounds": [], "changes": {}}
    for prev, curr, a, b in zip(old["gameplay"]["cycles"], new["gameplay"]["cycles"],
                                old["camp_windows"][1:], new["camp_windows"][1:]):
        row = {"round": curr["round"]}
        for name, game, window in (("baseline", prev, a), ("candidate", curr, b)):
            row[name] = {k: game[k] for k in ("field_ticks", "kills", "unique_damage_events", "outcome", "balance")}
            row[name].update(private_MiB=window["private_median_B"] / 1048576,
                             working_set_MiB=window["working_set_median_B"] / 1048576)
        result["rounds"].append(row)
    for span in ("all_completed", "last_five"):
        result["changes"][span] = {}
        for counter in ("private", "working_set"):
            baseline = old["memory_trends"][span][counter]["last_minus_first_MiB"]
            candidate = new["memory_trends"][span][counter]["last_minus_first_MiB"]
            result["changes"][span][counter] = {
                "baseline_MiB": baseline, "candidate_MiB": candidate, "reduction_MiB": baseline - candidate,
                "reduction_percent": (baseline - candidate) * 100 / baseline if baseline else None}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = compare(read(args.baseline), read(args.candidate))
    traces = {}
    for label, path in (("baseline", args.baseline), ("candidate", args.candidate)):
        counts, traces[label] = encounter_evidence(path.parent)
        for row in result["rounds"]:
            row[label].update(counts[row["round"]])
    result["first_field_through_tick_1500"] = compare_first_field(traces["baseline"], traces["candidate"])
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result["changes"], ensure_ascii=False))

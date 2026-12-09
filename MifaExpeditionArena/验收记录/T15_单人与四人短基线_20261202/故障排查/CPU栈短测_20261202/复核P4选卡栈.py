"""Align P4 native context snapshots and thread CPU counters with this room's DXGI frames."""
import argparse
import csv
import json
from pathlib import Path
import struct


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def point(frame):
    if not frame:
        return None
    return {k: frame[k] for k in ("module", "rva", "nearest_symbol", "symbol_offset") if k in frame}


def interval(sample):
    return sample["before_qpc"], sample["second_capture_end_qpc"]


def cpu_deltas(first, last):
    return sorted(
        ({"tid": tid, "cpu_ms": (last[tid] - first[tid]) / 10_000}
         for tid in first.keys() & last.keys() if last[tid] > first[tid]),
        key=lambda row: (-row["cpu_ms"], row["tid"]),
    )


def examine_samples(records, start, end):
    usable = [r for r in records if start <= interval(r["sample"])[0]
              and interval(r["sample"])[1] <= end]
    usable.sort(key=lambda r: interval(r["sample"])[0])
    observations, counter_sets = {}, []
    capture_details = []
    for rec in usable:
        sample = rec["sample"]
        a, b = interval(sample)
        capture_details.append({"qpc_start": a, "qpc_end": b, "observed_offset_ms": (a - start) * 1000,
                                "context_capture_cost_ms": [sample["capture_ms"], sample["second_capture_ms"]],
                                "sample_and_unwind_ms": (sample["after_release_qpc"] - a) * 1000})
        counts_start, counts_end = {}, {}
        for t in sample["threads"]:
            tid = t["tid"]
            ident = (tid, t["thread_created"])
            counts_start[ident] = t["first_kernel_100ns"] + t["first_user_100ns"]
            if t["second_kernel_100ns"] is not None:
                counts_end[ident] = t["second_kernel_100ns"] + t["second_user_100ns"]
            observations.setdefault(tid, []).append({
                "qpc": a, "role": t["role"], "status": t["stack_status"],
                "first_leaf": point(t["first_pc"]), "second_leaf": point(t.get("second_pc")),
                "frames": [point(f) for f in t["frames"]], "texture_clear_counts": t.get("texture_clear_counts"),
            })
        counter_sets.append((counts_start, counts_end))
    ranked = []
    if len(counter_sets) >= 2:
        for row in cpu_deltas(counter_sets[0][0], counter_sets[-1][1]):
            tid, born = row["tid"]
            ranked.append({"tid": tid, "created": born, "cpu_ms": row["cpu_ms"]})
    return {"captures": capture_details, "selected_threads_cpu": ranked,
            "threads": observations}


def load_cpu(folder, pid, spans):
    meta = load(folder / "receipt.json")
    assert pid in meta["pids"]
    schema = struct.Struct(meta["row_schema"])
    batches = {}
    with (folder / "threads.bin").open("rb") as stream:
        while block := stream.read(schema.size * 8192):
            for q, p, tid, k, u, _, state, why in schema.iter_unpack(block):
                if p == pid and any(a <= q <= b for a, b in spans):
                    batches.setdefault(q, {})[tid] = (k + u, state, why)
    return batches


def counters(batches, faults, presenter, start, end):
    times = sorted(t for t in batches if start <= t <= end)
    ranked = []
    if len(times) >= 2:
        first, last = (batches[t] for t in (times[0], times[-1]))
        ranked = cpu_deltas({tid: r[0] for tid, r in first.items()},
                            {tid: r[0] for tid, r in last.items()})
    return {"times": times, "all_threads_cpu": ranked,
            "presenter_snapshots": [{"qpc": t, "state": batches[t][presenter][1],
                                      "wait_reason_if_waiting": batches[t][presenter][2]
                                      if batches[t][presenter][1] == 5 else None}
                                     for t in times if presenter in batches[t]],
            "hard_faults_between_inner_samples": (faults[round(times[-1], 7)] - faults[round(times[0], 7)])
            if len(times) >= 2 else None}


def audit(room, report):
    perf = room / "performance"
    mapping = load(perf / "seat_processes.json")
    pid = mapping["seats"]["4"]["pid"]
    stack_dir = perf / "choice-level-stacks"
    frames = load(report)
    armed = load(stack_dir / "armed.json")
    assert frames["room"] == mapping["run"] == armed["run"] == room.name and set(mapping["seats"]) == set("1234")
    assert armed["pid"] == pid and armed["process_start_filetime"] == mapping["seats"]["4"]["process_start_filetime"]
    presenter = armed["presenter_tid"]
    records = [json.loads(line) for line in (stack_dir / "captures.jsonl").read_text(encoding="utf-8-sig").splitlines() if line]
    for r in records:
        assert r["run"] == room.name and str(r["seat"]) == "4" and r["sample"]["pid"] == pid
        assert r["presenter_tid"] == presenter and r["presenter_created"] == armed["targets"][str(presenter)][0]
        for t in r["sample"]["threads"]:
            assert [t["thread_created"], t["role"]] == armed["targets"][str(t["tid"])]
    targets = [b for b in frames["batches"] if b["batch"] in {f"r1.level{level}" for level in (9, 16, 17, 18)}]
    spans = [(b["visible_qpc"], b["first_touch_qpc"]) for b in targets]
    spans.extend((f["qpc_start"], f["qpc_end"])
                 for batch in targets for f in batch["per_seat"]["4"]["edge_only_over_50"])
    system = load_cpu(perf / "choice-cpu", pid, spans)
    with (perf / "choice-cpu/cpu.csv").open(encoding="utf-8-sig", newline="") as src:
        faults = {round(float(r["qpc_s"]), 7): int(r["hard_faults_cumulative"])
                  for r in csv.DictReader(src) if int(r["pid"]) == pid}
    with (perf / "choice-cpu/thread-identities.csv").open(encoding="utf-8-sig", newline="") as src:
        identities = {int(r["tid"]): {k: r[k] for k in ("thread_creation_filetime", "description",
                      "win32_start_module", "win32_start_rva")} for r in csv.DictReader(src) if int(r["pid"]) == pid}
    results = []
    for batch in targets:
        matched = [r for r in records if r["tick"] == batch["tick"] and r["batch"] == batch["batch"]]
        seat = batch["per_seat"]["4"]
        start, end = batch["visible_qpc"], batch["first_touch_qpc"]
        windows = [("four_seats_visible_to_first_touch", start, end, None)]
        windows.extend(("full_long_present", f["qpc_start"], f["qpc_end"], f) for f in seat["over_50"])
        windows.extend(("edge_long_present", f["qpc_start"], f["qpc_end"], f) for f in seat["edge_only_over_50"])
        comparisons = []
        for region, a, b, peak in windows:
            evidence = examine_samples(matched, a, b)
            evidence["system_cpu"] = counters(system, faults, presenter, a, b)
            if peak:
                evidence["issuing_thread_matches"] = presenter == peak["previous_thread"] == peak["end_thread"]
                evidence["snapshots_already_underway_at_present_start"] = sum(
                    r["sample"]["before_qpc"] <= a < r["sample"]["after_release_qpc"] for r in matched)
            keep = set(t["tid"] for t in evidence["selected_threads_cpu"][:4])
            keep.update(t["tid"] for t in evidence["system_cpu"]["all_threads_cpu"][:4])
            keep.update(tid for tid, samples in evidence["threads"].items()
                        if samples[0]["role"] in ("initial_thread", "presenter"))
            evidence["threads"] = {tid: samples for tid, samples in evidence["threads"].items() if tid in keep}
            comparisons.append(dict(region=region, start=a, end=b, peak=peak, evidence=evidence))
        results.append({"batch": batch["batch"], "tick": batch["tick"], "max_full_present_ms": seat["max_ms"],
                        "full_interval_count": seat["frames"], "target_samples_total": len(matched),
                        "comparisons": comparisons})
    return {"room": room.name, "pid": pid, "frame_capture_loss": frames["capture_loss"], "batches": results,
            "thread_identity": {tid: identities.get(tid) for b in results for c in b["comparisons"]
                                for tid in c["evidence"]["threads"]}}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("room", type=Path)
    cli.add_argument("frame_report", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    result = audit(args.room, args.frame_report)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for batch in result["batches"]:
        print(batch["batch"], batch["max_full_present_ms"], [(c["region"], len(c["evidence"]["captures"]),
              c["evidence"]["selected_threads_cpu"][:3]) for c in batch["comparisons"]])

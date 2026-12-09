"""Summarize one client's FrameView Present events against engine markers on the host QPC clock."""

import argparse
from collections import Counter, defaultdict
import csv
import json
import math
from pathlib import Path
import re


def extract_native_markers(log_path, destination):
    expected = ["PACE_RUN", "BOSS_SPAWN", "BOSS_DEATH", "ART_TEST_END"]
    markers = []
    with log_path.open(encoding="utf-8", errors="replace") as log:
        for line in log:
            if " event=PERF_MARK " not in line:
                continue
            values = dict(re.findall(r"([\w]+)=([^\s]+)", line))
            if values.get("source") not in expected:
                continue
            ns = int(values["counter_ns"])
            seconds, nano = divmod(ns, 1_000_000_000)
            markers.append({"event": values["source"], "qpc_s": f"{seconds}.{nano:09}",
                            "counter_ns": ns, "unix_s": values["wall_s"], "tick": values["tick"],
                            "log_stamp": line[1:line.index("]")], "run": values["run"]})
    if [m["event"] for m in markers] != expected or len({m["run"] for m in markers}) != 1:
        raise ValueError("Expected one ordered set of four native PERF_MARK events from one run.")
    with destination.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(markers[0]))
        writer.writeheader()
        writer.writerows(markers)


def percentile(values, fraction):
    position = (len(values) - 1) * fraction
    left = math.floor(position)
    right = math.ceil(position)
    return round(values[left] + (values[right] - values[left]) * (position - left), 3)


def summarize(frames, start, end):
    # Each interval belongs to the pair of presents which defines it. Exclude straddling pairs.
    pairs = [(t, ms) for t, ms in frames if t - ms / 1000 >= start and t <= end and ms > 0]
    if not pairs:
        return {"count": 0, "segment_seconds": round(end - start, 3)}
    values = sorted(ms for _, ms in pairs)
    missing = []
    for previous, current in zip(pairs, pairs[1:]):
        discrepancy = (current[0] - previous[0]) * 1000 - current[1]
        if discrepancy > 0.1:
            missing.append(discrepancy)
    elapsed = end - start
    measured = sum(values) / 1000
    return {
        "count": len(values), "segment_seconds": round(elapsed, 4),
        "covered_seconds": round(measured, 4),
        "coverage_pct": round(100 * measured / elapsed, 3) if elapsed else None,
        "first_interval_start_s": round(pairs[0][0] - pairs[0][1] / 1000 - start, 5),
        "last_present_to_segment_end_s": round(end - pairs[-1][0], 5),
        "inferred_capture_gaps": len(missing),
        "largest_missing_gap_ms": round(max(missing, default=0), 3),
        "mean_fps_over_measured_intervals": round(len(values) / measured, 3),
        "p50_ms": percentile(values, .5), "p95_ms": percentile(values, .95),
        "p99_ms": percentile(values, .99), "max_ms": values[-1],
        "over_33_333ms_frames": sum(v > 33.333 for v in values),
        "over_50ms_frames": sum(v > 50 for v in values),
        "over_100ms_frames": sum(v > 100 for v in values),
    }


def analyze(directory, markers_path, pid):
    capture = json.loads((directory / "frame_capture.json").read_text(encoding="utf-8"))
    frequency = capture["clock_start"]["frequency_hz"]
    chains = defaultdict(list)
    with (directory / "present.csv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            if int(row["ProcessId"]) == pid:
                chains[row["SwapChainAddress"]].append((int(row["QpcTime"]) / frequency,
                                                        float(row["MsBetweenPresents"])))
    if not chains:
        raise ValueError(f"No Present events for PID {pid}.")
    with markers_path.open(encoding="utf-8-sig", newline="") as source:
        markers = list(csv.DictReader(source))
    at = {}
    for m in markers:
        at.setdefault(m["event"], float(m["qpc_s"]))
    segments = {"field": ("PACE_RUN", "BOSS_SPAWN"), "boss": ("BOSS_SPAWN", "BOSS_DEATH"),
                "gameplay": ("PACE_RUN", "BOSS_DEATH"), "settlement": ("BOSS_DEATH", "ART_TEST_END")}
    if "PACE_RUN" not in at or "BOSS_DEATH" not in at:
        raise ValueError("Missing start or end gameplay marker.")
    if any(at[a] >= at[b] for a, b in segments.values() if a in at and b in at):
        raise ValueError("Unexpected or non-monotonic marker order.")
    gameplay_counts = Counter({chain: sum(at["PACE_RUN"] <= t <= at["BOSS_DEATH"] for t, _ in events)
                               for chain, events in chains.items()})
    selected = gameplay_counts.most_common(1)[0][0]
    frames = sorted(chains[selected])
    if not gameplay_counts[selected]:
        raise ValueError("No frames overlap the gameplay markers.")
    return {"pid": pid, "frame_source": capture["source"], "qpc_hz": frequency,
            "selected_chain": selected, "gameplay_events_by_chain": dict(gameplay_counts),
            "all_events_by_chain": {k: len(v) for k, v in chains.items()},
            "marker_clock": ("Y3 native PERF_MARK counter_ns / 1e9" if "counter_ns" in markers[0]
                             else "Host QPC seconds at engine log observation"), "markers": markers,
            "segments": {label: summarize(frames, at[a], at[b]) for label, (a, b) in segments.items()
                         if a in at and b in at}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--markers", required=True, type=Path)
    parser.add_argument("--native-log", type=Path,
                        help="Extract native PERF_MARK events from one completed run into --markers.")
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.native_log:
        extract_native_markers(args.native_log, args.markers)
    result = analyze(args.capture, args.markers, args.pid)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result["segments"], indent=2))

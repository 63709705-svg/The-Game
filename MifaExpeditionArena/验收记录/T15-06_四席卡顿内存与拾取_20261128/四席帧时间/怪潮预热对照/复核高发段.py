"""Compare native four-seat hordes after matched first-round empty/live exposure."""
import argparse
from bisect import bisect_left
import csv
import json
from pathlib import Path
import re

BANDS = {"initial_0_2": (7200, 7240), "primary_2_7": (7240, 7340), "late_7_10": (7340, 7400)}

def quantile(sorted_values, fraction):
    position = (len(sorted_values) - 1) * fraction
    left = int(position)
    right = min(left + 1, len(sorted_values) - 1)
    return round(sorted_values[left] + (sorted_values[right] - sorted_values[left]) * (position - left), 3)

def stats(frames, elapsed, callbacks):
    values = sorted(row[2] for row in frames)
    slow = [frame for frame in frames if frame[2] > 50]
    result = dict(frames=len(values), exposure_s=round(elapsed, 4),
                  over50=len(slow), over100=sum(ms > 100 for ms in values),
                  slow_wall_ms=round(sum(frame[2] for frame in slow), 3),
                  p95=quantile(values, .95), p99=quantile(values, .99), maximum=max(values),
                  over50_pct=round(100 * len(slow) / len(values), 3),
                  over50_per_seat_min=round(60 * len(slow) / elapsed, 3))
    for kind, intervals in callbacks.items():
        overlap = sum(max(0, min(b, y) - max(a, x)) for a, b, ms in slow for x, y in intervals)
        result[kind + "_ms_in_slow"] = round(1000 * overlap, 3)
    return result

def parse_log(path):
    events, spawns, ticks = {}, [], {}
    callbacks = {kind: [] for kind in ("driver", "game", "counter")}
    with path.open(encoding="utf-8-sig", errors="replace") as source:
        for line in source:
            if "[MIFA]" not in line:
                continue
            v = dict(re.findall(r"(\w+)=([^\s]*)", line.split("[MIFA]", 1)[1]))
            name = v.get("event")
            if name in ("HORDE_PRIME_BEGIN", "HORDE_PRIME_CLEAN", "HORDE_PRIME_EXPOSURE", "HORDE_PRIME_COMPLETE"):
                events[name] = v
            if name in ("OVERLAP_BEGIN", "OVERLAP_FINISH") and v.get("phase") == "horde":
                events[name] = v
            if name == "EXPEDITION_SPAWN" and v.get("round") == "2" and v.get("result") == "ok" and 7199 <= int(v["tick"]) < 7350:
                spawns.append((int(v["tick"]), v["selected"], int(v["alive_before"])))
            if name == "FRAME_PROFILE" and v.get("phase") == "horde":
                kind = v["callback"]
                begin, end = int(v["start_ns"]) / 1e9, int(v["stop_ns"]) / 1e9
                callbacks[kind].append((begin, end))
                if kind == "game" and ",move," in line and "boss," not in line:
                    ticks[int(v["sample_tick"]) + 1] = begin
    return events, spawns, ticks, callbacks

def summarize_room(folder):
    perf = folder / "performance"
    report = json.loads((perf / "overlap-performance.json").read_text(encoding="utf8"))
    assert report["run"] == folder.name and report["players"] == 4
    chains = {}
    with (perf / "present.csv").open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            end = int(row["QpcTime"]) / report["qpc_frequency_hz"]
            ms = float(row["MsBetweenPresents"])
            if ms > 0:
                key = int(row["ProcessId"]), row["SwapChainAddress"]
                chains.setdefault(key, []).append((end - ms / 1000, end, ms))
    by_seat, modes, patterns, ages, all_frames, all_exposure = {}, set(), [], [], {}, {}
    for seat, client in report["seats"].items():
        events, spawns, ticks, callbacks = parse_log(folder / client["log"])
        modes.add(events["HORDE_PRIME_BEGIN"]["group"])
        assert 440 <= int(events["HORDE_PRIME_CLEAN"]["elapsed"]) <= 441
        assert events["HORDE_PRIME_COMPLETE"]["second_round"] == "2" and spawns
        assert callbacks["driver"], "Missing fixture coroutine timing"
        start = int(events["OVERLAP_BEGIN"]["counter_ns"]) / 1e9
        ages.append(round(start - int(events["HORDE_PRIME_BEGIN"]["counter_ns"]) / 1e9, 4))
        stage = client["stages"]["horde"]
        windows = [(s["from_qpc_s"], s["to_qpc_s"]) for s in stage["active_combat"]["windows"]]
        frames = [row for row in chains[client["pid"], stage["selected_chain"]]
                  if any(lo <= row[0] and row[1] <= hi for lo, hi in windows)]
        assert len(frames) == stage["active_combat"]["count"]
        ordered = sorted((qpc, tick) for tick, qpc in ticks.items())
        moments = [qpc for qpc, tick in ordered]
        def tick_at(qpc):
            i = bisect_left(moments, qpc)
            if i == len(moments) or i and qpc - moments[i - 1] < moments[i] - qpc:
                i -= 1
            return ordered[i][1]
        patterns.append(spawns)
        by_seat[seat] = {}
        for band, (first, last) in BANDS.items():
            assert first in ticks and last in ticks
            left = (ticks[first - 1] + ticks[first]) / 2 if first > 7200 else windows[0][0]
            right = (ticks[last - 1] + ticks[last]) / 2
            exposure = sum(max(0, min(right, b) - max(left, a)) for a, b in windows)
            sample = [row for row in frames if first <= tick_at(row[0]) < last]
            row = stats(sample, exposure, callbacks)
            row["covered_pct"] = round(100 * sum(max(0, min(right, z) - max(left, a)) for a,z,ms in frames) / exposure, 3)
            by_seat[seat][band] = row
            all_frames.setdefault(band, []).extend(sample)
            all_exposure[band] = all_exposure.get(band, 0) + exposure
    assert len(modes) == 1 and all(pattern == patterns[0] for pattern in patterns)
    pooled = {}
    for band, rows in all_frames.items():
        aggregate = stats(rows, all_exposure[band], {})
        for kind in ("driver", "game", "counter"):
            field = kind + "_ms_in_slow"
            aggregate[field] = round(sum(seat[band][field] for seat in by_seat.values()), 3)
        if aggregate["slow_wall_ms"]:
            covered = sum(aggregate[k + "_ms_in_slow"] for k in ("driver", "game", "counter"))
            aggregate["measured_callbacks_pct_of_slow_ms"] = round(100 * covered / aggregate["slow_wall_ms"], 3)
        pooled[band] = aggregate
    return dict(run=folder.name, group=modes.pop(), qpc_elapsed_to_measured_s=ages, seats=by_seat,
                pooled=pooled, native_spawns_before_7350=patterns[0])

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rooms", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    results = [summarize_room(room) for room in args.rooms]
    assert set(room["group"] for room in results) == {"live", "empty"}
    reference = results[0]["native_spawns_before_7350"]
    for room in results:
        room["exact_spawns_match_first_room"] = room["native_spawns_before_7350"] == reference
        print(room["group"], room["run"], room["qpc_elapsed_to_measured_s"],
              room["pooled"]["primary_2_7"], room["exact_spawns_match_first_room"])
    args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf8")

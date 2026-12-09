"""Cross-check native campaign, per-Present, process memory and sampled object evidence."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
import csv
import json
from pathlib import Path

from summarize_present import percentile, summarize


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as data:
        return list(csv.DictReader(data))


def verify(capture, process_path, marker_path, object_dir, pid, run):
    recorded = read_json(capture / "frame_capture.json")
    frequency = recorded["clock_start"]["frequency_hz"]
    objects = read_json(object_dir / "战斗对象峰值复核.json")
    if objects["run"] != run:
        raise ValueError("Object series belongs to a different run")
    windows = read_csv(object_dir / "战斗对象分段峰值.csv")
    markers = {r["event"]:float(r["qpc_s"]) for r in read_csv(marker_path)}
    start, boss, finish = (markers[key] for key in ("PACE_RUN", "BOSS_SPAWN", "BOSS_DEATH"))
    if not start < boss < finish:
        raise ValueError("Invalid gameplay boundaries")
    process = read_csv(process_path)
    if not process or {int(r["pid"]) for r in process} != {pid}:
        raise ValueError("Wrong process samples")
    frames = read_csv(capture / "present.csv")
    target = [r for r in frames if int(r["ProcessId"]) == pid]
    chain_counts = Counter(r["SwapChainAddress"] for r in target if start <= int(r["QpcTime"])/frequency <= finish)
    main_chain = chain_counts.most_common(1)[0][0]
    events = sorted((int(r["QpcTime"])/frequency, float(r["MsBetweenPresents"])) for r in target
                    if r["SwapChainAddress"] == main_chain)
    gameplay = summarize(events, start, finish)
    if gameplay["coverage_pct"] < 99 or gameplay["inferred_capture_gaps"]:
        raise ValueError(f"Incomplete frame capture: {gameplay}")
    memory_times = [float(r["qpc_s"]) for r in process]
    focus_groups = {"foreground":[], "background":[]}
    for stamp, interval in events:
        if stamp-interval/1000 < start or stamp > finish:
            continue
        left = bisect_right(memory_times,stamp-interval/1000)-1
        right = bisect_left(memory_times,stamp)
        if 0 <= left <= right < len(process):
            prior, following = process[left], process[right]
            if prior["foreground"] == following["foreground"] and prior["minimized"] == following["minimized"] == "0":
                group = "foreground" if prior["foreground"] == "1" else "background"
                focus_groups[group].append(interval)
    focus = {}
    for group, values in focus_groups.items():
        if values:
            values.sort()
            focus[group] = {"count":len(values), "p95_ms":percentile(values,.95), "p99_ms":percentile(values,.99)}

    def memory(a, b):
        rows = [r for r in process if a <= float(r["qpc_s"]) <= b]
        if not rows:
            raise ValueError("No memory samples in interval")
        times = [float(r["qpc_s"]) for r in rows]
        return {"samples":len(rows), "max_sample_gap_s":round(max((y-x for x,y in zip(times,times[1:])),default=0),3),
                "sampled_peak_working_set_MiB":round(max(int(r["working_set_B"]) for r in rows)/2**20,2),
                "sampled_peak_private_MiB":round(max(int(r["private_B"]) for r in rows)/2**20,2),
                "window_sizes":dict(Counter(r["client_w"]+"x"+r["client_h"] for r in rows)),
                "foreground_samples":sum(int(r["foreground"]) for r in rows),
                "minimized_samples":sum(int(r["minimized"]) for r in rows)}

    last = int(objects["start"]["counter_ns"])/1e9
    dense = {}
    for row in windows:
        end = int(row["counter_ns"])/1e9
        # Native rows store each phase window's per-control-tick maxima and its QPC flush time.
        for key in ("enemies","projectiles","particles"):
            if key in dense or int(row[key]) != objects["campaign"]["peaks"][key] or end <= start or last >= finish:
                continue
            sample = summarize(events, max(start,last), min(end,finish))
            dense[key] = {"peak":int(row[key]), "phase":row["phase"],
                          "start_since_field_s":round(max(start,last)-start,3), "end_since_field_s":round(end-start,3),
                          "frames":sample}
        last = end
    if set(dense) != {"enemies","projectiles","particles"}:
        raise ValueError("Missing peak-window frame data")
    return {"run":run, "pid":pid, "main_swap_chain":main_chain, "gameplay_chain_counts":dict(chain_counts),
            "gameplay_frames":gameplay, "frame_groups_by_sampled_focus":focus, "field_frames":summarize(events,start,boss),
            "boss_frames":summarize(events,boss,finish), "gameplay_memory":memory(start,finish),
            "field_memory":memory(start,boss), "boss_memory":memory(boss,finish),
            "process_lifetime_peak_working_set_MiB":round(max(int(r["peak_working_set_B"]) for r in process)/2**20,2),
            "first_peak_windows":dense, "native_checks":objects["native_checks"], "object_peaks":objects["campaign"]["peaks"]}


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture",type=Path)
    parser.add_argument("process_csv",type=Path)
    parser.add_argument("markers",type=Path)
    parser.add_argument("object_dir",type=Path)
    parser.add_argument("pid",type=int)
    parser.add_argument("run")
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    result=verify(args.capture,args.process_csv,args.markers,args.object_dir,args.pid,args.run)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")

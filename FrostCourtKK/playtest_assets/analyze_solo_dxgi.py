"""Summarize a real-time solo campaign using raw DXGI entry-to-entry times and native phase markers."""
import argparse
import csv
import json
import re
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from dxgi_events import qpc_events
from summarize_present import summarize
from verify_solo_objects import verify, METRICS


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def clock_seconds(stamp):
    time = datetime.strptime(stamp.split(" ")[1], "%H:%M:%S.%f")
    return time.hour * 3600 + time.minute * 60 + time.second + time.microsecond / 1e6


def report(room, output):
    output.mkdir(parents=True, exist_ok=True)
    perf = room / "performance"
    identity = load_json(perf / "target.json")
    run, pid = identity["run"], identity["pid"]
    trace = load_json(perf / "frames" / "seat-present.json")
    if trace["run"] != run or trace["pids"] != [pid] or trace["events_lost"] or trace["log_buffers_lost"]:
        raise ValueError("DXGI identity or loss check failed")
    records, frequency = qpc_events(perf / "frames" / "seat-present.etl", include_frequency=True)
    if frequency <= 0:
        raise ValueError("The original ETL does not contain a valid QPC frequency")
    native_log, = room.glob("lua_player01_*.log")
    # Performance evidence through the actual result is independent of save success.
    # The normal campaign verifier keeps its strict defaults; preserve the native failure here.
    objects = verify(native_log, output, require_success=False)
    if run != objects["run"]:
        raise ValueError("Different capture and game room")
    marks = objects["native_phase_marks"]
    boss = marks["BOSS_SPAWN"]["counter_ns"] / 1e9
    death = marks["BOSS_DEATH"]["counter_ns"] / 1e9
    end = marks["ART_TEST_END"]["counter_ns"] / 1e9
    if marks["BOSS_SPAWN"]["tick"] != 9600:
        raise ValueError("Unexpected end of the predeclared stage")
    with (output / "战斗对象分段峰值.csv").open(encoding="utf-8-sig", newline="") as data:
        windows = list(csv.DictReader(data))
    late_re = re.compile(r" tick=7200 event=EXPEDITION_STAGE stage=4 name=build from=7200 until_tick=9600 ")
    loadout = Counter()
    with native_log.open(encoding="utf-8", errors="replace") as log:
        phase_stamps = []
        for line in log:
            if late_re.search(line):
                phase_stamps.append(line[1:line.index("]")])
            if "event=CAST_COMMITTED " in line or "event=AREA_CAST " in line:
                spell = re.search(r" spell=(SP_\d+)", line)
                if spell:
                    loadout[spell[1]] += 1
    stage_stamp, = phase_stamps
    # A solo room lasts under an hour, but its local log timestamps can cross midnight.
    origin = clock_seconds(windows[0]["log_time"])
    timepoint = (clock_seconds(stage_stamp) - origin) % 86400
    times = [(clock_seconds(w["log_time"]) - origin) % 86400 for w in windows]
    if any(b < a for a, b in zip(times, times[1:])):
        raise ValueError("Native object window times are out of order")
    index = bisect_left(times, timepoint)
    if not 0 < index < len(times) or times[index] <= times[index-1]:
        raise ValueError("Native late-field boundary is not bracketed by distinct samples")
    left, right = windows[index-1], windows[index]
    left_qpc, right_qpc = int(left["counter_ns"]) / 1e9, int(right["counter_ns"]) / 1e9
    stage_qpc = left_qpc + (timepoint-times[index-1]) / (times[index]-times[index-1]) * (right_qpc-left_qpc)
    entries = defaultdict(list)
    pending = {}
    by_id = Counter()
    incomplete = []
    unsuccessful = Counter()
    for stamp, owner, tid, eid, data in records:
        if owner != pid:
            raise ValueError("Unexpected renderer in the PID-filtered trace")
        by_id[eid] += 1
        if eid in (42, 55):
            key = tid, eid
            if key in pending:
                raise ValueError("Missing interior Present return")
            pending[key] = stamp, data
        else:
            call = pending.pop((tid, eid-1), None)
            if call is None:
                incomplete.append(stamp / frequency)
                continue
            start, info = call
            if int(data["Result"]) or int(info["Flags"]) & 1:
                unsuccessful[(data["Result"],info["Flags"])] += 1
                continue
            entries[info["pIDXGISwapChain"]].append(start)
    incomplete.extend(stamp/frequency for stamp,_ in pending.values())
    counts = {key: sum(stage_qpc <= t/frequency <= end for t in group) for key,group in entries.items()}
    chain = max(counts, key=counts.get)
    stamps = sorted(entries[chain])
    start, last = stamps[0]/frequency, stamps[-1]/frequency
    if not start < left_qpc < right_qpc < boss < death < end < last:
        raise ValueError("The trace does not contain the entire late stage, boss and settlement")
    if any(left_qpc <= point <= end for point in incomplete):
        raise ValueError("Unpaired Present in measured stages")
    intervals = [(n/frequency, (n-p)*1000/frequency) for p,n in zip(stamps, stamps[1:])]
    with (output / "DXGI逐帧.csv").open("w", encoding="utf-8-sig", newline="") as fd:
        writer = csv.writer(fd)
        writer.writerow(["room","pid","swap_chain","previous_present_qpc","present_qpc","interval_ms"])
        writer.writerows((run,pid,chain,p,n,round((n-p)*1000/frequency,5)) for p,n in zip(stamps,stamps[1:]))
    with (perf / "process.csv").open(encoding="utf-8-sig", newline="") as fd:
        procs = list(csv.DictReader(fd))
    if {int(r["pid"]) for r in procs} != {pid}:
        raise ValueError("Unexpected process in memory series")

    def segment(a,b):
        frames = summarize(intervals,a,b)
        if frames["coverage_pct"] < 99 or frames["inferred_capture_gaps"]:
            raise ValueError(f"Incomplete DXGI segment {a}, {b}: {frames}")
        rows = [r for r in procs if a <= float(r["qpc_s"]) <= b]
        # Whole-object windows can straddle the start/end of a phase. Count only windows fully inside.
        wins = [w for i,w in enumerate(windows) if i and a <= int(windows[i-1]["counter_ns"])/1e9 and int(w["counter_ns"])/1e9 <= b]
        return dict(from_qpc_s=a,to_qpc_s=b,frames=frames,
                    memory_samples=len(rows),peak_working_set_MiB=round(max((int(r["working_set_B"]) for r in rows),default=0)/2**20,2),
                    peak_private_MiB=round(max((int(r["private_B"]) for r in rows),default=0)/2**20,2),
                    windows=dict(Counter(r["client_w"]+"x"+r["client_h"] for r in rows)),
                    foreground_samples=sum(int(r["foreground"]) for r in rows),minimized_samples=sum(int(r["minimized"]) for r in rows),
                    object_peaks_over_complete_windows={k:max(int(w[k]) for w in wins) for k in METRICS} if wins else {})
    game_start = marks["PACE_RUN"]["counter_ns"] / 1e9
    gameplay_rows = [r for r in procs if game_start<=float(r["qpc_s"])<=death]
    enclosing = [w for w in windows if int(w["counter_ns"])/1e9 >= start]
    captured_tick_upper = int(enclosing[0]["last_tick"])
    previous = windows.index(enclosing[0])-1
    captured_tick_lower = int(windows[previous]["last_tick"]) if previous >= 0 else 0
    segments = {"late_field":segment(stage_qpc,boss), "boss":segment(boss,death), "settlement":segment(death,end),
                "late_and_boss":segment(stage_qpc,death), "available_combat":segment(max(start,game_start),death)}
    if start < game_start:
        segments["full_combat"] = segment(game_start,death)
    result = dict(run=run,pid=pid,frequency_hz=frequency,chain=chain,stage_chain_counts=counts,dxgi_counts=dict(by_id),
                  unsuccessful_or_test={str(k):v for k,v in unsuccessful.items()},record_boundary_unpaired=incomplete,
                  trace_start_qpc_s=start,first_present_tick_bounds=[captured_tick_lower,captured_tick_upper],
                  trace_end_qpc_s=last,etw_events_lost=trace["events_lost"],etw_buffers_lost=trace["log_buffers_lost"],
                  late_start=dict(native_stamp=stage_stamp,bracketing_object_ticks=[int(left["last_tick"]),int(right["last_tick"])],
                                  lower_qpc_s=left_qpc,interpolated_qpc_s=stage_qpc,upper_qpc_s=right_qpc,
                                  conservative_window=summarize(intervals,left_qpc,boss),interior_window=summarize(intervals,right_qpc,boss)),
                  segments=segments,loadout_cast_commits=dict(loadout),native_checks=objects["native_checks"],
                  object_peaks_whole_campaign=objects["campaign"]["peaks"],
                  process_samples_total=len(procs),gameplay_memory_samples=len(gameplay_rows),
                  gameplay_working_set_peak_MiB=round(max(int(r["working_set_B"]) for r in gameplay_rows)/2**20,2),
                  gameplay_private_peak_MiB=round(max(int(r["private_B"]) for r in gameplay_rows)/2**20,2),
                  lifetime_working_set_high_water_MiB=round(max(int(r["peak_working_set_B"]) for r in procs)/2**20,2))
    (output/"单人DXGI复算.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps({k:r["frames"] for k,r in report(args.room,args.output)["segments"].items()},indent=2))

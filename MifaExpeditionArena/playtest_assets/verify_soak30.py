"""Reconcile one 30-minute real-time expedition with FrameView, OS memory, and the native log."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import sys

from summarize_present import percentile, summarize

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_choices import events, one, read_native, require


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def qpc(row):
    return int(row["counter_ns"]) / 1e9


def timer_ids(row, name, ids):
    values = [] if row[ids] == "-" else [int(v) for v in row[ids].split(",")]
    require(values == sorted(set(values)) and len(values) == int(row[name]), f"Invalid {ids} at tick {row['tick']}")
    return values


COUNTS = ("heroes", "enemies", "hero_shots", "spit_shots", "projectiles", "particles", "tracked_units",
          "old_units", "old_particles", "orbs", "areas", "area_fx", "choice", "warnings", "bursts",
          "timers", "ctimers", "ltimers", "old_timers", "round_timers", "stale_callbacks", "audio", "loops", "demands")
CLEAN = ("enemies", "hero_shots", "spit_shots", "projectiles", "particles", "old_units", "old_particles", "orbs",
         "areas", "area_fx", "choice", "warnings", "bursts", "old_timers", "round_timers", "stale_callbacks", "loops", "demands")
TIMERS = (("timers", "timer_ids"), ("ctimers", "ctimer_ids"), ("ltimers", "ltimer_ids"))
PEAKS = ("peak_enemies", "peak_projectiles", "peak_particles")


def scenario(rows):
    start, finish = one(rows, "SOAK30_BEGIN", speed=1), one(rows, "SOAK30_FINISH")
    end = one(rows, "SOAK30_END", failures=0, owners=1)
    cases = events(rows, "SOAK30_CASE")
    require(len(cases) == int(end["cases"]) > 0 and all(r["pass"] == "1" for r in cases), "Missing native test results")
    require(not events(rows, "SOAK30_ERROR") and not events(rows, "SOAK30_PROBE_ERROR"), "Native scenario failed")
    elapsed = int(finish["counter_ns"]) - int(start["counter_ns"])
    require(elapsed == int(finish["elapsed_ns"]) >= 1800_000_000_000 and
            int(start["target_ns"]) == 1800_000_000_000 and start["_index"] < finish["_index"] < end["_index"],
            "The native QPC interval does not cover 1,800 real seconds")
    samples = events(rows, "SOAK30_SAMPLE")
    require(len(samples) == int(finish["samples"]) and [int(r["ordinal"]) for r in samples] == list(range(1, len(samples)+1)),
            "Missing, repeated or reordered native samples")
    times = [qpc(start), *(qpc(r) for r in samples), qpc(finish)]
    require(all(a <= b for a, b in zip(times, times[1:])), "Out-of-order QPC samples")
    rounds = int(finish["rounds"])
    require(rounds >= 2, "Missing repeated expeditions and camp returns")
    clean = events(rows, "SOAK30_CLEAN")
    expected = [(str(n), stage) for n in range(1, rounds+2)
                for stage in (("prepare", "result") if n <= rounds else ("prepare",))]
    require([(r["round"], r["stage"]) for r in clean] == expected, "Missing or reordered cleanup baselines")
    run = start["run"]
    for r in samples + clean:
        require(all(int(r[k]) >= 0 for k in COUNTS), "Negative object count")
        require(int(r["hero_shots"]) + int(r["spit_shots"]) == int(r["projectiles"]), "Inconsistent projectile count")
        for count, ids in TIMERS:
            timer_ids(r, count, ids)
        require(all(int(r[k]) == 0 for k in ("old_units", "old_particles", "old_timers", "stale_callbacks")),
                f"Previous-round object or callback in round {r['round']}, tick {r['tick']}")
    for r in clean:
        require(r["match"] == f"{run}.r{r['round']}" and r["phase"] == r["stage"], "Wrong camp or result snapshot")
        require(int(r["heroes"]) == int(r["tracked_units"]) == int(r["stage"] == "prepare") and
                all(int(r[k]) == 0 for k in CLEAN), f"Incomplete cleanup in round {r['round']} ({r['stage']})")
    cycles = []
    balance = 0
    for n in range(1, rounds+1):
        match = f"{run}.r{n}"
        depart, settle = one(rows, "SOAK30_CYCLE_BEGIN", match=match), one(rows, "SOAK30_CYCLE_END", match=match)
        speed = one(rows, "PACE_RUN", round=n, speed=1, players=1)
        ack_fields = {"round":n, "source":1, "accepted":1, "origin":"ui", "reason":"ok"}
        go = one(rows,"ROUND_INPUT_SYNC",action="start",**ack_fields)
        back = one(rows,"ROUND_INPUT_SYNC",action="return",**ack_fields)
        checkout = one(rows, "TRAINING_PAYLOAD", match=match, player=1)
        allowed = {("loss","all_down")}
        if start.get("profile") == "full_expeditions":
            allowed.add(("win","boss_defeated"))
        require((checkout["outcome"], checkout["reason"]) in allowed, f"Unexpected terminal outcome in {match}")
        require(one(rows, "TRAINING_SAVE", match=match, status="saved")["code"] == "submitted", "Missing native save")
        before, after, next_camp = clean[2*n-2:2*n+1]
        sequence = [before, go, depart, speed, checkout, after, settle, back, next_camp]
        require(all(a["_index"] < b["_index"] for a, b in zip(sequence, sequence[1:])), "Wrong expedition/result/camp order")
        reward = int(settle["reward"])
        require(int(before["balance"]) == balance and reward == int(checkout["reward"]) and reward >= 0,
                f"Wrong opening balance or settlement in round {n}")
        balance += reward
        require(int(settle["balance"]) == int(next_camp["balance"]) == int(after["balance"]) == balance and
                int(settle["revision"]) == int(next_camp["revision"]) == n, f"Settlement reload mismatch in round {n}")
        cycles.append({"round": n, "match": match, "begin_to_settled_s": round(qpc(settle)-qpc(depart), 3),
                       "speed": int(speed["speed"]), "kills":int(checkout["kills"]), "battle_ticks":int(checkout["ticks"]),
                       "reward": reward, "balance": balance, "revision": n})
    require(balance == int(finish["balance"]), "Wrong final balance")
    native_spells = Counter(r.get("spell") for r in rows if r["event"] in ("CAST_COMMITTED", "AREA_CAST"))
    spells = {k: native_spells[v] for k, v in (("orb", "SP_003"), ("imprint", "SP_007"), ("vortex", "SP_013"))}
    require(all(v == int(finish[k]) for k, v in spells.items()) and sum(spells.values()) > 0, "Inconsistent spell cast totals")
    choices = events(rows, "PACE_CHOICE")
    def decisions(seq):
        return Counter((r["round"],r["batch"],r["reward"],r["option"]) for r in seq)
    require(len(choices) == int(finish["choices"]) > 0 and
            decisions(choices) == decisions(events(rows, "CHOICE_APPLIED", origin="ui", player=1)),
            "Card selections do not match the native applied rewards")
    for k in PEAKS:
        require(all(int(r[k]) >= int(r[k.removeprefix("peak_")]) for r in samples), "Invalid 0.2s excursion peak")
        require(int(finish[k.replace("peak_", "max_")]) >= max(int(r[k]) for r in samples) > 0,
                f"Missing live battle workload: {k}")
    report = {"cases": len(cases), "rounds": rounds, "cycles": cycles, "choices": len(choices), "spells": spells,
              "reported_peaks": {k: int(finish[k]) for k in ("max_enemies", "max_projectiles", "max_particles")},
              "native_samples": len(samples), "largest_native_sample_gap_s": round(max(b-a for a,b in zip(times,times[1:])), 3),
              "sample_count_by_phase": dict(Counter(r["phase"] for r in samples)),
              "native_elapsed_ns": elapsed}
    return start, finish, samples, clean, report


def reordered_intervals(chain, hz, start, end):
    """Recover only an isolated adjacent swap with an independently verified unsigned QPC wrap."""
    emitted = list(chain)
    ordered = sorted(emitted)
    positions = {tick:index for index,tick in enumerate(ordered)}
    recovered = {}
    audit = []
    for i in range(1,len(emitted)):
        high, low = emitted[i-1:i+1]
        if high <= low or high/hz < start or low/hz > end:
            continue
        require(i>=2 and i+2<len(emitted), "Unbracketed QPC inversion in the measured window")
        before,_,_,after,next_tick = emitted[i-2:i+3]
        left = positions[before]
        require(ordered[left:left+5]==[before,low,high,after,next_tick],
                "QPC inversion is not an isolated swap between adjacent events")
        # The SDK serialized these events as high, low, after. All three intervals
        # and the unaffected following interval must reproduce that exact ordering.
        for prev,tick in ((before,high),(high,low),(low,after),(after,next_tick)):
            expected = ((tick-prev) % (1 << 64))*1000/hz
            require(abs(float(chain[tick][0])-expected)<=0.00051,
                    "Raw SDK interval does not confirm the QPC inversion and unsigned wrap")
        for prev,tick in ((before,low),(low,high),(high,after)):
            require(tick not in recovered, "Overlapping QPC inversion groups")
            corrected = (tick-prev)*1000/hz
            recovered[tick] = corrected
            audit.append({"csv_line":chain[tick][1],"previous_qpc_tick":prev,"qpc_tick":tick,
                          "offset_s":(tick/hz-start),"sdk_interval_ms_text":chain[tick][0],
                          "chronological_qpc_interval_ms":corrected})
    return recovered,audit


def read_frames(folder, pid, start, end):
    info = json.loads((folder/"frame_capture.json").read_text(encoding="utf-8"))
    hz = info["clock_start"]["frequency_hz"]
    require(info["pid_filter"] == pid and info["sampled_pids"] == [pid] and hz == info["clock_end"]["frequency_hz"] > 0,
            "Frame capture PID or QPC frequency differs")
    require(info["clock_start"]["qpc"]/hz <= start < end <= info["clock_end"]["qpc"]/hz, "SDK session misses test edges")
    chains = defaultdict(dict)
    display_intervals = defaultdict(list)
    with (folder/"present.csv").open(encoding="utf-8-sig", newline="") as stream:
        for line,r in enumerate(csv.DictReader(stream),2):
            chain, tick, interval = r["SwapChainAddress"], int(r["QpcTime"]), float(r["MsBetweenPresents"])
            require(int(r["ProcessId"]) == pid and tick not in chains[chain] and math.isfinite(interval) and interval >= 0,
                    "Frame CSV contains another PID, a duplicate, or an invalid interval")
            chains[chain][tick] = r["MsBetweenPresents"],line
            if start <= tick/hz <= end:
                value = r["MsBetweenDisplayChange"].strip()
                if value and value.upper() not in ("NA", "N/A"):
                    display_ms = float(value)
                    if math.isfinite(display_ms) and display_ms > 0:
                        display_intervals[chain].append(display_ms)
    unique = sum(len(v) for v in chains.values())
    require(unique == info["unique_events"] == sum(c["unique"] for c in info["chunks"]) and unique > 0,
            "Raw frame count does not match collector receipts")
    require(all(c["rows"] == c["unique"] + c["overlap"] for c in info["chunks"]) and
            info["last_event_qpc"] == max(max(rows) for rows in chains.values()),
            "Chunk overlap or final SDK event does not match the raw capture")
    counts = {k: sum(start <= t/hz <= end for t in v) for k,v in chains.items()}
    dominant = max(counts, key=counts.get)
    selected = chains[dominant]
    recovered,audit = reordered_intervals(selected,hz,start,end)
    frames = [(t/hz, recovered.get(t,float(ms))) for t,(ms,_) in sorted(selected.items())]
    require(frames[0][0] <= start < end <= frames[-1][0], "Raw presents do not bracket the 30-minute window")
    discrepancies = [(t2, (t2-t1)*1000-ms) for (t1,_),(t2,ms) in zip(frames,frames[1:])
                     if t1 <= end and t2 >= start]
    # Raw SDK values have three decimal places; allow 0.1ms for formatted timestamps.
    require(discrepancies and min(d for _,d in discrepancies) >= -.1,
            "A Present interval exceeds the elapsed QPC time between adjoining frames")
    missing = [(t,d) for t,d in discrepancies if d > .1]
    display = sorted(display_intervals[dominant])
    info = {"pid": pid, "source": info["source"], "frequency_hz": hz, "selected_swapchain": dominant,
            "events_by_swapchain_in_window": counts, "raw_unique_events": unique, "chunk_count": len(info["chunks"]),
            "failed_chunks": sum(c["exit_code"] != 0 for c in info["chunks"]),
            "reordered_event_intervals":audit,
            "raw_sdk_intervals_confirmed_for_every_frame":not audit and not missing,
            "sdk_only_without_reordered_intervals":summarize([(t/hz,float(ms)) for t,(ms,_) in sorted(selected.items())
                                                              if t not in recovered],start,end),
            "first_raw_qpc_s": frames[0][0], "last_raw_qpc_s": frames[-1][0],
            "positive_display_intervals": {"count":len(display),"events_without_positive_display_interval":counts[dominant]-len(display),
                "p50_ms":percentile(display,.5) if display else None,"p95_ms":percentile(display,.95) if display else None,
                "p99_ms":percentile(display,.99) if display else None,"max_ms":display[-1] if display else None},
            "continuous_present_intervals": not missing,
            "qpc_sdk_gap_count": len(missing), "qpc_sdk_unobserved_ms": round(sum(d for _,d in missing), 3),
            "largest_qpc_sdk_gaps": [{"offset_s":round(t-start,3),"unobserved_ms":round(d,3)}
                                    for t,d in sorted(missing,key=lambda pair:pair[1],reverse=True)[:10]]}
    return frames, info


def memory_summary(rows):
    result = {"samples": len(rows)}
    for k in ("working_set_B", "private_B"):
        values = [int(r[k]) for r in rows]
        result[k] = {"first": values[0], "last": values[-1], "min": min(values),
                     "median": median(values), "peak": max(values), "delta": values[-1]-values[0]}
    if "peak_working_set_B" in rows[0]:
        result["process_lifetime_peak_working_set_B"] = max(int(r["peak_working_set_B"]) for r in rows)
    return result


def images(rows, folder, run, start, end):
    from PIL import Image
    captures = events(rows, "SOAK30_CAPTURE")
    summary_labels = ["opening","middle","final"]
    summaries = [r for r in captures if r["label"] in summary_labels]
    require([r["label"] for r in summaries] == summary_labels, "Missing native screenshot requests")
    require(start <= qpc(summaries[0]) < qpc(summaries[1]) < end <= qpc(summaries[2]), "Invalid native capture times")
    require(qpc(summaries[1])-start >= 900, "Middle screenshot precedes the fifteen-minute mark")
    expected = set(summary_labels)
    if any(r.get("profile")=="full_expeditions" for r in events(rows,"SOAK30_BEGIN")):
        starts=events(rows,"SOAK30_CYCLE_BEGIN")
        for start_row in starts:
            n=int(start_row["round"])
            payload=one(rows,"TRAINING_PAYLOAD",round=n,player=1)
            field_ticks=min(int(payload["ticks"]),9600)
            for phase, tick in (("early",600),("middle",5400),("late",8400)):
                label=f"r{n}_{phase}"
                if field_ticks<=tick and not events(captures,"SOAK30_CAPTURE",label=label):
                    continue
                picture=one(captures,"SOAK30_CAPTURE",label=label,round=n)
                require(tick <= int(picture["tick"]) < min(tick+20,field_ticks+1) and start<qpc(picture)<end,
                        f"Screenshot outside the scheduled battle second in {label}")
                expected.add(label)
    require({r["label"] for r in captures}==expected and len(captures)==len(expected), "Unexpected screenshot requests")
    result, pixels, sizes = [], set(), set()
    for r in captures:
        name = f"soak30_{run}_{r['label']}.png"
        require(r["file"] == name, "Different screenshot run or stage")
        path = folder/name
        with Image.open(path) as img:
            require(img.format == "PNG", f"Wrong screenshot format: {name}")
            img.verify()
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            require(any(lo < hi for lo,hi in rgb.getextrema()), f"Empty screenshot: {name}")
            if r["label"] in summary_labels:
                pixels.add(hashlib.sha256(rgb.tobytes()).digest())
            sizes.add(rgb.size)
            result.append({"stage": r["label"], "file": name, "offset_s": round(qpc(r)-start,3), "size": rgb.size,
                           "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    require(len(pixels) == len(summary_labels) and len(sizes) == 1, "Native screenshots should show distinct stages in the same viewport")
    return result


def baselines(clean, mem, mem_times, state_at, start):
    points = []
    for r in clean:
        t = qpc(r)
        i = bisect_left(mem_times, t)
        nearest = min(mem[max(0,i-1):i+1], key=lambda m: abs(float(m["qpc_s"])-t))
        local = mem[bisect_left(mem_times,t-2):bisect_right(mem_times,t+2)]
        same = [m for m in local if state_at(float(m["qpc_s"])) == (r["phase"], int(r["round"]))]
        fast = [m for m in same if m.get("sample_stream") == "cleanup_4Hz"]
        if fast:
            same = fast
        measured = {k: int(nearest[k]) for k in ("working_set_B", "private_B")}
        measured["signed_distance_s"] = round(float(nearest["qpc_s"])-t, 3)
        measured["source"] = nearest.get("sample_stream", "supervisor")
        measured["attributed_phase"], measured["attributed_round"] = state_at(float(nearest["qpc_s"]))
        points.append({"stage": r["stage"], "round": int(r["round"]), "offset_s": round(t-start,3),
                       "nearest_memory": measured, "window_memory": memory_summary(same) if same else None,
                       "window_source": ("cleanup_4Hz" if fast else "supervisor") if same else None,
                       "objects": {k: int(r[k]) for k in COUNTS},
                       "timer_ids": {k: timer_ids(r, count, k) for count,k in TIMERS}})
    return points


def trends(points, stage):
    points = [p for p in points if p["stage"] == stage]
    result = {}
    for k in ("working_set_B", "private_B"):
        measurements = [int(p["window_memory"][k]["median"]) if p["window_memory"] else p["nearest_memory"][k] for p in points]
        deltas = [b-a for a,b in zip(measurements,measurements[1:])]
        streak = longest = 0
        for diff in deltas:
            streak = streak+1 if diff > 0 else 0
            longest = max(longest, streak)
        result[k] = {"values_B": measurements, "first_to_last_B": measurements[-1]-measurements[0],
                     "step_deltas_B": deltas, "last_three_deltas_B": deltas[-3:], "rising_tail_steps": streak,
                     "longest_rising_steps": longest, "three_or_more_successively_higher_points": longest >= 2,
                     "interpretation": ("连续上扬，内存趋势待复核" if longest >= 2 else "本阶段未见连续三个采样点上扬")}
    result["rounds_using_nearest_only"] = [p["round"] for p in points if p["window_memory"] is None]
    return result


def cleanup_resources(points, stage):
    selected = [p for p in points if p["stage"] == stage]
    timers = {}
    for count, key in TIMERS:
        ids = [p["timer_ids"][key] for p in selected]
        first, last = set(ids[0]), set(ids[-1])
        timers[count] = {"counts": [len(v) for v in ids], "identical_ids_all_rounds": all(v == ids[0] for v in ids),
                         "first_ids": ids[0], "last_ids": ids[-1], "new_ids_at_final": sorted(last-first),
                         "replaced_initial_ids": sorted(first-last)}
    return {"rounds": [p["round"] for p in selected], "timers": timers,
            "clean_object_maxima": {k:max(p["objects"][k] for p in selected) for k in CLEAN},
            "one_shot_or_other_active_audio_counts": [p["objects"]["audio"] for p in selected]}


def verify(log, perf, captures):
    rows = read_native(log)
    begin, finish, samples, clean, native = scenario(rows)
    start, end = qpc(begin), qpc(finish)
    ident = json.loads((perf/"target.json").read_text(encoding="utf-8-sig"))
    pid = int(ident["pid"])
    require(ident["run"] == begin["run"] and ident["image"].lower() == "game_x64h.exe" and
            int(ident["creation_filetime"]) > 0 and pid > 0, "Different game process or run")
    frames, frame_meta = read_frames(perf/"frames", pid, start, end)
    mem = read_csv(perf/"process.csv")
    require(mem and all(int(m["pid"]) == pid and min(int(m[k]) for k in ("private_B","working_set_B")) > 0
                        for m in mem), "Invalid process memory counters or wrong PID")
    mem_times = [float(m["qpc_s"]) for m in mem]
    gaps = [b-a for a,b in zip(mem_times, mem_times[1:])]
    require(gaps and min(gaps) > 0, "Insufficient or unordered process samples")
    median_gap = median(gaps)
    require(mem_times[0] <= start and mem_times[-1]-mem_times[0] >= 1800 and
            mem_times[-1] >= end - median_gap*2, "Process counters do not span the 30-minute test")
    host = read_csv(perf/"markers.csv")
    native_times = {"SOAK30_BEGIN": start, "SOAK30_FINISH": end}
    markers = [m for m in host if m["event"] in native_times]
    require([m["event"] for m in markers] == list(native_times), "Missing native-to-host QPC marker binding")
    delays = {m["event"]: round(float(m["qpc_s"])-native_times[m["event"]], 5) for m in markers}
    require(min(delays.values()) >= -.001, "Host observed log markers before their native QPC time")
    times = [qpc(r) for r in samples]
    # Native phase-change samples and clean anchors bound the stage of a host observation.
    changes = sorted([(start,"prepare",1)] + [(qpc(r),r["phase"],int(r["round"])) for r in samples+clean]
                     + [(qpc(r),"field",int(r["round"])) for r in events(rows,"SOAK30_CYCLE_BEGIN")])
    change_times = [p[0] for p in changes]
    def state_at(t):
        index = bisect_right(change_times,t)-1
        return changes[index][1:] if index >= 0 else ("startup",0)

    frame_times = [t for t,_ in frames]
    timeline = []
    left = start
    while left < end:
        right = min(left+60, end)
        i, j = bisect_left(times,left), bisect_left(times,right)
        natives = samples[i:j]
        ms = mem[bisect_left(mem_times,left):bisect_left(mem_times,right)]
        fs = frames[bisect_left(frame_times,left):bisect_right(frame_times,right)]
        frame_stats = summarize(fs,left,right)
        frame_stats["intervals_reconstructed_from_event_qpc"] = sum(
            left <= row["previous_qpc_tick"]/frame_meta["frequency_hz"] and row["qpc_tick"]/frame_meta["frequency_hz"] <= right
            for row in frame_meta["reordered_event_intervals"])
        if right-left >= 60:
            require(natives and ms and frame_stats["count"], f"Missing evidence in minute {len(timeline)+1}")
        timeline.append({"from_s": round(left-start,3), "to_s": round(right-start,3), "frames": frame_stats,
                         "memory": memory_summary(ms) if ms else None, "native_samples": len(natives),
                         "object_peaks": {k: max((int(r[k]) for r in natives),default=None) for k in PEAKS}})
        left = right
    bounded = [(t,ms) for t,ms in frames if start <= t-ms/1000 and t <= end and ms > 0]
    by_phase = defaultdict(list)
    for t,ms in bounded:
        by_phase[state_at(t)[0]].append(ms)
    phases = {}
    for phase,values in by_phase.items():
        values.sort()
        phases[phase] = {"frames": len(values), "p50_ms": percentile(values,.5), "p95_ms": percentile(values,.95),
                         "p99_ms": percentile(values,.99), "max_ms": values[-1]}
    largest = []
    for t,ms in sorted(bounded,key=lambda pair:pair[1],reverse=True)[:10]:
        phase, round_no = state_at(t)
        entry = {"offset_s":round(t-start,4),"present_ms":ms,"phase":phase,"round":round_no}
        prev = bisect_right(times,t)-1
        if prev >= 0:
            near = samples[prev]
            entry.update(native_tick=int(near["tick"]), preceding_native_sample_age_s=round(t-qpc(near),4))
            entry.update({k:int(near[k]) for k in ("enemies","projectiles","particles")})
        largest.append(entry)
    scoped = mem[bisect_left(mem_times,start):bisect_right(mem_times,end)]
    sizes = Counter(f"{m['client_w']}x{m['client_h']}" for m in scoped if m["window_observed"] == "1")
    extra, supplementary = [], None
    extra_file, extra_receipt = perf/"cleanup_memory.csv", perf/"cleanup_memory_session.json"
    if extra_file.exists() or extra_receipt.exists():
        extra = read_csv(extra_file)
        supplementary = json.loads(extra_receipt.read_text(encoding="utf-8"))
        require(supplementary["run"] == begin["run"] and supplementary["pid"] == pid and
                supplementary["creation_filetime"] == ident["creation_filetime"] and supplementary.get("stop_reason"),
                "Incomplete supplemental memory session or different process")
        et = [float(m["qpc_s"]) for m in extra]
        require(et and supplementary["start_qpc_s"] <= et[0] <= et[-1] <= supplementary["stop_qpc_s"] and
                all(a < b for a,b in zip(et,et[1:])), "Invalid supplemental memory timestamps")
        for m in extra:
            require(int(m["pid"]) == pid and int(m["creation_filetime"]) == ident["creation_filetime"] and
                    min(int(m[k]) for k in ("working_set_B","private_B")) > 0, "Wrong supplemental memory record")
            m["sample_stream"] = "cleanup_4Hz"
        supplementary.update(samples=len(extra),first_from_begin_s=round(et[0]-start,3),
                             last_from_finish_s=round(et[-1]-end,3))
    all_memory = sorted(mem+extra,key=lambda m:float(m["qpc_s"]))
    points = baselines(clean, all_memory, [float(m["qpc_s"]) for m in all_memory], state_at, start)
    if begin.get("profile")=="full_expeditions":
        from verify_full_expeditions import verify as full_report
        native["完整远征回归"]=full_report(log,rows,frames,samples,perf,ident,state_at)
    return {"run": begin["run"], "process": ident, "start_qpc_s": start, "end_qpc_s": end,
            "native": native, "host_marker_read_delay_s": delays, "frame_source": frame_meta,
            "frames": summarize(frames,start,end), "frames_by_phase": phases, "largest_frames": largest,
            "memory": memory_summary(scoped), "memory_sampling": {"raw_first_qpc_s": mem_times[0],
                "raw_last_qpc_s": mem_times[-1], "max_gap_s":round(max(gaps),3), "median_gap_s":round(median_gap,3),
                "gaps_over_twice_median_count":sum(d > 2*median_gap for d in gaps),
                "last_sample_from_finish_s":round(mem_times[-1]-end,3), "observed_viewport_samples": dict(sizes),
                "window_unobserved_samples":sum(m["window_observed"] != "1" for m in scoped),
                "foreground_samples":sum(m["foreground"] == "1" for m in scoped),
                "minimized_samples":sum(m["minimized"] == "1" for m in scoped)},
            "supplemental_memory": supplementary,
            "baselines": points, "memory_trends": {s:trends(points,s) for s in ("prepare","result")},
            "cleanup_resources": {s:cleanup_resources(points,s) for s in ("prepare","result")},
            "minutes": timeline, "screenshots": images(rows,captures,begin["run"],start,end),
            "scope": "占位资源、原速运行。帧间隔取同一游戏进程主交换链相邻 Present 调用间距 MsBetweenPresents。"
                     "若原始 SDK 行序存在经无符号回绕和前后间隔共同确认的相邻互换，受影响的三项改用原始呈现事件按 QPC 排序的间距。原行号、原值、重算值及排除这三项的统计在 frame_source 中列出。"
                     "阶段按最近一次原生阶段采样或场景标记归属。"
                     "内存在清理标记前后2秒内按当前阶段及局号取中位数，缺少同阶段样本时列出距标记最近的原始读数。"
                     "连续三个同类时点上升标记为趋势待复核。对象回收和内存走势独立评定，帧耗时及内存性能门槛待定。"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log",type=Path)
    parser.add_argument("--performance",required=True,type=Path)
    parser.add_argument("--captures",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.log,args.performance,args.captures)
        args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        print(f"Verified {result['run']}: {result['native']['native_elapsed_ns']/1e9:.3f}s, {result['frames']['count']} Present intervals.")
    except (ValueError,KeyError,IndexError,TypeError,OSError) as exc:
        parser.exit(1,f"FAIL: {exc}\n")

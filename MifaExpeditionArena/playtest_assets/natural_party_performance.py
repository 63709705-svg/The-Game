"""Join a normal four-seat expedition's per-seat game markers to public FrameView events."""
import argparse
from bisect import bisect_left, bisect_right
from collections import defaultdict
import csv
import json
from pathlib import Path
import re

from summarize_present import percentile, summarize


def read_markers(path, run, seat):
    events, population = [], []
    result = None
    account = None
    finished = False
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        for line in stream:
            if "[MIFA] " not in line:
                continue
            if " event=PACE_RUN " in line:
                if not re.search(r"\bspeed=1\b", line):
                    raise ValueError(f"P{seat} field was not run at normal speed")
            if " event=NATURAL_" not in line:
                continue
            fields = dict(re.findall(r"\b(\w+)=([^\s]+)", line))
            if fields["run"] != run or int(fields["client"]) != seat:
                raise ValueError(f"Marker does not belong to {run}/P{seat}")
            event = fields["event"]
            if event == "NATURAL_END":
                finished = fields["failures"] == "0" and fields["owners"] == "4"
            if event == "NATURAL_RESULT":
                result = fields["outcome"], fields["reason"]
                if int(fields["seat"]) != seat or fields["balance"] != fields["reward"]:
                    raise ValueError(f"Unbalanced initial settlement for P{seat}")
            if event == "NATURAL_ACCOUNT":
                if int(fields["seat"]) != seat or fields["balance"] != fields["reward"]:
                    raise ValueError(f"Settlement readback failed for P{seat}")
                account = {k:fields[k] for k in ("seat","match","reward","balance")}
            if event in ("NATURAL_MARK", "NATURAL_POP"):
                fields["time"] = int(fields["counter_ns"]) / 1e9
                fields["tick"] = int(fields["tick"])
                (events if event == "NATURAL_MARK" else population).append(fields)
    if not finished or result is None or account is None or not events or not population:
        raise ValueError(f"Incomplete natural expedition log for P{seat}")
    return events, population, result, account


def by_source(events, kind):
    return [e for e in events if e["source_event"] == kind]


def pause_intervals(events, end):
    pairs = []
    opened = None
    for e in by_source(events, "CHOICE_WORLD"):
        if e["paused"] == "1":
            if opened is not None:
                raise ValueError("Two choice opens without a close")
            opened = e
        elif opened is not None:
            if e["tick"] != opened["tick"]:
                raise ValueError("Battle advanced during choice pause")
            pairs.append((opened["time"], e["time"]))
            opened = None
    if opened is not None:
        pairs.append((opened["time"], end))
    return pairs


def active_windows(start, end, pauses):
    pending = start
    for left, right in pauses:
        if end <= left:
            break
        if pending < left:
            yield pending, min(left, end)
        pending = max(pending, right)
    if pending < end:
        yield pending, end


def segment(label, beginning, ending, pauses, frames, stamps):
    a, b = beginning["time"], ending["time"]
    values, coverage = [], []
    peak = None
    duration = 0
    for left, right in active_windows(a, b, pauses):
        duration += right-left
        rows = frames[bisect_left(stamps, left):bisect_right(stamps, right)]
        coverage.append(summarize(rows, left, right))
        full = [(t,ms) for t,ms in rows if ms > 0 and t-ms/1000 >= left]
        if full:
            local_peak = max(full,key=lambda sample:sample[1])
            if peak is None or local_peak[1] > peak[1]:
                peak = local_peak
        values.extend(ms for _,ms in full)
    values.sort()
    result = {"name": label, "from_tick": beginning["tick"], "to_tick": ending["tick"],
              "from_qpc_s": a, "to_qpc_s": b, "wall_s": round(b-a, 5),
              "active_wall_s": round(duration, 5), "count": len(values)}
    if values and duration > 0:
        result.update(p50_ms=percentile(values, .5), p95_ms=percentile(values, .95),
                      p99_ms=percentile(values, .99), max_ms=values[-1],
                      over_50ms=sum(ms>50 for ms in values), over_100ms=sum(ms>100 for ms in values),
                      max_end_qpc_s=peak[0], coverage_pct=round(sum(values)/(10*duration), 3),
                      inferred_missing_gaps=sum(c.get("inferred_capture_gaps",0) for c in coverage))
    return result


def seat_report(events, population, result, chains):
    stages = by_source(events, "EXPEDITION_STAGE")
    finish, = by_source(events, "TRAINING_LOCK")
    begin, = [e for e in by_source(events, "TRAINING_PHASE") if e["phase"] == "battle"]
    boss = by_source(events, "BOSS_SPAWN")
    field_end = boss[0] if boss else finish
    if not stages or not chains or (stages[0]["stage"], stages[0]["tick"]) != ("1", 0):
        raise ValueError("Missing start of the natural field or renderer Presents")
    for index, stage in enumerate(stages, 1):
        if int(stage["stage"]) != index or stage["tick"] != (index-1)*2400:
            raise ValueError("Skipped a natural wave stage")
    if boss and field_end["tick"] != 9600:
        raise ValueError("Boss appears before or beyond the natural eight-minute handoff")
    start_time, end_time = begin["time"], finish["time"]
    counts = {k: sum(start_time <= t <= end_time for t,_ in frames) for k,frames in chains.items()}
    selected = max(counts,key=counts.get)
    if counts[selected] < 2:
        raise ValueError("No Presents for the recorded match on the main swap chain")
    frames = sorted(chains[selected])
    stamps = [t for t,_ in frames]
    pauses = pause_intervals(events,end_time)
    def measure(name, start, end):
        return segment(name, start, end, pauses, frames, stamps)
    phases = [measure("field_all", begin, field_end)]
    for i, stage in enumerate(stages):
        next_stage = stages[i+1] if i+1 < len(stages) else field_end
        part = measure(stage["name"], stage, next_stage)
        part["including_choices"] = segment(stage["name"],stage,next_stage,[],frames,stamps)
        stage_samples = [p for p in population if stage["tick"] <= p["tick"] < next_stage["tick"]]
        if stage_samples:
            mobs = [int(p["mobs"]) for p in stage_samples]
            part.update(population_samples=len(mobs), peak_monsters=max(mobs),
                        mean_monsters=round(sum(mobs)/len(mobs),2))
            part["minimum_living_sampled"] = min(int(p["living"]) for p in stage_samples)
        if int(stage["stage"]) == 4:
            expected_ticks = range(7200, 9600, 20)
            deaths = [e for e in by_source(events,"GHOST_ENTER") if 7200 <= e["tick"] < 9600]
            part["four_alive_through_late_wave"] = (
                bool(boss) and not deaths and [p["tick"] for p in stage_samples] == list(expected_ticks)
                and all(int(p["living"]) == int(p["online"]) == 4 for p in stage_samples)
            )
            part["late_wave_ghost_entries"] = len(deaths)
        phases.append(part)
    if boss:
        phases.append(measure("boss",boss[0],finish))
    pop_times = [e["time"] for e in population]
    def nearest_pop(part):
        if "max_end_qpc_s" not in part:
            return
        t = part["max_end_qpc_s"]
        i = bisect_right(pop_times,t) - 1
        if i>=0 and t<=field_end["time"]:
            sample = population[i]
            part["preceding_field_population"] = {"tick":sample["tick"], "mobs":int(sample["mobs"]),
                                                 "sample_age_s":round(t-sample["time"],5)}
    for part in phases:
        nearest_pop(part)
    active_rescues, rescues = {}, []
    for e in events:
        kind = e["source_event"]
        if kind == "RESCUE_START":
            active_rescues[e["player"]] = e
        elif kind in ("RESCUE_COMPLETE", "RESCUE_INTERRUPTED"):
            opened = active_rescues.pop(e["player"], None)
            if opened:
                item = measure(kind,opened,e)
                item["player"] = e["player"]
                rescues.append(item)
    for player,opened in active_rescues.items():
        item = measure("ended_with_match",opened,finish)
        item["player"] = player
        rescues.append(item)
    for item in rescues:
        nearest_pop(item)
    # Combining both sides preserves the SDK interval that straddles the actual event. The
    # shorter side statistics are supplementary. Keep raw-wall and no-choice views explicit.
    event_windows = []
    for e in events:
        if e["source_event"] not in ("GHOST_ENTER","RESCUE_START","RESCUE_COMPLETE"):
            continue
        t=e["time"]
        row={"event":e["source_event"],"tick":e["tick"],"player":e["player"],"event_qpc_s":t}
        for span,left,right in (("combined",t-1,t+1),("before",t-1,t),("after",t,t+1)):
            bounds = ({"time":left,"tick":None},{"time":right,"tick":None})
            row[span] = {}
            for mode,holes in (("wall",[]),("excluding_choices",pauses)):
                stats = segment(span,*bounds,holes,frames,stamps)
                nearest_pop(stats)
                if "max_end_qpc_s" in stats:
                    stats["peak_end_relative_to_event_s"] = round(stats["max_end_qpc_s"]-t,6)
                row[span][mode]=stats
        event_windows.append(row)
    # Full intervals that overlap neither a menu nor a segment edge retain their SDK timings.
    # Capture coverage and per-seat raw data remain visible if a collector dropped events.
    all_play = measure("entire_match",begin,finish)
    all_play["including_choices"] = segment("entire_match",begin,finish,[],frames,stamps)
    phase_by_time = sorted(stages + boss, key=lambda e:e["time"])
    phase_times = [e["time"] for e in phase_by_time]
    long_frames = []
    for left,right in active_windows(start_time,end_time,pauses):
        for t,ms in frames[bisect_left(stamps,left):bisect_right(stamps,right)]:
            if ms<=50 or t-ms/1000 < left:
                continue
            i = bisect_right(phase_times,t)-1
            label = phase_by_time[i].get("name","boss") if i>=0 else "opening"
            j = bisect_right(pop_times,t)-1
            snap = population[j] if j>=0 and label!="boss" else None
            long_frames.append([t,ms,label,snap["tick"] if snap else "",
                                snap["mobs"] if snap else "",round(t-snap["time"],4) if snap else ""])
    choice_openings = {e["time"]: e["tick"] for e in by_source(events,"CHOICE_WORLD") if e["paused"]=="1"}
    wall_long_frames = []
    for t,ms in frames[bisect_left(stamps,start_time):bisect_right(stamps,end_time)]:
        left = t-ms/1000
        if ms<=50 or left<start_time:
            continue
        overlap = [(a,b) for a,b in pauses if left<b and a<t]
        relation = "active"
        pause_tick = ""
        if overlap:
            a,b = overlap[0]
            pause_tick = choice_openings[a]
            relation = "inside_choice" if a<=left and t<=b else "crosses_choice_boundary"
        wall_long_frames.append([left,t,ms,relation,pause_tick])
    return {"outcome":result,"selected_chain":selected,"swapchain_counts":counts,"entire_match":all_play,
            "stages":phases,"rescue_attempts":rescues,"rescue_event_windows":event_windows,
            "ghost_entries":len(by_source(events,"GHOST_ENTER")),
            "rescues_completed":len(by_source(events,"RESCUE_COMPLETE")),
            "natural_final_stage_reached":len(stages)==4,"boss_reached":bool(boss)},long_frames,wall_long_frames


def verify_renderer_exits(run, output, mapping):
    receipt = json.loads((output / "seat_exits.json").read_text(encoding="utf-8-sig"))
    seats = {"1", "2", "3", "4"}
    if (mapping["run"] != run.name or receipt["run"] != run.name or mapping["players"] != 4
            or receipt["expected_players"] != 4 or set(mapping["seats"]) != seats or set(receipt["seats"]) != seats):
        raise ValueError("The four renderer exit receipts do not match this natural expedition")
    seen_pids = set()
    for seat in sorted(seats):
        owner, exited = mapping["seats"][seat], receipt["seats"][seat]
        pid, created = owner["pid"], owner["process_start_filetime"]
        if (type(pid) is not int or pid <= 0 or pid in seen_pids or type(created) is not int or created <= 0
                or type(exited.get("pid")) is not int or exited["pid"] != pid
                or type(exited.get("process_start_filetime")) is not int or exited["process_start_filetime"] != created):
            raise ValueError(f"P{seat} exit receipt does not identify its original renderer")
        seen_pids.add(pid)
        before = exited.get("code_before_job_cleanup")
        after = exited.get("code_after_job_cleanup")
        # Windows may report STILL_ACTIVE before shutdown. The original handle must ultimately report zero.
        if type(before) is not int or before not in (0, 259) or type(after) is not int or after != 0:
            raise ValueError(f"P{seat} renderer PID {pid} did not exit cleanly: before={before!r}, after={after!r}")


def analyze(run, output, *, require_clean_exits=False):
    mapped = json.loads((output/"seat_processes.json").read_text(encoding="utf-8"))
    if require_clean_exits:
        verify_renderer_exits(run, output, mapped)
    from party_present_source import inputs
    cap, present_path = inputs(output)
    if mapped["run"] != run.name or set(mapped["seats"]) != {"1","2","3","4"}:
        raise ValueError("Wrong run or missing seat process mapping")
    hz = cap["clock_start"]["frequency_hz"]
    chains = defaultdict(lambda:defaultdict(list))
    with present_path.open(encoding="utf-8",newline="") as stream:
        for f in csv.DictReader(stream):
            chains[int(f["ProcessId"])][f["SwapChainAddress"]].append(
                (int(f["QpcTime"])/hz,float(f["MsBetweenPresents"])))
    reports, canonical = {}, None
    timeline, spikes, samples, rescue_windows, wall_spikes = [], [], [], [], []
    for seat,owner in sorted(mapped["seats"].items()):
        events,population,result,account = read_markers(run/owner["log"],run.name,int(seat))
        # The source events are synchronized. Wall timestamps are intentionally per-renderer.
        keys = ("source_event","tick","phase","stage","name","player","paused","group","kind","outcome","reason")
        sequence = [tuple(e.get(k) for k in keys) for e in events]
        if canonical is not None and sequence != canonical:
            raise ValueError(f"Natural phase/rescue/choice timeline disagrees at P{seat}")
        canonical = sequence
        info,long_frames,wall_long_frames = seat_report(events,population,result,chains[owner["pid"]])
        reports[seat] = {"pid":owner["pid"],"account_readback":account,**info}
        timeline.extend([seat,owner["pid"],e["counter_ns"],e["tick"],e["source_event"],
                         e.get("player",""),e.get("phase",""),e.get("stage",""),e.get("kind",""),
                         e.get("group",""),e.get("paused",""),e.get("reason","")] for e in events)
        samples.extend([seat,p["counter_ns"],p["tick"],p["mobs"],p["online"],p["living"],
                        p["level"],p["xp"]] for p in population)
        spikes.extend([seat,owner["pid"],*row] for row in long_frames)
        wall_spikes.extend([seat,owner["pid"],*row] for row in wall_long_frames)
        for e in info["rescue_event_windows"]:
            for interval in ("combined","before","after"):
                for mode,stats in e[interval].items():
                    rescue_windows.append([seat,owner["pid"],e["event"],e["player"],e["tick"],e["event_qpc_s"],
                                           interval,mode,stats["count"],stats.get("max_ms",""),
                                           stats.get("over_50ms",""),stats.get("coverage_pct",""),
                                           stats.get("peak_end_relative_to_event_s","")])
    for name,header,rows in (
        ("natural_markers.csv",["seat","pid","counter_ns","tick","event","player","phase","stage",
                                "kind","group","paused","reason"],timeline),
        ("natural_population.csv",["seat","counter_ns","tick","mobs","online","living","level","team_total_xp"],samples),
        ("natural_rescue_windows.csv",["seat","pid","event","target_player","tick","event_qpc_s","window",
                                       "selection","frames","max_ms","over_50ms","coverage_pct",
                                       "peak_end_relative_to_event_s"],rescue_windows),
        ("natural_wall_long_frames.csv",["seat","pid","begin_qpc_s","end_qpc_s","ms","choice_relation",
                                         "choice_tick"],wall_spikes),
        ("natural_long_frames.csv",["seat","pid","end_qpc_s","ms","phase","previous_sample_tick",
                                    "previous_sample_mobs","sample_age_s"],spikes)):
        with (output/name).open("w",encoding="utf-8-sig",newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(rows)
    report = {"run":run.name,"source":cap["source"],"qpc_frequency_hz":hz,"players":reports}
    (output/"natural_party.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    args = parser.parse_args()
    analyze(args.run,args.run/"performance")

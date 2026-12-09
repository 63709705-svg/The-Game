"""Align seat-local QPC traces with original Present intervals in active combat."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re

from summarize_present import percentile


def overlap(a, b, c, d):
    return max(0, min(b, d) - max(a, c))


def summarize_ms(numbers):
    if not numbers:
        return {}
    xs = sorted(numbers)
    return dict(n=len(xs), mean=round(sum(xs)/len(xs), 3), p50=percentile(xs, .5),
                p95=percentile(xs, .95), p99=percentile(xs, .99), max=round(xs[-1], 3))


def profile(log):
    callbacks = defaultdict(list)
    spawns, warnings = set(), defaultdict(list)
    with log.open(encoding="utf-8-sig", errors="replace") as source:
        for line in source:
            if " event=HORDE_PRIME_COMPLETE " in line:
                spawns.clear()
                warnings.clear()
            if " event=FRAME_PROFILE " not in line:
                spawn=re.search(r" tick=(\d+) event=ENEMY_SPAWN ",line)
                if spawn:
                    spawns.add(int(spawn[1]))
                warning=re.search(r" tick=(\d+) event=BOSS_WARN .+? group=(\d+) .+? kind=(\w+)",line)
                if warning:
                    warnings[int(warning[1])].append((int(warning[2]),warning[3]))
                continue
            record = dict(re.findall(r"(\w+)=([^\s]*)", line.split("event=FRAME_PROFILE ", 1)[1]))
            start, end = int(record["start_ns"])/1e9, int(record["stop_ns"])/1e9
            values = record["spans"].split(",") if record["spans"] else []
            assert len(values) % 3 == 0 and start <= end
            spans = []
            for name, offset, duration in zip(values[::3], values[1::3], values[2::3]):
                left = start + int(offset)/1e9
                right = left + int(duration)/1e9
                assert left >= start and right <= end+1e-9
                spans.append((name, left, right))
            callbacks[record["phase"]].append((start, end, record["callback"], spans,int(record["sample_tick"])))
    return callbacks,spawns,warnings


def read(run, out):
    perf = run/"performance"
    meta = json.loads((perf/"overlap-performance.json").read_text(encoding="utf-8"))
    hz = meta["qpc_frequency_hz"]
    frames = defaultdict(list)
    with (perf/"present.csv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            end, ms = int(row["QpcTime"])/hz, float(row["MsBetweenPresents"])
            if ms > 0:
                frames[int(row["ProcessId"]), row["SwapChainAddress"]].append((end-ms/1000, end, ms))
    selected = {}
    reports = {}
    slow = []
    stage_costs=defaultdict(list)
    for seat, actor in meta["seats"].items():
        profile_rows,spawns,warnings = profile(run/actor["log"])
        reports[seat] = {}
        for phase, stage in actor["stages"].items():
            ranges = stage.get("active_combat", {}).get("windows")
            if ranges is None:
                raise ValueError(f"Missing active combat ranges for {seat}/{phase}")
            windows = [(r["from_qpc_s"], r["to_qpc_s"]) for r in ranges]
            actual = [(a,b,ms) for a,b,ms in frames[actor["pid"],stage["selected_chain"]]
                      if any(c<=a and b<=d for c,d in windows)]
            selected[seat, phase] = actual
            where = [(a,b,kind,segments,tick) for a,b,kind,segments,tick in profile_rows[phase]
                     if any(c<=a and b<=d for c,d in windows)]
            tasks = defaultdict(list)
            for a,b,kind,segments,prev_tick in where:
                tasks[kind].append(1000*(b-a))
                tick=prev_tick+1
                for name,c,d in segments:
                    tasks[name].append(1000*(d-c))
                    if phase=="horde" and name=="enemies":
                        cohort=("ai" if tick%5==0 else "no_ai")+("_spawn" if tick in spawns else "_no_spawn")
                    elif phase=="boss" and name=="boss":
                        warn=warnings.get(tick,[])
                        cohort=("warning_"+str(len(warn))+"_"+warn[0][1]
                                +("_first" if warn[0][0]==1 else "_repeat")) if warn else "no_warning"
                    else:
                        continue
                    stage_costs[seat,phase,cohort].append(1000*(d-c))
                    stage_costs["pooled",phase,cohort].append(1000*(d-c))
            byseat = {"n_active_frames": len(actual),
                      "present_ms": summarize_ms([ms for a,b,ms in actual]),
                      "active_seconds": round(sum(d-c for c,d in windows), 4),
                      "over_50": sum(ms>50 for a,b,ms in actual),
                      "callbacks_ms": {k:summarize_ms(v) for k,v in tasks.items()}}
            reports[seat][phase] = byseat
            for a,b,ms in actual:
                if ms <= 50:
                    continue
                occupancy = defaultdict(float)
                for c,d,kind,segments,tick in where:
                    if d<=a or c>=b:
                        continue
                    occupancy[kind] += 1000*overlap(a,b,c,d)
                    for name,e,f in segments:
                        occupancy[name] += 1000*overlap(a,b,e,f)
                subs = {k:v for k,v in occupancy.items() if k not in ("game","counter","driver")}
                top = max(subs, key=subs.get) if subs else ""
                slow.append(dict(seat=seat,phase=phase,from_qpc_s=a,to_qpc_s=b,
                                 present_ms=ms,profiled=int(bool(where)),game_ms=round(occupancy["game"],3),
                                 counter_ms=round(occupancy["counter"],3),driver_ms=round(occupancy["driver"],3),longest_stage=top,
                                 longest_stage_ms=round(subs.get(top,0),3)))
    for sample in slow:
        a,b=sample["from_qpc_s"],sample["to_qpc_s"]
        sample["other_seats_with_50ms_overlap"] = sum(
            any(ms>50 and overlap(a,b,c,d)>=.010 for c,d,ms in items)
            for (seat,phase),items in selected.items() if seat!=sample["seat"] and phase==sample["phase"])
    for seat, phases in reports.items():
        for phase, values in phases.items():
            tail=[s for s in slow if s["seat"]==seat and s["phase"]==phase]
            values["with_other_seat_stall"]=sum(s["other_seats_with_50ms_overlap"]>0 for s in tail)
            if values["callbacks_ms"]:
                values["lua_fraction_of_slow_intervals_pct"]=round(100*sum(s["game_ms"]+s["counter_ms"]
                    for s in tail)/sum(s["present_ms"] for s in tail), 2) if tail else None
    out.mkdir(parents=True,exist_ok=True)
    with (out/f"{run.name}-热点.csv").open("w",encoding="utf-8-sig",newline="") as dst:
        writer=csv.DictWriter(dst,fieldnames=["seat","phase","cohort","n","mean","p50","p95","p99","max"])
        writer.writeheader()
        for (seat,phase,cohort),costs in sorted(stage_costs.items()):
            writer.writerow(dict(seat=seat,phase=phase,cohort=cohort,**summarize_ms(costs)))
    with (out/f"{run.name}-慢帧.csv").open("w",encoding="utf-8-sig",newline="") as dst:
        if slow:
            writer=csv.DictWriter(dst,fieldnames=list(slow[0]))
            writer.writeheader()
            writer.writerows(slow)
    (out/f"{run.name}-分段.json").write_text(json.dumps(reports,ensure_ascii=False,indent=2),encoding="utf-8")
    with (out/f"{run.name}-逐席.csv").open("w",encoding="utf-8-sig",newline="") as dst:
        cols=["seat","phase","exposure_s","frames","p95_ms","p99_ms","max_ms","over50","over50_per_seat_min"]
        writer=csv.DictWriter(dst,fieldnames=cols)
        writer.writeheader()
        for phase in next(iter(reports.values())):
            common=[]
            for seat,items in reports.items():
                item=items[phase]
                seconds=item["active_seconds"]
                row=dict(seat=seat,phase=phase,exposure_s=seconds,frames=item["n_active_frames"],
                         p95_ms=item["present_ms"]["p95"],p99_ms=item["present_ms"]["p99"],
                         max_ms=item["present_ms"]["max"],over50=item["over_50"],
                         over50_per_seat_min=round(60*item["over_50"]/seconds,3))
                writer.writerow(row)
                common.append(row)
            seconds=sum(row["exposure_s"] for row in common)
            long=sum(row["over50"] for row in common)
            pooled=summarize_ms([ms for (seat,p),rows in selected.items() if p==phase for a,b,ms in rows])
            writer.writerow(dict(seat="pooled",phase=phase,exposure_s=round(seconds,4),frames=pooled["n"],
                                 p95_ms=pooled["p95"],p99_ms=pooled["p99"],max_ms=pooled["max"],
                                 over50=long,over50_per_seat_min=round(60*long/seconds,3)))
    for phase in next(iter(reports.values())):
        rows=[x[phase] for x in reports.values()]
        print(phase,"P95", [r["present_ms"]["p95"] for r in rows],
              "50ms", [r["over_50"] for r in rows],"Lua%",[r.get("lua_fraction_of_slow_intervals_pct") for r in rows])
        for name in ("game","counter","combat","enemies","boss","sealpre","sealui","growth","growthui","rescueui"):
            stages=[r["callbacks_ms"][name] for r in rows if name in r["callbacks_ms"]]
            if stages:
                print(name, "mean/p95/max", [round(max(s[key] for s in stages),2) for key in ("mean","p95","max")])


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    read(args.run,args.out)

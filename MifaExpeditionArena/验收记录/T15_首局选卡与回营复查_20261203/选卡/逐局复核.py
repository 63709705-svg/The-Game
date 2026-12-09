"""Reconcile successful DXGI calls with battle, visible menu and stable-camp QPCs across rounds."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "playtest_assets"))
from party_soak_performance import FIELD, read, require
from summarize_present import percentile


def seat_markers(path, run_id, seat, last_round=None):
    menus, objects, phases = {}, [], defaultdict(dict)
    open_menus, paused = {}, defaultdict(list)
    active = None
    for raw in path.open("rb"):
        if not any(marker in raw for marker in (b" event=NATURAL_CARD_TRACE ", b" event=PERF_OBJECTS ",
                                              b" event=NATURAL_MARK ")):
            continue
        r = {k.decode(): v.decode("utf-8", "replace") for k, v in FIELD.findall(raw)}
        require(r["run"] == run_id and r["client"] == seat, "Wrong log or seat")
        cycle, t = int(r["round"]), int(r["counter_ns"])/1e9
        if last_round is not None and cycle>last_round:
            continue
        if r["event"] == "PERF_OBJECTS":
            counts = {k: int(r[k]) for k in ("enemies", "projectiles", "particles", "hero_shots",
                                             "spit_shots", "boss_shots", "areas")}
            objects.append((cycle, t, r["phase"], counts))
        elif r["event"] == "NATURAL_MARK":
            if r["source_event"] == "TRAINING_PHASE" and r["phase"] == "battle":
                phases[cycle]["start"] = t
            elif r["source_event"] == "TRAINING_LOCK":
                phases[cycle]["end"] = t
        else:
            action = r.get("action")
            if action == "CHOICE_OPEN":
                require((cycle,r["batch"]) not in open_menus,"Menu opened twice before closure")
                open_menus[(cycle,r["batch"])]=t
            elif action == "CHOICE_CLOSE":
                start = open_menus.pop((cycle,r["batch"]),None)
                require(start is not None and start<=t,"Unmatched menu closure")
                paused[cycle].append((start,t))
            elif action == "rebuild_begin":
                _, batch, reward = r["token"].split("/")
                active = (cycle, int(r["tick"]), batch, reward)
            elif active and action=="mode_begin" and not r["mode"].endswith("/waiting"):
                menus.setdefault(active,{}).setdefault("mode",r["mode"])
            elif active and action in ("cards_visible", "touch_begin", "CHOICE_INPUT_SENT"):
                if (cycle, int(r["tick"])) != active[:2]:
                    active = None
                    continue
                if action == "CHOICE_INPUT_SENT" and (r["reward"] != active[3] or r["source"] != seat):
                    continue
                v = menus.setdefault(active, {})
                v.setdefault(action, t)
                if action == "cards_visible":
                    v.setdefault("cards", r["options"].split(","))
                if action == "CHOICE_INPUT_SENT":
                    v["picked"] = r["option"]
                    require(r["origin"] == "ui", "Automated selection did not use the native menu")
                    active = None
    first, accepted = {}, {}
    for key, m in menus.items():
        if all(x in m for x in ("cards_visible", "touch_begin", "CHOICE_INPUT_SENT")):
            require(m["cards_visible"] <= m["touch_begin"] <= m["CHOICE_INPUT_SENT"] and
                    m["picked"] in [s.split(":")[0] for s in m["cards"]], "Invalid visible/selected card")
            first.setdefault(key[:3], m)
            accepted[key]=m
    require(not open_menus,"A game menu had no matching closure")
    return first, objects, {k:v for k,v in phases.items() if "start" in v and "end" in v}, paused, accepted


def stats(rows):
    vals = sorted(r[2] for r in rows)
    return dict(frames=len(vals), p95_ms=percentile(vals,.95) if vals else None,
                p99_ms=percentile(vals,.99) if vals else None, max_ms=max(vals, default=None),
                over_50=sum(n>50 for n in vals), over_150=sum(n>150 for n in vals))


def frames_between(rows, clocks, a, b):
    first, last = bisect_right(clocks,a), bisect_right(clocks,b)
    full, edge = [], []
    for row in rows[first:last+1]:
        start, end = row[:2]
        if a <= start and end <= b:
            full.append(row)
        elif start < b and end > a:
            edge.append(row)
    return full, edge


def diagnostic_times(perf,room,owner):
    sources=[]
    for path,a,b in [(perf/"party-boss-va-window.json","start_qpc","end_qpc"),
                      (perf/"solo-heap.json","start_qpc_s","stop_qpc_s"),
                      *((p,"scan_start_qpc_s","scan_end_qpc_s") for p in sorted(perf.glob("party-boss-pages-*.json")))]:
        if not path.is_file():continue
        entry=read(path)
        require(entry["run"]==room and entry["pid"]==owner["pid"] and
                entry["creation_filetime"]==owner["process_start_filetime"],"Heap window identity mismatch")
        if a not in entry and b not in entry:continue
        require(a in entry and b in entry and entry[a]<=entry[b],"Incomplete diagnostic interval")
        sources.append(dict(source=path.name,start=entry[a],end=entry[b]))
    return sources


def analyze(room, output, frames_dir=None, last_round=None):
    perf=room/"performance"
    mapped=read(perf/"seat_processes.json")
    owners=mapped["seats"]
    hz=read(perf/"frame_capture.json")["clock_start"]["frequency_hz"]
    pids={o["pid"]:seat for seat,o in owners.items()}
    trace=read(perf/"seat-present.json")
    require(trace["run"]==mapped["run"]==room.name and set(trace["pids"])==set(pids)
            and trace["events_lost"]==trace["log_buffers_lost"]==0,"Invalid or incomplete DXGI capture")
    fallback=frames_dir if frames_dir is not None else perf/"dxgi_fallback"
    path=fallback/"dxgi_frames.csv"
    require(path.is_file() and (fallback/"dxgi_capture_quality.json").is_file(),
            "Wait for the room's shared DXGI decode and capture quality receipt.")
    require(read(fallback/"dxgi_capture_quality.json")["capture"]==trace,"DXGI cache identity mismatch")
    chains=defaultdict(lambda:defaultdict(list))
    with path.open(encoding="utf-8",newline="") as src:
        for row in csv.DictReader(src):
            t=int(row["QpcTime"])/hz
            elapsed=float(row["MsBetweenPresents"])
            chains[pids[int(row["ProcessId"])]][row["SwapChainAddress"]].append((t-elapsed/1000,t,elapsed))
    seats=sorted(owners)
    require(set(seats)=={"1","2","3","4"} and set(chains)==set(seats),"Missing native seat frame stream")
    parsed={s:seat_markers(room/owners[s]["log"],room.name,s,last_round) for s in seats}
    diagnostics=diagnostic_times(perf,room.name,owners["1"])
    def in_probe(a,b):
        return any(a<d["end"] and b>d["start"] for d in diagnostics)
    soak=read(perf/"party_soak.json") if (perf/"party_soak.json").exists() else None
    cycles=sorted(set.intersection(*(set(m[2]) for m in parsed.values())))
    require(cycles and (not soak or cycles==list(range(1,soak["cycles"]+1))),"Missing battle round")
    history=[]
    combat_all=defaultdict(list)
    combat_probe=defaultdict(list)
    menu_frames=defaultdict(lambda:defaultdict(list))
    local_frames=defaultdict(lambda:defaultdict(list))
    for cycle in cycles:
        phase={s:parsed[s][2][cycle] for s in seats}
        begin=min(v["start"] for v in phase.values())
        finish=max(v["end"] for v in phase.values())
        rows, times, sources={}, {}, {}
        for s,groups in chains.items():
            counts={k:sum(begin<x[1]<=finish for x in values) for k,values in groups.items()}
            sources[s]=max(counts,key=counts.get)
            rows[s]=groups[sources[s]]
            times[s]=[r[1] for r in rows[s]]
            require(counts[sources[s]]>0, "Missing seat frames")
        menu_keys=sorted({k for p in parsed.values() for k in p[0] if k[0]==cycle})
        windows=[]
        for k in menu_keys:
            local={s:p[0][k] for s,p in parsed.items() if k in p[0]}
            if len(local)!=4:continue
            a=max(m["cards_visible"] for m in local.values())
            b=min(m["touch_begin"] for m in local.values())
            if b<=a:continue
            summary={}
            for s in seats:
                full,edge=frames_between(rows[s],times[s],a,b)
                mode=local[s].get("mode","unmarked")
                if not in_probe(a,b):
                    for period in ("all","first" if cycle==1 else "later"):
                        menu_frames[period][mode].extend(full)
                summary[s]=dict(**stats(full),mode=local[s].get("mode"),cards=local[s]["cards"],visible_qpc=local[s]["cards_visible"],
                                touch_qpc=local[s]["touch_begin"],edge_max_ms=max((r[2] for r in edge),default=None),
                                inside_over_150=[r for r in full if r[2]>150],edge_over_150=[r for r in edge if r[2]>150])
            windows.append(dict(batch=k[2],tick=k[1],begin=a,end=b,seats=summary,diagnostic_overlap=in_probe(a,b)))
        seat_stats={}
        local_windows=[]
        for s in seats:
            for key,m in sorted(parsed[s][4].items()):
                if key[0]!=cycle:continue
                show,touch=m["cards_visible"],m["touch_begin"]
                inside,crossing=frames_between(rows[s],times[s],show,touch)
                mode=m.get("mode","unmarked")
                if not in_probe(show,touch):
                    for period in ("all","first" if cycle==1 else "later"):
                        local_frames[period][mode].extend(inside)
                local_windows.append(dict(seat=s,batch=key[2],tick=key[1],reward=key[3],mode=mode,
                                          cards=m["cards"],picked=m["picked"],begin=show,end=touch,
                                          diagnostic_overlap=in_probe(show,touch),
                                          **stats(inside),edge_max_ms=max((r[2] for r in crossing),default=None),
                                          inside_over_150=[r for r in inside if r[2]>150],
                                          edge_over_150=[r for r in crossing if r[2]>150]))
            a,b=phase[s]["start"],phase[s]["end"]
            full,_=frames_between(rows[s],times[s],a,b)
            combat=[]
            left=a
            for opening,closing in sorted(parsed[s][3][cycle]):
                if closing<a or opening>b:
                    continue
                if opening>left:
                    gaps,_=frames_between(rows[s],times[s],left,min(opening,b))
                    combat.extend(gaps)
                left=max(left,closing)
            if left<b:
                gaps,_=frames_between(rows[s],times[s],left,b)
                combat.extend(gaps)
            probe_frames=[r for r in combat if in_probe(r[0],r[1])] if diagnostics else []
            if probe_frames:
                combat=[r for r in combat if not in_probe(r[0],r[1])]
            combat_probe[s].extend(probe_frames)
            combat_all[s].extend(combat)
            objects=[r[3] for r in parsed[s][1] if r[0]==cycle and a<=r[1]<=b]
            peaks={k:max(r[k] for r in objects) for k in objects[0]} if objects else {}
            slow=[]
            for start,end,ms in combat:
                if ms<=150:continue
                peers={}
                for other in seats:
                    if other==s:continue
                    steady,edge=frames_between(rows[other],times[other],start,end)
                    peers[other]=dict(complete_frames=len(steady),
                                      overlapping_max_ms=max((v[2] for v in steady+edge),default=None))
                scene=min((r for r in parsed[s][1] if r[0]==cycle),key=lambda r:abs(r[1]-end),default=None)
                slow.append(dict(start_qpc=start,end_qpc=end,ms=ms,peer_frames=peers,
                                 nearest_object_phase=scene[2] if scene else None,
                                 object_clock_offset_s=scene[1]-end if scene else None))
            seat_stats[s]=dict(primary=sources[s],including_menus=stats(full),outside_open_menus=stats(combat),
                               probe_combat=stats(probe_frames),
                               battle_over_150=slow,excluded_menu_intervals=len(parsed[s][3][cycle]),
                               object_peaks=peaks,observed_object_batches=len(objects))
        local_menu_counts={s:sum(k[0]==cycle for k in parsed[s][0]) for s in seats}
        history.append(dict(cycle=cycle,round_seats=seat_stats,verified_local_menus=local_menu_counts,
                            union_menu_count=len(menu_keys),windows=windows,local_windows=local_windows))
    camps={}
    if soak:
        for s in seats:
            camps[s]=[]
            for camp in soak["seats"][s]["camps"]:
                inner=[r for r in parsed[s][1] if r[2]=="prepare" and camp["enter_qpc"]+2<=r[1]<=camp["leave_qpc"]]
                require(inner, f"No stable-camp object samples P{s} / {camp['cycle']}")
                peaks={k:max(e[3][k] for e in inner) for k in inner[0][3]}
                camps[s].append(dict(cycle=camp["cycle"],samples=len(inner),peaks=peaks))
    result=dict(room=room.name,dxgi=trace,cycles=history,camp_object_peaks=camps,
                excluded_probe_intervals=diagnostics,probe_combat={s:stats(combat_probe[s]) for s in seats},
                common_selectable_frame_groups={p:{m:stats(rows) for m,rows in g.items()} for p,g in menu_frames.items()},
                local_selectable_frame_groups={p:{m:stats(rows) for m,rows in g.items()} for p,g in local_frames.items()},
                combat_outside_open_menus={s:stats(combat_all[s]) for s in seats})
    output.mkdir(exist_ok=True, parents=True)
    (output/"逐局逐席原生帧时.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    return result


if __name__=="__main__":
    import argparse
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("room",type=Path);cli.add_argument("output",type=Path)
    args=cli.parse_args()
    info=analyze(args.room,args.output)
    print([(r["cycle"],len(r["windows"])) for r in info["cycles"]])

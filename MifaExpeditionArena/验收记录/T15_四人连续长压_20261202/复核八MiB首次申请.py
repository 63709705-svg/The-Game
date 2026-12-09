"""Locate each seat's first observed exact 8 MiB request and 8–8.125 MiB reserve-and-commit."""
from bisect import bisect_left
from pathlib import Path
import csv
import json
import re
import sys

ASSETS=Path(__file__).resolve().parents[2]/"playtest_assets"
sys.path.insert(0,str(ASSETS))
from analyze_party_soak_stalls import present_streams,frame_rows


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def phases(log,room,seat):
    stages,team={},[]
    active={}
    for line in log.open("rb"):
        if not any(x in line for x in (b"event=NATURAL_MARK ",b"action=CHOICE_OPEN ",b"action=CHOICE_CLOSE ")):continue
        d={k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",line)}
        if d.get("event") not in ("NATURAL_MARK","NATURAL_CARD_TRACE"):continue
        if d["client"]!=seat or d["run"]!=room.name:raise ValueError("Mixed game logs")
        t=int(d["counter_ns"])/1e9
        n=int(d["round"])
        if d["event"]=="NATURAL_MARK" and d["source_event"]=="BOSS_SPAWN":
            stages[n]=t
        elif d.get("action")=="CHOICE_OPEN":active[d["batch"]]=t
        elif d.get("action")=="CHOICE_CLOSE":team.append((active.pop(d["batch"]),t,n,d["batch"]))
    return stages,team


def analyze(room):
    perf=room/"performance"
    ids=read(perf/"seat_processes.json")["seats"]
    pids={v["pid"]:s for s,v in ids.items()}
    vm=read(perf/"party-soak-vm/receipt.json")
    dxgi=read(perf/"seat-present.json")
    hz=vm["frequency_hz"]
    if (vm["run"]!=room.name or dxgi["run"]!=room.name or any(vm[k] for k in
            ("events_lost","realtime_buffers_lost","consumer_events_lost","errors")) or dxgi["events_lost"]
            or dxgi["log_buffers_lost"] or read(perf/"dxgi_fallback/dxgi_capture_quality.json")["capture"]!=dxgi):
        raise ValueError("Incomplete collection")
    streams,clocks,chains=present_streams(perf/"dxgi_fallback/dxgi_frames.csv",pids,hz)
    frames=read(room/"逐局逐席原生帧时.json")
    if (perf/"party_soak.json").is_file():
        schedule=read(perf/"party_soak.json")["seats"]
    else:
        natural=read(perf/"natural_party.json")
        if natural["run"]!=room.name or set(natural["players"])!=set(ids) or len(frames["cycles"])!=1:
            raise ValueError("Expected one complete, seat-bound diagnostic expedition")
        schedule={}
        for seat,player in natural["players"].items():
            if player["pid"]!=ids[seat]["pid"]:
                raise ValueError("Diagnostic seat PID mismatch")
            match=player["entire_match"]
            schedule[seat]=dict(camps=[],rounds=[dict(cycle=frames["cycles"][0]["cycle"],
                battle_qpc=match["from_qpc_s"],settle_qpc=match["to_qpc_s"])])
    first={s:{} for s in ids}
    with (perf/"party-soak-vm/vm.csv").open(encoding="utf-8",newline="") as f:
        for row in csv.DictReader(f):
            size,op,flags=(int(row[k]) for k in ("size_B","op","flags"))
            if op!=98 or size<8388608 or size>8519680:continue
            s=row["seat"]
            if pids[int(row["pid"])]!=s:raise ValueError("VM identity mismatch")
            kinds=[]
            if size==8388608:kinds.extend(("exact_8_any_flags","exact_8_flags_"+hex(flags)))
            if flags==0x3000:kinds.append("8_to_8_125_reserve_and_commit")
            stamp=int(row["qpc_ticks"])/hz
            for k in kinds:
                if k not in first[s] or stamp<first[s][k]["qpc"]:
                    first[s][k]=dict(qpc=stamp,pid=int(row["pid"]),tid=int(row["tid"]),op=op,flags=hex(flags),size_B=size)
    for s,owner in ids.items():
        boss,team=phases(room/owner["log"],room,s)
        rounds=schedule[s]["rounds"]
        camps=schedule[s]["camps"]
        for info in first[s].values():
            t=info["qpc"]
            stage="startup_or_between_marks"
            cycle=None
            stage_range=None
            for j,camp in enumerate(camps):
                end=rounds[j]["battle_qpc"] if j<len(rounds) else camp["leave_qpc"]
                if camp["enter_qpc"]<=t<end:
                    stage="camp"
                    cycle=j
                    stage_range=(camp["enter_qpc"],end)
            for r in rounds:
                n=r["cycle"]
                if r["battle_qpc"]<=t<r["settle_qpc"]:
                    cycle=n
                    stage="boss" if n in boss and t>=boss[n] else "field"
                if n<len(camps) and r["settle_qpc"]<=t<camps[n]["enter_qpc"]:
                    stage="result"
                    cycle=n
            for a,b,n,batch in team:
                if a<=t<b:
                    stage="team_menu"
                    stage_range=(a,b)
                    cycle=n
                    info["menu_batch"]=batch
            for game in frames["cycles"]:
                for local in game["local_windows"]:
                    if local["seat"]==s and local["begin"]<=t<local["end"]:
                        stage="local_selectable"
                        stage_range=local["begin"],local["end"]
                        cycle=game["cycle"]
                        info["menu_batch"]=local["batch"]
                        info["mode"]=local["mode"]
            i=bisect_left(clocks[s],t)
            actual=streams[s][i] if i<len(streams[s]) and streams[s][i][0]<=t else None
            nearby=frame_rows(streams,clocks,s,t-.5,t+.5)
            info.update(stage=stage,cycle=cycle,swap_chain=chains[s],event_frame=actual,
                        qpc_window=[t-.5,t+.5],window_peak=max(nearby,key=lambda f:f[2],default=None),
                        frames_fully_inside=sum(f[0]>=t-.5 and f[1]<=t+.5 for f in nearby))
            info["probe_sources_touching_window"]=[d["source"] for d in frames.get("excluded_probe_intervals",[])
                                                  if t-.5<d["end"] and t+.5>d["start"]]
            if stage_range:
                localized=frame_rows(streams,clocks,s,*stage_range)
                info["stage_bounds"]=stage_range
                info["stage_peak"]=max((f for f in localized if f[0]>=stage_range[0] and f[1]<=stage_range[1]),
                                       key=lambda f:f[2],default=None)
    report=dict(room=room.name,vm_range_qpc=[vm["start_qpc"],vm["stop_qpc"]],seats=first,
                missing_means="No matching tracked VM event before this capture stopped.",
                frame_fields=["start_qpc","end_qpc","ms","previous_tid","tid","previous_present_call_ms"])
    (room/"各席八MiB首现与帧时.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")


if __name__=="__main__":
    analyze(Path(sys.argv[1]))

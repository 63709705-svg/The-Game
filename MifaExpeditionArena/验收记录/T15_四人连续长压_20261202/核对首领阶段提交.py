"""Compare native boss, ghost and rescue events with same-PID virtual commit on the presenter thread."""
from collections import Counter, defaultdict
from pathlib import Path
from bisect import bisect_left
import csv
import json
import re
import sys

FIELD=re.compile(rb"\b(\w+)=([^\s]+)")


def load(file):
    return json.loads(file.read_text(encoding="utf-8-sig"))


def analyze(room,output):
    perf=room/"performance"
    vm=load(perf/"party-soak-vm/receipt.json")
    armed=load(perf/"party-soak-stacks/armed.json")
    bound=load(perf/"seat_processes.json")
    intervals=load(room/"逐局逐席原生帧时.json").get("excluded_probe_intervals",[])
    hz=load(perf/"party-soak-vm/armed.json")["frequency_hz"]
    if any(x["run"]!=room.name for x in (vm,armed,bound)):
        raise ValueError("Different run")
    if (any(vm[k] for k in ("events_lost","realtime_buffers_lost","consumer_events_lost","errors"))
            or vm["guard_exit"]):
        raise ValueError("VM capture incomplete")
    fields={}
    for s,o in bound["seats"].items():
        rounds=defaultdict(lambda:dict(marks=[],audio=[]))
        active=set()
        prior_ghosts={}
        with (room/o["log"]).open("rb") as f:
            for line in f:
                if not any(marker in line for marker in (b"event=NATURAL_MARK ",b"event=FEEDBACK_AUDIO ",
                                                         b"event=GHOST_ENTER ",b"event=GHOST_EXIT ")):
                    continue
                d={k.decode():v.decode("utf-8","replace") for k,v in FIELD.findall(line)}
                if d["run"]!=room.name or d["client"]!=s:raise ValueError("Wrong producer")
                game=rounds[int(d["round"])]
                if d["event"]=="GHOST_ENTER":
                    player=d["player"]
                    if player in active:raise ValueError("Ghost entered twice")
                    prior_ghosts[(int(d["round"]),int(d["tick"]),player)]=sorted(active)
                    active.add(player)
                    continue
                if d["event"]=="GHOST_EXIT":
                    active.remove(d["player"])
                    continue
                if d["event"]=="FEEDBACK_AUDIO":
                    game["audio"].append((int(d["tick"]),d["kind"],d["bus"]))
                    continue
                event=d["source_event"]
                t=int(d["counter_ns"])/1e9
                if event=="BOSS_SPAWN":
                    game.update(start=t,start_tick=int(d["tick"]))
                elif event=="TRAINING_LOCK":
                    game.update(stop=t,stop_tick=int(d["tick"]))
                elif event in ("GHOST_ENTER","RESCUE_START","RESCUE_COMPLETE","BOSS_WARN","BOSS_PHASE"):
                    game["marks"].append(dict(event=event,qpc=t,tick=int(d["tick"]),player=d.get("player"),
                                              hud_created=int(d.get("hud_created",0)),
                                              hud_edges=int(d.get("hud_edges",0))))
        for n,game in rounds.items():
            if "start" not in game or "stop" not in game:continue
            for m in game["marks"]:
                if m["event"]=="GHOST_ENTER":
                    m["active_before"]=prior_ghosts[(n,m["tick"],m["player"])]
            game["all_ghost_and_rescue"]=[v for v in game["marks"] if v["event"] in
                                          ("GHOST_ENTER","RESCUE_START","RESCUE_COMPLETE")]
            game["marks"]=[v for v in game["marks"] if game["start"]<=v["qpc"]<=game["stop"]]
            game["audio_counts"]=dict(Counter(kind for tick,kind,bus in game.pop("audio")
                                         if game["start_tick"]<=tick<=game["stop_tick"]))
            game["presenter_commits"]=[]
        fields[s]={n:v for n,v in rounds.items() if "presenter_commits" in v}
    all_presenter=defaultdict(list)
    with (perf/"party-soak-vm/vm.csv").open(encoding="utf-8",newline="") as f:
        for row in csv.DictReader(f):
            if int(row["op"])!=98 or int(row["flags"])!=0x1000:continue
            s=row["seat"]
            if int(row["pid"])!=bound["seats"][s]["pid"]:raise ValueError("Mismatched PID")
            tid=int(row["tid"])
            if tid!=armed["presenters"][s][0]:continue
            t=int(row["qpc_ticks"])/hz
            record=dict(tid=tid,qpc=t,size_B=int(row["size_B"]))
            all_presenter[s].append(record)
            for game in fields[s].values():
                if game["start"]<=t<=game["stop"]:
                    game["presenter_commits"].append(record)
                    break
    for s,rounds in fields.items():
        stream=sorted(all_presenter[s],key=lambda x:x["qpc"])
        times=[r["qpc"] for r in stream]
        for n,v in rounds.items():
            all_marks=v["all_ghost_and_rescue"]
            all_ghosts=[m for m in all_marks if m["event"]=="GHOST_ENTER"]
            player_order=Counter()
            v["round_ghost_windows"]=[]
            for i,m in enumerate(all_ghosts):
                t=m["qpc"]
                before=stream[bisect_left(times,t-.5):bisect_left(times,t)]
                after=stream[bisect_left(times,t):bisect_left(times,t+.5)]
                player_order[m["player"]]+=1
                adjacent=[(other["tick"],other["player"]) for other in all_ghosts if other is not m and abs(other["qpc"]-t)<.5]
                rescues=[(k["tick"],k["player"]) for k in all_marks if k["event"]=="RESCUE_START" and abs(k["qpc"]-t)<.5]
                v["round_ghost_windows"].append(dict(round_ordinal=i+1,player_ordinal=player_order[m["player"]],
                        tick=m["tick"],player=m["player"],qpc=t,boss_phase=t>=v["start"],
                        crosses_settlement=t+.5>v["stop"],other_ghosts=adjacent,rescue_starts=rescues,
                        active_ghost_seats_before=m["active_before"],
                        overlapping_probe_sources=[d["source"] for d in intervals if t-.5<d["end"] and t+.5>d["start"]],
                        before_half_second_B=sum(r["size_B"] for r in before),
                        after_half_second_B=sum(r["size_B"] for r in after),
                        large_after=[k for k in after if k["size_B"]>=2**20]))
            ghosts=[m for m in v["marks"] if m["event"]=="GHOST_ENTER"]
            v["ghost_commit_windows"]=[]
            for m in ghosts:
                start=m["qpc"]
                end=min(start+.5,v["stop"])
                during=[r for r in v["presenter_commits"] if start<=r["qpc"]<end]
                before=[r for r in v["presenter_commits"] if start-.5<=r["qpc"]<start and r["qpc"]>=v["start"]]
                v["ghost_commit_windows"].append(dict(tick=m["tick"],player=m["player"],ghost_qpc=start,
                    before_half_second_B=sum(r["size_B"] for r in before),after_half_second_B=sum(r["size_B"] for r in during),
                    right_bound_qpc=end,individual_after_MiB_or_larger=[r for r in during if r["size_B"]>=2**20]))
    output.write_text(json.dumps(dict(room=room.name,seats=fields,vm_receipt=vm,
                         selection="PAGE virtual allocation opcode 98, flags exactly MEM_COMMIT, four known presenter TIDs. Event sizes are requested bytes, not retained bytes."),
                         ensure_ascii=False,indent=2),encoding="utf-8")


if __name__=="__main__":
    analyze(*(Path(a) for a in sys.argv[1:]))

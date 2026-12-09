"""Map gameplay events and presenter-thread VM commits to the physical frames in each seat's primary stream."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys


def source(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def analyze(room):
    perf=room/"performance"
    owners=source(perf/"seat_processes.json")["seats"]
    native=source(room/"逐局逐席原生帧时.json")
    events=source(room/"首领与救援窗口提交.json")
    clocks=source(perf/"frame_capture.json")["clock_start"]
    if native["room"]!=events["room"] or events["room"]!=room.name:raise ValueError("Room mismatch")
    hz=clocks["frequency_hz"]
    jobs=defaultdict(list)
    for game in native["cycles"]:
        cycle=game["cycle"]
        for s,info in game["round_seats"].items():
            for g in events["seats"][s][str(cycle)]["round_ghost_windows"]:
                jobs[owners[s]["pid"],info["primary"]].append(dict(seat=s,cycle=cycle,ghost=g,frames=[]))
    times={}
    for key,group in jobs.items():
        group.sort(key=lambda x:x["ghost"]["qpc"])
        times[key]=[v["ghost"]["qpc"] for v in group]
    indexes=Counter()
    with (perf/"dxgi_fallback/dxgi_frames.csv").open(encoding="utf-8-sig",newline="") as src:
        for row in csv.DictReader(src):
            key=int(row["ProcessId"]),row["SwapChainAddress"]
            if key not in jobs:continue
            indexes[key]+=1
            end=int(row["QpcTime"])/hz
            duration=float(row["MsBetweenPresents"])
            start=end-duration/1000
            group=jobs[key]
            ids=times[key]
            for v in group[bisect_left(ids,start-.5):bisect_right(ids,end+.5)]:
                v["frames"].append(dict(sequence=indexes[key],start=start,end=end,ms=duration,
                                        tid=int(row["ThreadId"]),previous_tid=int(row["PreviousThreadId"])))
    result=[]
    for group in jobs.values():
        for v in group:
            g=v["ghost"]
            frames=v["frames"]
            def frame(t):
                matches=[r for r in frames if r["start"]<t<=r["end"]]
                if len(matches)!=1:raise ValueError("Missing or ambiguous original DXGI frame")
                return matches[0]
            base=frame(g["qpc"])
            after=[]
            for k in g["large_after"]:
                matched=frame(k["qpc"])
                after.append(dict(**k,delay_ms=(k["qpc"]-g["qpc"])*1000,frame=matched,
                                  frame_offset=matched["sequence"]-base["sequence"]))
            slow=[r for r in frames if r["ms"]>150 and r["start"]<g["qpc"]+.5 and r["end"]>g["qpc"]]
            result.append(dict(seat=v["seat"],cycle=v["cycle"],tick=g["tick"],player=g["player"],
                               active_ghost_seats_before=g["active_ghost_seats_before"],ghost_qpc=g["qpc"],
                               ghost_frame=base,large_after=after,touching_after_over_150=slow))
    (room/"幽灵出现与原生帧对应.json").write_text(json.dumps(dict(room=room.name,rows=result),
                                                 ensure_ascii=False,indent=2),encoding="utf-8")


if __name__=="__main__":
    analyze(Path(sys.argv[1]))

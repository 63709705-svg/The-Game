"""For each >50-ms seat interval, align peer progress, Lua, thread state and collector activity."""
import argparse
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
import csv
from datetime import datetime
import json
from pathlib import Path
import re
import struct


def read_csv(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def analyze(run,out):
    perf=run/"performance"
    cap=json.loads((perf/"frame_capture.json").read_text(encoding="utf-8"))
    meta=json.loads((perf/"overlap-performance.json").read_text(encoding="utf-8"))
    hz=meta["qpc_frequency_hz"]
    wall_offset=cap["clock_start"]["unix_ns"]/1e9-cap["clock_start"]["qpc"]/hz
    pids={str(s["pid"]):seat for seat,s in meta["seats"].items()}
    streams=defaultdict(list)
    for r in read_csv(perf/"present.csv"):
        streams[pids[r["ProcessId"]],r["SwapChainAddress"]].append(int(r["QpcTime"])/hz)
    for v in streams.values():
        v.sort()
    game=defaultdict(list)
    warnings=defaultdict(list)
    for seat,owner in meta["seats"].items():
        with (run/owner["log"]).open(encoding="utf-8",errors="replace") as f:
            for line in f:
                if "event=FRAME_PROFILE " in line and "callback=game " in line:
                    v=dict(re.findall(r"(\w+)=([^\s]+)",line))
                    game[seat,v["phase"]].append((int(v["start_ns"])/1e9,int(v["stop_ns"])/1e9,int(v["sample_tick"])+1))
                elif "event=BOSS_WARN " in line:
                    v=dict(re.findall(r"(\w+)=([^\s]+)",line))
                    warnings[seat,int(v["tick"])].append((v["kind"],v.get("hud_created"),v.get("hud_edges")))
    raw=out/f"{run.name}-慢帧.csv"
    traces=out/f"{run.name}-DXGI慢帧.csv"
    dxgi={}
    if traces.exists():
        for r in read_csv(traces):
            dxgi[r["seat"],round(float(r["to_qpc_s"]),6)]=r
    threads=defaultdict(list)
    binary=perf/"seat-threads.bin"
    if binary.exists():
        tids={int(r["tid"]) for r in dxgi.values()}
        for t,pid,tid,k,u,sw,state,reason in struct.iter_unpack("<dIIQQIHH",binary.read_bytes()):
            if tid in tids:
                threads[tid].append((t,(k+u)/1e4,sw,state,reason))
    clocks=[(c["reader_start_qpc_s"],"start") for c in cap["chunks"] if "reader_start_qpc_s" in c]
    clocks += [(c["reader_finished_observed_qpc_s"],"end") for c in cap["chunks"] if "reader_finished_observed_qpc_s" in c]
    result=[]
    for sample in read_csv(raw):
        seat,phase=sample["seat"],sample["phase"]
        a,b=float(sample["from_qpc_s"]),float(sample["to_qpc_s"])
        callbacks=game[seat,phase]
        previous=next((f for f in reversed(callbacks) if f[0]<=a),None)
        following=next((f for f in callbacks if f[0]>=b),None)
        peers={}
        for other,s in meta["seats"].items():
            points=streams[other,s["stages"][phase]["selected_chain"]]
            peers[other]=bisect_left(points,b-1e-7)-bisect_right(points,a+1e-7)
        near_warnings=[]
        if previous and following:
            for tick in range(previous[2]-2,following[2]+2):
                found=warnings.get((seat,tick))
                if found:
                    near_warnings.append(f"{tick}:{len(found)}x{found[0][0]}")
        row={"seat":seat,"phase":phase,"from_qpc_s":a,"to_qpc_s":b,
             "from_wall":datetime.fromtimestamp(wall_offset+a).isoformat(timespec="milliseconds"),
             "present_ms":sample["present_ms"],"game_ms":sample["game_ms"],"counter_ms":sample["counter_ms"],
             "prev_sim_tick":previous[2] if previous else "","next_sim_tick":following[2] if following else "",
             "near_warnings":" ".join(near_warnings),"peer_submissions_strictly_inside":str(peers),
             "nearest_reader_edge_to_start_ms":"","reader_edges_inside":"",
             "thread_samples_inside":"","thread_states_wait_reasons":"","thread_cpu_between_inner_samples_ms":"",
             "thread_context_switches_between_inner_samples":""}
        if clocks:
            row["nearest_reader_edge_to_start_ms"]=round(1000*min(abs(t-a) for t,_ in clocks),3)
            row["reader_edges_inside"]=" ".join(kind for t,kind in clocks if a<=t<=b)
        traced=dxgi.get((seat,round(b,6)))
        if traced and binary.exists():
            subset=[r for r in threads[int(traced["tid"])] if a<=r[0]<=b]
            row["thread_samples_inside"]=len(subset)
            row["thread_states_wait_reasons"]=str(dict(Counter((r[3],r[4] if r[3]==5 else None) for r in subset)))
            if len(subset)>1:
                row["thread_cpu_between_inner_samples_ms"]=round(subset[-1][1]-subset[0][1],3)
                row["thread_context_switches_between_inner_samples"]=subset[-1][2]-subset[0][2]
        result.append(row)
    if result:
        with (out/f"{run.name}-慢帧上下文.csv").open("w",encoding="utf-8-sig",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=list(result[0]))
            writer.writeheader()
            writer.writerows(result)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    analyze(args.run,args.out)

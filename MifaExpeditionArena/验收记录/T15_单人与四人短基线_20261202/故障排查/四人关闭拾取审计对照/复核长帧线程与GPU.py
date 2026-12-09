"""Join native Present intervals to the same room's sampled process, thread and GPU counters."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import struct

def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)

def diff_units(new, old):
    return round((new-old)/10000, 4)

def audit(frames_path, room, target):
    frames = load(frames_path)
    cpu = room / "choice-cpu"
    mapping = load(room / "seat_processes.json")
    receipt = load(target / "gpu_receipt.json")
    assert frames["room"] == mapping["run"] == receipt["run"]
    pids = {seat: owner["pid"] for seat,owner in mapping["seats"].items()}
    assert pids == receipt["pids"] and sorted(pids.values()) == sorted(load(cpu/"receipt.json")["pids"])
    spikes = []
    for batch in frames["batches"]:
        for seat, data in batch["per_seat"].items():
            for label in ("over_50", "edge_only_over_50"):
                for peak in data.get(label, []):
                    key = (seat, peak["qpc_start"], peak["qpc_end"])
                    if any((s["seat"],s["qpc_start"],s["qpc_end"])==key for s in spikes):
                        continue
                    spikes.append(dict(peak, seat=seat, batch=batch["batch"], tick=batch["tick"], region=label))
    spans = sorted((s["qpc_start"]-1.0, s["qpc_end"]+1.0) for s in spikes)
    merged = []
    for lo, hi in spans:
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1],hi)
        else:
            merged.append([lo,hi])
    starts = [lo for lo,hi in merged]
    def nearby(t):
        i = bisect_right(starts,t)-1
        return i>=0 and t<=merged[i][1]

    gpu = defaultdict(dict)
    for row in csv_rows(target/"gpu_engine.csv"):
        t = float(row["qpc_start_s"])
        if nearby(t):
            engines = gpu[row["seat"]].setdefault((t,float(row["qpc_end_s"])), {})
            identity = (row["luid"],row["physical"],row["engine"],row["engine_type"])
            engines[identity] = int(row["running_100ns"])
    cpus = defaultdict(dict)
    for row in csv_rows(cpu/"cpu.csv"):
        t = float(row["qpc_s"])
        if nearby(t):
            cpus[row["seat"]][t] = (int(row["kernel_100ns"])+int(row["user_100ns"]),int(row["hard_faults_cumulative"]))
    threads = defaultdict(dict)
    row_type = struct.Struct(load(cpu/"receipt.json")["row_schema"])
    with (cpu/"threads.bin").open("rb") as stream:
        while chunk := stream.read(row_type.size*8192):
            for t,pid,tid,k,u,sw,state,why in row_type.iter_unpack(chunk):
                if nearby(t):
                    threads[pid].setdefault(round(t,7), {})[tid] = (k+u, sw, state, why)
    identities = {(int(r["pid"]),int(r["tid"])):r["description"] for r in csv_rows(cpu/"thread-identities.csv")}
    wct = [json.loads(l) for l in (room/"choice-wait"/"wait_chains.jsonl").read_text(encoding="utf-8").splitlines() if l]
    def gpu_slice(seat, a, b):
        inner = sorted(x for x in gpu[seat] if a<=x[0] and x[1]<=b)
        pairs = []
        for left,right in zip(inner,inner[1:]):
            left_data, right_data = gpu[seat][left],gpu[seat][right]
            dt = right[0]-left[0]
            for eng in right_data.keys() & left_data.keys():
                inc = right_data[eng]-left_data[eng]
                if inc>=0 and dt>0:
                    pairs.append((eng,dt,inc))
        engines = defaultdict(lambda:[0.0,0])
        for eng,dt,inc in pairs:
            engines[eng][0]+=dt
            engines[eng][1]+=inc
        results = [{"adapter":e[0],"physical":e[1],"engine":e[2],"type":e[3],"observed_ms":round(dt*1000,3),
                    "running_ms":round(inc/10000,3),"fraction_pct":round(100*inc/1e7/dt,2)} for e,(dt,inc) in engines.items()]
        return {"samples":len(inner), "span_ms":round(1000*(inner[-1][0]-inner[0][0]),3) if len(inner)>1 else 0,
                "busiest_engine":max(results,key=lambda x:x["running_ms"]) if results else None,
                "busiest_3d":max((x for x in results if x["type"]=="3D"),key=lambda x:x["running_ms"],default=None)}
    def cpu_slice(seat, presenter, a, b):
        src = cpus[seat]; ts = sorted(src)
        left = bisect_right(ts,a)-1; right=bisect_left(ts,b)
        out = {"inner_samples":sum(a<=t<=b for t in ts)}
        pid = pids[seat]
        out["presenter_samples"] = [{"qpc":t,"state":threads[pid][t][presenter][2],
                                       "wait_reason_if_waiting":threads[pid][t][presenter][3] if threads[pid][t][presenter][2]==5 else None}
                                      for t in ts if a<=t<=b and presenter in threads[pid].get(t,{})]
        if left<0 or right>=len(ts):
            return out
        def window(t0,t1):
            first,last = threads[pid].get(t0,{}),threads[pid].get(t1,{})
            top=sorted([(diff_units(last[tid][0],first[tid][0]),tid) for tid in first.keys() & last.keys()],reverse=True)[:4]
            return {"qpc_start":t0,"qpc_end":t1,"span_ms":round(1000*(t1-t0),3),
                    "process_cpu_ms":diff_units(src[t1][0],src[t0][0]),"hard_faults":src[t1][1]-src[t0][1],
                    "presenter_cpu_ms":diff_units(last[presenter][0],first[presenter][0]) if presenter in first and presenter in last else None,
                    "top_threads":[{"tid":tid,"name":identities.get((pid,tid)),"cpu_ms":v} for v,tid in top]}
        out["outer"] = window(ts[left],ts[right])
        inner = [t for t in ts if a<=t<=b]
        if len(inner)>=2:
            out["inner"] = window(inner[0],inner[-1])
        return out
    for s in spikes:
        a,b,seat = s["qpc_start"],s["qpc_end"],s["seat"]
        s["gpu"] = {k:gpu_slice(k,a,b) for k in pids}
        s["cpu"] = cpu_slice(seat,s["previous_thread"],a,b)
        s["wct_inside"] = [r for r in wct if str(r.get("seat"))==seat and r.get("nominated_tid")==s["previous_thread"]
                            and r.get("qpc_start") is not None and a<=r["qpc_start"] and r.get("qpc_end",b+1)<=b]
    summary={"room":frames["room"],"gpu_receipt":receipt,"thread_receipt":load(cpu/"receipt.json"),
            "wait_receipt":load(room/"choice-wait"/"receipt.json"), "peaks":spikes}
    (target/"长帧线程与GPU核对.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    for p in sorted((p for p in spikes if p["region"]=="over_50"), key=lambda s:-s["ms"])[:6]:
        print(p["batch"],p["seat"],p["ms"],"GPU",p["gpu"][p["seat"]],"CPU",p["cpu"],"WCT",[(w.get("status"),w.get("nodes")) for w in p["wct_inside"]])
    print("peaks",dict(Counter(s["region"] for s in spikes)))

if __name__ == "__main__":
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument("frames",type=Path)
    args.add_argument("perf",type=Path)
    args.add_argument("gpu",type=Path)
    p=args.parse_args()
    audit(p.frames,p.perf,p.gpu)

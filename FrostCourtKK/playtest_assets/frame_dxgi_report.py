"""Join Windows DXGI Present entry/return to the SDK interval on the same swap chain."""
import argparse
from bisect import bisect_left
from collections import Counter,defaultdict
import csv
import json
from pathlib import Path
from dxgi_events import qpc_events

from summarize_present import percentile


def report(run,out):
    perf=run/"performance"
    meta=json.loads((perf/"overlap-performance.json").read_text(encoding="utf-8"))
    trace=json.loads((perf/"seat-present.json").read_text(encoding="utf-8"))
    capture=json.loads((perf/"frame_capture.json").read_text(encoding="utf-8"))
    clock=capture["clock_start"]
    owners={int(s["pid"]):seat for seat,s in meta["seats"].items()}
    assert set(owners)==set(trace["pids"]) and trace["run"]==run.name
    windows={}
    for pid,seat in owners.items():
        for phase,stage in meta["seats"][seat]["stages"].items():
            windows[pid,phase]=(int(stage["selected_chain"],16),
                [(w["from_qpc_s"],w["to_qpc_s"]) for w in stage["active_combat"]["windows"]])
    pending={}
    calls=defaultdict(list)
    missed=Counter()
    for qpc,pid,tid,eid,data in qpc_events(perf/"seat-present.etl"):
        assert pid in owners
        t=qpc/clock["frequency_hz"]
        key=pid,tid,eid if eid in (42,55) else eid-1
        if eid in (42,55):
            assert key not in pending
            pending[key]=(t,int(data["pIDXGISwapChain"],16),int(data["SyncInterval"]))
        elif key in pending:
            start,chain,sync=pending.pop(key)
            assert t>=start
            calls[pid,chain].append((start,t,tid,int(data["Result"],0),sync))
        else:
            missed["trace_boundary_without_start"]+=1
    missed["trace_boundary_without_stop"]=len(pending)
    for group in calls.values():
        group.sort()
    starts={key:[c[0] for c in group] for key,group in calls.items()}
    frames=defaultdict(list)
    with (perf/"present.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            pid=int(row["ProcessId"])
            chain=int(row["SwapChainAddress"],16)
            end=int(row["QpcTime"])/clock["frequency_hz"]
            ms=float(row["MsBetweenPresents"])
            for (pp,phase),(selected,intervals) in windows.items():
                if pp==pid and selected==chain and ms>0 and any(a<=end-ms/1000 and end<=b for a,b in intervals):
                    frames[pid,phase].append((end-ms/1000,end,ms))
    summary={"clock":"Native ETL QPC (RAW_TIMESTAMP) and original FrameView QpcTime",
             "events_lost":trace["events_lost"],"buffers_lost":trace["log_buffers_lost"],
             "boundary_pairs":dict(missed),"seats":{}}
    rows=[]
    for (pid,phase),group in frames.items():
        seat=owners[pid]
        chain,_=windows[pid,phase]
        key=pid,chain
        calls_for_chain=calls.get(key,[])
        points=starts.get(key,[])
        residual=[]
        for a,b,ms in sorted(group):
            left,right=a,b
            i=bisect_left(points,left-.00001)
            j=bisect_left(points,right-.00001)
            # Confirm both ends to 10 microseconds. Never infer an API wait across a missing Present.
            if (i>=len(points) or j>=len(points) or abs(points[i]-left)>.00001 or abs(points[j]-right)>.00001):
                continue
            residual.extend([abs(1000*(points[i]-left)),abs(1000*(points[j]-right))])
            if ms<=50:
                continue
            inside=1000*sum(max(0,min(end,right)-max(start,left)) for start,end,*rest in calls_for_chain[i:j])
            rows.append(dict(seat=seat,phase=phase,from_qpc_s=round(a,7),to_qpc_s=round(b,7),present_ms=ms,
                             previous_call_ms=round(1000*(calls_for_chain[i][1]-calls_for_chain[i][0]),3),
                             dxgi_ms=round(inside,3),outside_dxgi_ms=round(ms-inside,3),tid=calls_for_chain[i][2],
                             sync_interval=calls_for_chain[i][4],result=calls_for_chain[i][3]))
        key=f"P{seat}_{phase}"
        summary["seats"][key]=dict(frames=len(group),paired=len(residual)//2,
            pairing_pct=round(50*len(residual)/len(group),3),residual_p99_ms=percentile(sorted(residual),.99) if residual else None)
    out.mkdir(parents=True,exist_ok=True)
    (out/f"{run.name}-DXGI核验.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    with (out/f"{run.name}-DXGI慢帧.csv").open("w",encoding="utf-8-sig",newline="") as dst:
        if rows:
            writer=csv.DictWriter(dst,fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    print("Pairs",min(v["pairing_pct"] for v in summary["seats"].values()))
    print("Slowest",sorted(rows,key=lambda r:r["present_ms"],reverse=True)[:3])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    report(args.run,args.out)

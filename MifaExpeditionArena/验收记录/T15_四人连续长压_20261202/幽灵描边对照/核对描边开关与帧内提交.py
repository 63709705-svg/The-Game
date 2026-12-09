"""Verify camp outline toggles and separate native ghost entry from delayed outline activation."""
from bisect import bisect_left
from collections import Counter, defaultdict, deque
import csv
import json
from pathlib import Path
import re
import sys

ASSETS=Path(__file__).resolve().parents[3]/"playtest_assets"
sys.path.insert(0,str(ASSETS))
from analyze_party_soak_stalls import present_streams
from natural_party_performance import verify_renderer_exits


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def assert_ok(ok,msg):
    if not ok:raise ValueError(msg)


def read_stages(room,seat,owner):
    stages=[]
    waiting=defaultdict(deque)
    outlines=set()
    ghosts=set()
    with (room/owner["log"]).open("rb") as src:
        for line in src:
            if not any(v in line for v in (b"event=GHOST_OUTLINE_PROBE ",b"event=GHOST_EXIT ")):continue
            d={k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",line)}
            assert_ok(d["run"]==room.name and d["client"]==seat,"Wrong game marker")
            player=d["player"]
            if d["event"]=="GHOST_EXIT":
                ghosts.discard(player)
                outlines.discard(player)
                continue
            stage=d["stage"]
            t=int(d["counter_ns"])/1e9
            row=dict(stage=stage,player=player,qpc=t,round=int(d["round"]),tick=int(d["tick"]),
                     active_ghosts_before=sorted(ghosts),active_ghost_outlines_before=sorted(outlines))
            if stage=="ghost_without_outline":
                waiting[player].append(row)
                ghosts.add(player)
            elif stage in ("ghost_outline_on","retired_before_outline"):
                assert_ok(waiting[player],"Delayed marker without a corresponding ghost")
                prev=waiting[player].popleft()
                row["ghost_start_qpc"]=prev["qpc"]
                row["actual_delay_s"]=t-prev["qpc"]
                row["ghost_tick"]=prev["tick"]
                prev["matched_stage"]=stage
                prev["matched_qpc"]=t
                if stage=="ghost_outline_on":outlines.add(player)
            elif stage not in ("camp_on","camp_off"):
                raise ValueError("Unknown outline probe marker "+stage)
            stages.append(row)
    assert_ok([s["stage"] for s in stages[:4]]==["camp_on","camp_off","camp_on","camp_off"],"Camp toggle sequence differs")
    assert_ok(all(not m["active_ghosts_before"] for m in stages[:4]),"Camp outline overlapped a ghost")
    return stages


def analyze(room,output):
    perf=room/"performance"
    mapped=load(perf/"seat_processes.json")
    owners=mapped["seats"]
    verify_renderer_exits(room,perf,mapped)
    vm=load(perf/"party-soak-vm/receipt.json")
    capture=load(perf/"seat-present.json")
    quality=load(perf/"dxgi_fallback/dxgi_capture_quality.json")
    assert_ok(vm["run"]==capture["run"]==room.name and quality["capture"]==capture,"Capture identity")
    assert_ok(all(not vm[k] for k in ("events_lost","realtime_buffers_lost","consumer_events_lost","errors"))
              and vm["read_status"]==[0] and vm["guard_exit"]==0,"Incomplete virtual allocation capture")
    assert_ok(capture["events_lost"]==capture["log_buffers_lost"]==0,"DXGI lost events")
    pids={o["pid"]:s for s,o in owners.items()}
    assert_ok({int(k):v for k,v in vm["pids"].items()}==pids and set(capture["pids"])==set(pids),"PID mismatch")
    hz=vm["frequency_hz"]
    assert_ok(hz==load(perf/"frame_capture.json")["clock_start"]["frequency_hz"],"Clock frequency mismatch")
    streams,clocks,chains=present_streams(perf/"dxgi_fallback/dxgi_frames.csv",pids,hz)
    all_vm=defaultdict(list)
    with (perf/"party-soak-vm/vm.csv").open(encoding="utf-8-sig",newline="") as src:
        for r in csv.DictReader(src):
            s=r["seat"]
            assert_ok(pids[int(r["pid"])]==s,"Wrong VM row owner")
            all_vm[s].append(dict(qpc=int(r["qpc_ticks"])/hz,tid=int(r["tid"]),op=int(r["op"]),
                                  flags=int(r["flags"]),size_B=int(r["size_B"])))
    seats={}
    for s,owner in owners.items():
        stages=read_stages(room,s,owner)
        stream=streams[s]
        times=clocks[s]
        most=Counter(f[4] for f in stream).most_common(1)[0]
        tids={f[4] for f in stream}
        for m in stages:
            t=m["qpc"]
            assert_ok(vm["start_qpc"]<=t-.5 and t+.5<=vm["stop_qpc"],"Control outside VM capture")
            base=bisect_left(times,t)
            assert_ok(0<=base<len(stream) and stream[base][0]<=t<=stream[base][1],"Marker outside primary frames")
            m["ghost_or_control_frame"]=dict(sequence=base+1,start=stream[base][0],end=stream[base][1],ms=stream[base][2])
            regions=[]
            for offset,end in [(-.5,0),(0,.5),(.5,1)]:
                a,b=t+offset,t+end
                rows=[v for v in all_vm[s] if a<=v["qpc"]<b]
                same=[v for v in rows if v["tid"] in tids]
                commits=[v for v in same if v["op"]==98 and v["flags"]==4096]
                detailed=[]
                for v in same:
                    if v["size_B"]<2**20:continue
                    i=bisect_left(times,v["qpc"])
                    assert_ok(0<=i<len(stream) and stream[i][0]<=v["qpc"]<=stream[i][1],"VM event outside DXGI frame")
                    frame=stream[i]
                    detailed.append(dict(**v,delay_ms=(v["qpc"]-t)*1000,frame_offset=i-base,frame_sequence=i+1,
                        frame_ms=frame[2],matches_both_present_tids=v["tid"]==frame[3]==frame[4]))
                big=[d for d in detailed if d["op"]==98 and d["flags"]==4096 and d["matches_both_present_tids"]]
                pairs=[dict(tid=b2["tid"],first_B=b1["size_B"],second_B=b2["size_B"],
                            gap_ms=(b2["qpc"]-b1["qpc"])*1000,frame_sequence=b1["frame_sequence"])
                       for b1,b2 in zip(big,big[1:]) if b1["tid"]==b2["tid"] and b1["frame_sequence"]==b2["frame_sequence"]
                       and 0<=b2["qpc"]-b1["qpc"]<=.003]
                covered=stream[bisect_left(times,a):bisect_left(times,b)+1]
                whole=[f for f in covered if a<=f[0] and f[1]<=b]
                regions.append(dict(from_s=offset,to_s=end,all_pid_pure_commit_B=sum(v["size_B"] for v in rows
                            if v["op"]==98 and v["flags"]==4096),presenter_pure_commit_B=sum(v["size_B"] for v in commits),
                            frames=len(whole),complete_max_ms=max((f[2] for f in whole),default=None),
                            large_presenter_events=detailed,adjacent_large_commit_pairs=pairs))
            m["windows"]=regions
            m["other_probe_markers_within_half_second"]=[dict(stage=x["stage"],player=x["player"],qpc=x["qpc"])
                                                for x in stages if x is not m and abs(x["qpc"]-t)<.5]
        seats[s]=dict(pid=owner["pid"],chain=chains[s],primary_presenter_tid=most[0],total_frames=len(stream),
                      primary_presenter_frames=most[1],events=stages)
    result=dict(room=room.name,scope="DXGI interval around raw marker or Windows VM event on the same primary swap chain",
                vm_capture=vm,dxgi=capture,seats=seats)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    return result


if __name__=="__main__":
    analyze(*(Path(p) for p in sys.argv[1:]))

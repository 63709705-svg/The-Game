"""Compare menu-local 8–8.125 MiB VA requests and their native frame, memory and CPU controls."""
from bisect import bisect_left,bisect_right
from collections import defaultdict
import argparse
import json
from pathlib import Path
import struct

from analyze_party_soak_stalls import (existing_frames,present_streams,read,rows,frame_rows,memory_window,SEATS,FIELD)


def process_state(series,a,b):
    times=[v["qpc_s"] for v in series]
    lo=bisect_left(times,a)
    hi=bisect_right(times,b)
    return series[max(0,lo-1):min(len(series),hi+1)]


def frames_for(streams,clocks,seat,a,b):
    frames=frame_rows(streams,clocks,seat,a,b)
    inside=[f for f in frames if f[0]>=a and f[1]<=b]
    longest=max(frames,key=lambda f:f[2],default=None)
    return dict(whole_frames=len(inside),whole_max_ms=max((f[2] for f in inside),default=None),
        intersecting_peak_ms=longest[2] if longest else None,
        intersecting_peak_qpc=longest[:2] if longest else None)


def memory_bracket(points,times,a,b):
    preceding=bisect_left(times,a)-1
    if preceding>=0 and points[preceding][1]>a:
        preceding-=1
    following=bisect_right(times,b)
    if preceding<0 or following>=len(points):
        return None
    return memory_window(points,times,points[preceding][0],points[following][1])


def study(room,report,frames,band_mib=8):
    perf=room/"performance"
    manifest=read(perf/"seat_processes.json")
    if report["run"]!=room.name or manifest["run"]!=room.name or not report["vm_complete"]:
        raise ValueError("Expected matching run and loss-free VA capture")
    hz=report["frequency_hz"]
    low,high=band_mib*1048576,band_mib*1048576+131072
    pids={v["pid"]:s for s,v in manifest["seats"].items()}
    streams,clocks,chains=present_streams(frames,pids,hz)
    if report["chains"]!=chains:
        raise ValueError("Native swap chain differs")
    memory={s:[] for s in SEATS}
    for r in rows(perf/"party-soak-stacks/menu-process.csv"):
        if pids[int(r["pid"])]!=r["seat"]:
            raise ValueError("Memory PID mismatch")
        memory[r["seat"]].append((float(r["qpc_begin"]),float(r["qpc_end"]),int(r["private_B"]),
            int(r["working_set_B"]),int(r["page_faults"])))
    m_times={s:[x[0] for x in values] for s,values in memory.items()}
    states,cpu={},defaultdict(list)
    for s in SEATS:
        points=[]
        for r in rows(perf/f"P{s}"/"process.csv"):
            if pids[int(r["pid"])]!=s:
                raise ValueError("Window PID mismatch")
            points.append(dict(qpc_s=float(r["qpc_s"]),foreground=int(r["foreground"]),
                minimized=int(r["minimized"]),window_observed=int(r["window_observed"])))
        states[s]=points
    for r in rows(perf/"choice-cpu/cpu.csv"):
        if pids[int(r["pid"])]!=r["seat"]:
            raise ValueError("CPU PID mismatch")
        cpu[r["seat"]].append(dict(qpc_s=float(r["qpc_s"]),hard_faults_cumulative=int(r["hard_faults_cumulative"]),
            cpu_100ns=int(r["user_100ns"])+int(r["kernel_100ns"]),read_complete_offset_ms=float(r["sample_cost_ms"])))
    cases=[]
    for m in report["all_menus"]:
        for req in m["reserves_ge_1MiB_in_own_window"]:
            if not low<=req["requested_B"]<=high:
                continue
            s=m["seat"]
            a,b=m["own_range"]
            process={p:dict(memory_inside=memory_window(memory[p],m_times[p],a,b),
                memory_bracket=memory_bracket(memory[p],m_times[p],a,b),
                native_frames=frames_for(streams,clocks,p,a,b),window_state=process_state(states[p],a,b),
                cpu_process=process_state(cpu[p],a,b)) for p in SEATS}
            cases.append(dict(seat=s,batch=m["batch"],round=m["round"],tick=m["tick"],cards=m["cards"],
                owner_range=m["own_range"],reserve=req,observed_frame=m["own_max_ms"],process=process,
                focus_cpu_samples=[],owner_thread_va_events=[],native_peak_events=[v for v in report["unique_frames"].values()
                if v["seat"]==s and any(w["batch"]==m["batch"] for w in v["related_windows"])]))
    all_sites,selected_ops=[],[]
    exact=defaultdict(lambda:defaultdict(list))
    for r in rows(perf/"party-soak-vm/vm.csv"):
        q=int(r["qpc_ticks"])/hz
        tid=int(r["tid"])
        s=r["seat"]
        n,op,flags=int(r["size_B"]),int(r["op"]),int(r["flags"])
        if pids[int(r["pid"])]!=s:
            raise ValueError("VA seat identity mismatch")
        if n==low and op==98:
            exact[s][hex(flags)].append(q)
        if low<=n<=high and (op,flags) in ((98,0x3000),(99,0x8000)):
            selected_ops.append((q,s,tid,n,op,flags))
        for case in cases:
            if s==case["seat"] and tid==case["reserve"]["tid"] and case["owner_range"][0]<=q<=case["owner_range"][1]:
                case["owner_thread_va_events"].append(dict(qpc=q,op=op,flags=flags,size_B=n))
    for q,s,tid,n,op,flags in sorted(selected_ops):
        if op==98 and flags==0x3000:
            overlapping=[m for m in report["all_menus"] if m["seat"]==s and m["whole_menu"][0]<=q<=m["whole_menu"][1]]
            nearest=min((m for m in report["all_menus"] if m["seat"]==s),
                        key=lambda m:min(abs(q-x) for x in m["whole_menu"]),default=None)
            idx=bisect_left(clocks[s],q)
            frame=streams[s][idx] if idx<len(streams[s]) and streams[s][idx][0]<=q else None
            all_sites.append(dict(seat=s,tid=tid,requested_B=n,qpc=q,end_qpc=None,event_frame=frame,nearby_batch=nearest["batch"] if nearest else None,
                offset_from_nearest_menu_start_ms=(q-nearest["whole_menu"][0])*1000 if nearest else None,
                inside_open_menu=[m["batch"] for m in overlapping],inside_owner_visible_pre_touch=any(
                    m["own_range"][0] and m["own_range"][1] and m["own_range"][0]<=q<=m["own_range"][1] for m in overlapping)))
        elif op==99 and flags==0x8000:
            for v in reversed(all_sites):
                if v["seat"]==s and v["tid"]==tid and v["requested_B"]==n and v["end_qpc"] is None and 0<=q-v["qpc"]<=2:
                    v["end_qpc"]=q
                    v["native_max_intersecting_request_to_equal_size_release_ms"]=frames_for(streams,clocks,s,v["qpc"],q)["intersecting_peak_ms"]
                    break
    for s,identity in manifest["seats"].items():
        events=[r for r in all_sites if r["seat"]==s]
        points=[]
        with (room/identity["log"]).open("rb") as fp:
            for line in fp:
                if b" event=NATURAL_POP " not in line:continue
                d=dict(FIELD.findall(line))
                if d[b"client"].decode()!=s or d[b"run"].decode()!=room.name:raise ValueError("Native population mark identity mismatch")
                points.append((int(d[b"counter_ns"])/1e9,int(d[b"round"]),int(d[b"tick"]),int(d[b"level"])))
        times=[p[0] for p in points]
        for r in events:
            idx=bisect_right(times,r["qpc"])
            r["battle_population_brackets"]=points[max(0,idx-1):min(len(points),idx+1)]
    interested=defaultdict(list)
    for case in cases:
        case["owner_thread_va_events"].sort(key=lambda r:r["qpc"])
        grouped=defaultdict(list)
        for op in case["owner_thread_va_events"]:
            grouped[f"{op['op']}/{op['flags']:#x}"].append(op)
        case["va_bursts"]={k:dict(first_qpc=x[0]["qpc"],last_qpc=x[-1]["qpc"],count=len(x),requested_B=sum(e["size_B"] for e in x))
                        for k,x in grouped.items()}
        s=case["seat"]
        if grouped["98/0x1000"]:
            lo,hi=grouped["98/0x1000"][0]["qpc"],grouped["98/0x1000"][-1]["qpc"]
            case["commit_span"]={"qpc":[lo,hi],"wall_ms":1000*(hi-lo),
                "memory_bracket":memory_bracket(memory[s],m_times[s],lo,hi),
                "memory_inside":memory_window(memory[s],m_times[s],lo,hi),
                "cpu_process":process_state(cpu[s],lo,hi),"native_frames":{p:frames_for(streams,clocks,p,lo,hi) for p in SEATS}}
        case["worker_identity"]=next((r for r in rows(perf/"choice-cpu/thread-identities.csv") if r["seat"]==s and
            int(r["tid"])==case["reserve"]["tid"]),None)
        for r in case["process"][s]["cpu_process"]:
            interested[manifest["seats"][s]["pid"],round(r["qpc_s"],7)].append(case)
    schema=struct.Struct(read(perf/"choice-cpu/receipt.json")["row_schema"])
    if interested:
        with (perf/"choice-cpu/threads.bin").open("rb") as fp:
            while chunk:=fp.read(8192*schema.size):
                for q,pid,tid,k,u,cs,state,wait in schema.iter_unpack(chunk):
                    for case in interested.get((pid,round(q,7)),()):
                        if tid==case["reserve"]["tid"]:
                            case["focus_cpu_samples"].append(dict(qpc_s=q,kernel_100ns=k,user_100ns=u,context_switches=cs,
                                state=state,wait_reason=wait))
    return dict(run=room.name,screening=f"Every seat's local visible-to-first-touch window; op98, flags 0x3000, "
        f"requested bytes from {low} through {high} inclusive. Near-size VA events do not identify a texture.",
        units="VA amounts are request sizes. CPU and window samples include one bracket at each edge. General page faults "
        "are OS process totals distinct from independently sampled hard_faults_cumulative.",chains=chains,cases=cases,
        queried_band_mib=band_mib,exact_size_allocations_by_flags={s:{k:dict(count=len(ts),first_qpc=min(ts),last_qpc=max(ts))
            for k,ts in entries.items()} for s,entries in exact.items()},
        **{f"reservations_{band_mib}_to_{band_mib}_125MiB_all_phases":all_sites})


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("room",type=Path)
    ap.add_argument("diagnosis",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("--frames",type=Path)
    ap.add_argument("--size-mib",type=int,choices=(4,8),default=8)
    args=ap.parse_args()
    result=study(args.room,read(args.diagnosis),args.frames or existing_frames(args.room),args.size_mib)
    args.out.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(result["run"],len(result["cases"]),"requests")

"""Join four-seat soak menus, genuine DXGI intervals, context samples and VA events in QPC time."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import csv
import ctypes as ct
import json
from pathlib import Path
import struct
import sys
import tempfile

ASSETS = Path(__file__).resolve().parent
sys.path.insert(0, str(ASSETS))
from analyze_choice_frames import dxgi_frames
from party_soak_stacks import FIELD, Menu, PEER_LEAD, SEATS, SILENCE


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def native_frequency(etl):
    from dxgi_events import Callback,Logfile
    @Callback
    def unused(record):
        pass
    adv=ct.WinDLL("advapi32",use_last_error=True)
    adv.OpenTraceW.argtypes=[ct.POINTER(Logfile)]
    adv.OpenTraceW.restype=ct.c_ulonglong
    adv.CloseTrace.argtypes=[ct.c_ulonglong]
    log=Logfile(file=str(etl.resolve()),mode=0x10001000,callback=unused)
    handle=adv.OpenTraceW(ct.byref(log))
    if handle==2**64-1:
        raise ct.WinError(ct.get_last_error())
    try:
        return struct.unpack_from("<q",bytes(log.file_header),256)[0]
    finally:
        adv.CloseTrace(handle)


def menus(room, mapping):
    result = {}
    for seat, identity in mapping.items():
        log = room / identity["log"]
        reader = Menu(room.name,seat)
        entries = []
        pulses = []
        picked = None
        participants = None
        with log.open("rb") as f:
            for line in f:
                if b" event=NATURAL_CARD_PULSE " in line and reader.batch:
                    data = dict(FIELD.findall(line))
                    if data[b"run"].decode()!=room.name or data[b"client"].decode()!=seat:
                        raise ValueError("Wrong pulse identity")
                    if reader.round==int(data[b"round"]) and reader.tick==int(data[b"tick"]):
                        pulses.append(int(data[b"counter_ns"])/1e9)
                    continue
                if b" event=NATURAL_CARD_TRACE " not in line:
                    continue
                if b"action=CHOICE_OPEN " in line:
                    pulses = []
                    picked = None
                    participants = dict(FIELD.findall(line)).get(b"seats", b"").decode()
                elif b"action=CHOICE_INPUT_SENT " in line and reader.batch and picked is None:
                    data=dict(FIELD.findall(line))
                    if data.get(b"source")==seat.encode() and data.get(b"batch")==reader.batch.encode():
                        picked=data.get(b"option",b"").decode()
                if b"action=CHOICE_CLOSE " in line:
                    data = dict(FIELD.findall(line))
                    if data[b"run"].decode() != room.name or data[b"client"].decode() != seat:
                        raise ValueError("Wrong close identity")
                    if reader.batch == data[b"batch"].decode():
                        entries.append(dict(round=reader.round, tick=reader.tick, level=reader.level, batch=reader.batch,
                            start=reader.opened, visible=reader.visible, touch=reader.touch,
                            end=int(data[b"counter_ns"])/1e9, cards=reader.options if reader.visible else None,
                            pulse_qpc=pulses, selected=picked, participants=participants))
                reader.read(line)
        result[seat] = entries
    return result


def present_streams(path, pid_seats, hz):
    candidates = {s:Counter() for s in pid_seats.values()}
    for r in rows(path):
        candidates[pid_seats[int(r["ProcessId"])]][r["SwapChainAddress"]] += 1
    chains = {s:counts.most_common(1)[0][0] for s,counts in candidates.items()}
    streams = {s:[] for s in chains}
    for r in rows(path):
        seat = pid_seats[int(r["ProcessId"])]
        if chains[seat] != r["SwapChainAddress"]:
            continue
        t = int(r["QpcTime"])/hz
        ms = float(r["MsBetweenPresents"])
        start = streams[seat][-1][1] if streams[seat] else t-ms/1000.
        if abs((t-start)*1000-ms) > .001:
            raise ValueError("Nonconsecutive primary DXGI intervals")
        streams[seat].append((start,t,ms,int(r["PreviousThreadId"]),int(r["ThreadId"]),float(r["PreviousPresentCallMs"])))
    return streams, {seat:[f[1] for f in frames] for seat,frames in streams.items()}, chains


def slc(times, rows, a, b):
    return rows[bisect_left(times,a):bisect_right(times,b)]


def frame_rows(streams, times, seat, a, b):
    return [f for f in streams[seat][bisect_left(times[seat],a):bisect_right(times[seat],b)+1]
            if f[0] < b and f[1] > a]


def trigger_opportunity(owner, peers, seat, a, b):
    """Offline time in which original QPC markers permit this trigger, ignoring I/O and the busy sampler."""
    a,b=max(a,owner["start"]),min(b,owner["end"],owner["start"]+5)
    if a>=b:
        return dict(available_ms=0, local_silence_max_ms=0)
    def timeline(w):
        return sorted([w["start"],*w["pulse_qpc"],*[x for x in (w["visible"],w["touch"]) if x]])
    owner_stamps=timeline(owner)
    peers={p:(w["start"],w["end"],timeline(w)) for p,w in peers.items() if p!=seat}
    # The eligible predicate can change only at a marker, an active edge or an expiry.
    edges={a,b,*[x for t in owner_stamps for x in (t,t+SILENCE) if a<x<b]}
    for low,high,stamps in peers.values():
        edges.update(x for x in (low,high) if a<x<b)
        edges.update(x for q in stamps for x in (q,q+.120) if a<x<b)
    points=sorted(edges)
    eligible,max_silence=0,0
    for left,right in zip(points,points[1:]):
        t=(left+right)/2
        own=owner_stamps[bisect_right(owner_stamps,t)-1]
        max_silence=max(max_silence,right-own)
        if t-own < SILENCE:
            continue
        for low,high,stamps in peers.values():
            if low<=t<high:
                q=stamps[bisect_right(stamps,t)-1]
                if 0<=t-q<=.120 and q-own>=PEER_LEAD:
                    eligible+=right-left
                    break
    return dict(available_ms=round(1000*eligible,3),local_silence_max_ms=round(1000*max_silence,3))


def vm_detail(events, a, b):
    groups = defaultdict(lambda:[0,0])
    tids = defaultdict(lambda:defaultdict(lambda:[0,0]))
    for q, tid, op, size, flags in events:
        label = f"{op}/{flags:#x}"
        groups[label][0] += 1
        groups[label][1] += size
        tids[tid][label][0] += 1
        tids[tid][label][1] += size
    return dict(events=len(events), by_operation_and_flags=dict(groups), by_tid=dict(tids),
                interval_s=[a,b], unit="event count and requested bytes; op98 allocation, op99 free")


def menu_reserves(events):
    large=[(q,tid,size) for q,tid,op,size,flags in events if op==98 and flags==0x3000 and size>=1048576]
    if not large:
        return []
    groups=vm_detail(events,events[0][0],events[-1][0])["by_tid"]
    return [dict(qpc=q,tid=tid,requested_B=size,thread_window_activity=groups[tid]) for q,tid,size in large]


def peak(seat, f, clocks):
    a,b,ms,prev,tid,call = f
    return dict(start=a,end=b,ms=ms,tid_start=prev,tid_end=tid,previous_call_ms=call,
                peers={p:bisect_right(t,b)-bisect_right(t,a) for p,t in clocks.items() if p!=seat})


def memory_window(points, times, a, b):
    interior=[row for row in slc(times,points,a,b) if row[1]<=b]
    if len(interior)<2:
        return {"samples":len(interior)}
    first,last=interior[0],interior[-1]
    return dict(samples=len(interior), first_qpc=first[0], last_qpc=last[1],
                first_private_B=first[2],last_private_B=last[2],
                first_working_set_B=first[3],last_working_set_B=last[3],
                private_delta_B=last[2]-first[2],working_set_delta_B=last[3]-first[3],
                page_faults_delta=last[4]-first[4])


def capture_details(r, armed):
    seat = r["seat"]
    sample = r.get("sample")
    if not sample:
        return dict(error=r.get("error"))
    if (sample["pid"] != armed["pids"][seat] or r["pid"] != sample["pid"] or
            (r["presenter_tid"],r["presenter_created"]) != tuple(armed["presenters"][seat])):
        raise ValueError("Stack PID or presenter does not match")
    threads=[]
    for t in sample["threads"]:
        if [t["thread_created"],t["role"]] != armed["targets"][seat][str(t["tid"])]:
            raise ValueError("Thread identity mismatch")
        cpu_ms = None
        if t["second_user_100ns"] is not None:
            cpu_ms=((t["second_kernel_100ns"]+t["second_user_100ns"])-
                    (t["first_kernel_100ns"]+t["first_user_100ns"]))/10000
        threads.append(dict(tid=t["tid"],role=t["role"],stack=t["frames"],status=t["stack_status"],
                            cpu_between_contexts_ms=cpu_ms,first_leaf=t["first_pc"],second_leaf=t["second_pc"],
                            texture_clear=t.get("texture_clear_counts")))
    return dict(start=sample["before_qpc"], end=sample["second_capture_end_qpc"],
                first_capture_end=sample["after_capture_qpc"],second_capture_begin=sample["second_begin_qpc"],
                released=sample["after_release_qpc"], acquisition_ms=[sample["capture_ms"],sample["second_capture_ms"]],
                threads=threads)


def cpu_for_peaks(folder, search):
    if not search or not (folder/"receipt.json").is_file():
        return {}
    windows = defaultdict(list)
    for key, pid, a, b in search:
        windows[pid].append((a,b,key))
    starts = {}
    for pid in windows:
        windows[pid].sort()
        starts[pid] = [a for a,_,k in windows[pid]]
    found = defaultdict(dict)
    process_memory = defaultdict(dict)
    for r in rows(folder/"cpu.csv"):
        pid,q=int(r["pid"]),float(r["qpc_s"])
        if pid not in starts:
            continue
        idx=bisect_right(starts[pid],q)-1
        if idx>=0:
            a,b,key=windows[pid][idx]
            if q<=b:
                process_memory[key][q]=(int(r["hard_faults_cumulative"]),int(r["kernel_100ns"])+int(r["user_100ns"]))
    schema=struct.Struct(read(folder/'receipt.json')["row_schema"])
    with (folder/"threads.bin").open("rb") as src:
        while chunk:=src.read(8192*schema.size):
            for q,pid,tid,k,u,_,state,why in schema.iter_unpack(chunk):
                if pid not in starts:
                    continue
                idx=bisect_right(starts[pid],q)-1
                if idx>=0:
                    a,b,key=windows[pid][idx]
                    if q<=b:
                        found[key].setdefault(q,{})[tid]=(k+u,state,why)
    result={}
    for key,snaps in found.items():
        t=sorted(snaps)
        top=[]
        if len(t)>1:
            old,new=snaps[t[0]],snaps[t[-1]]
            top=sorted(((new[tid][0]-old[tid][0],tid) for tid in old.keys()&new.keys()),reverse=True)
        proc=process_memory[key]
        result[key]=dict(q=t,hot=[dict(tid=tid,cpu_ms=n/10000) for n,tid in top[:5] if n>0])
        if len(t)>1 and round(t[0],7) in proc and round(t[-1],7) in proc:
            first,last=proc[round(t[0],7)],proc[round(t[-1],7)]
            result[key].update(hard_faults_between_inner_samples=last[0]-first[0],
                               process_cpu_between_inner_samples_ms=(last[1]-first[1])/10000)
    return result


def existing_frames(room):
    working=room/"performance/dxgi_fallback/dxgi_frames.csv"
    archived=room/"DXGI/dxgi_frames.csv"
    return archived if archived.is_file() else working


def study(room, csv_path, frame_dest):
    perf=room/"performance"
    identity=read(perf/"seat_processes.json")
    seats=identity["seats"]
    pids={v["pid"]:s for s,v in seats.items()}
    trace=read(perf/"seat-present.json")
    if (trace["run"]!=room.name or identity["run"]!=room.name or set(trace["pids"])!=set(pids)
            or trace["events_lost"] or trace["log_buffers_lost"]):
        raise ValueError("DXGI identity or event losses invalidate frame comparisons")
    hz=read(perf/"frame_capture.json")["clock_start"]["frequency_hz"]
    if hz!=native_frequency(perf/"seat-present.etl"):
        raise ValueError("Native ETL header clock differs from QPC launch calibration")
    if csv_path is None:
        csv_path=existing_frames(room)
        if not csv_path.is_file():
            csv_path=dxgi_frames(room,frame_dest,hz,pids)
    streams,clocks,chains=present_streams(csv_path,pids,hz)
    per_seat=menus(room,seats)
    same_batch=defaultdict(dict)
    for seat,entries in per_seat.items():
        for w in entries:
            same_batch[w["round"],w["tick"],w["batch"]][seat]=w
    vm_dir=perf/"party-soak-vm"
    vm_status=read(vm_dir/"receipt.json") if (vm_dir/"receipt.json").exists() else {}
    guard=read(vm_dir/"guard.json") if (vm_dir/"guard.json").exists() else {}
    vm_ok=bool(vm_status and vm_status["run"]==room.name and vm_status["frequency_hz"]==hz and
               {int(k) for k in vm_status["pids"]}==set(pids) and vm_status["read_status"]==[0] and
               vm_status["guard_exit"]==0 and guard.get("run")==room.name and guard.get("own_session") in ("absent","stopped") and
               not any(vm_status[k] for k in ("events_lost","realtime_buffers_lost","consumer_events_lost","errors")))
    vm={s:[] for s in SEATS}
    if (vm_dir/"vm.csv").exists():
        for r in rows(vm_dir/"vm.csv"):
            seat=r["seat"]
            if pids[int(r["pid"])]!=seat:
                raise ValueError("Nonmatching VA PID")
            vm[seat].append((int(r["qpc_ticks"])/hz,int(r["tid"]),int(r["op"]),int(r["size_B"]),int(r["flags"])))
    for events in vm.values():
        events.sort()
    vm_times={s:[e[0] for e in v] for s,v in vm.items()}
    stack_dir=perf/"party-soak-stacks"
    armed=read(stack_dir/"armed.json")
    if armed["run"]!=room.name or any(armed["creation_filetimes"][s]!=seats[s]["process_start_filetime"] for s in SEATS):
        raise ValueError("Observer seat manifests differ")
    memory={s:[] for s in SEATS}
    for r in rows(stack_dir/"menu-process.csv"):
        if pids[int(r["pid"])]!=r["seat"]:
            raise ValueError("Nonmatching memory sample PID")
        memory[r["seat"]].append((float(r["qpc_begin"]),float(r["qpc_end"]),int(r["private_B"]),
                                  int(r["working_set_B"]),int(r["page_faults"])))
    memory_times={s:[row[0] for row in points] for s,points in memory.items()}
    caps=defaultdict(list)
    for line in (stack_dir/"captures.jsonl").read_text(encoding="utf-8").splitlines():
        r=json.loads(line)
        if r["run"]!=room.name:
            raise ValueError("Foreign stack sample")
        caps[r["seat"],r["round"],r["tick"],r["batch"]].append((r,capture_details(r,armed)))
    records,diagnoses={},[]
    all_menus=[]
    search=[]
    for seat,choices in per_seat.items():
        for w in choices:
            key=(seat,w["round"],w["tick"],w["batch"])
            segment=frame_rows(streams,clocks,seat,w["start"],w["end"])
            slow=[f for f in segment if f[2]>=150]
            samples=caps.pop(key,[])
            peaks=[]
            peer_windows=same_batch[w["round"],w["tick"],w["batch"]]
            global_range=None
            if len(peer_windows)==4 and all(p["visible"] and p["touch"] for p in peer_windows.values()):
                left=max(p["visible"] for p in peer_windows.values())
                right=min(p["touch"] for p in peer_windows.values())
                if left<right:
                    global_range=(left,right)
            own=[f for f in segment if w["visible"] and w["touch"] and w["visible"]<=f[0] and f[1]<=w["touch"]]
            common=[f for f in segment if global_range and global_range[0]<=f[0] and f[1]<=global_range[1]]
            all_menus.append(dict(seat=seat, round=w["round"],tick=w["tick"],batch=w["batch"],level=w["level"],
                cards=w["cards"],selected=w["selected"],participants=w["participants"],
                common_qpc=global_range,own_range=(w["visible"],w["touch"]),whole_menu=(w["start"],w["end"]),
                own_max_ms=max((f[2] for f in own),default=None),common_max_ms=max((f[2] for f in common),default=None),
                reserves_ge_1MiB_in_own_window=menu_reserves(slc(vm_times[seat],vm[seat],w["visible"],w["touch"]))
                    if w["visible"] and w["touch"] else [],
                menu_max_overlapping_ms=max((f[2] for f in segment),default=None),
                frames_inside_own=len(own),frames_inside_common=len(common)))
            if not slow and not samples:
                continue
            for f in slow:
                a,b=f[:2]
                events=slc(vm_times[seat],vm[seat],a,b)
                notes=peak(seat,f,clocks)
                notes["frame_fully_before_touch"]=bool(w["visible"] and w["touch"] and w["visible"]<=a<=b<=w["touch"])
                notes["va"]=vm_detail(events,a,b)
                notes["process_memory_inside"]=memory_window(memory[seat],memory_times[seat],a,b)
                id=f"{seat}/{a:.7f}/{b:.7f}"
                if id not in records:
                    search.append((id,seats[seat]["pid"],a,b))
                    records[id]=notes
                    records[id]["seat"]=seat
                    records[id]["related_windows"]=[]
                    records[id]["confirmed_samples"]=[]
                    records[id]["context_intervals_inside"]=[]
                    records[id]["scheduled_in_or_adjacent"]=[]
                records[id]["related_windows"].append(dict(round=w["round"],tick=w["tick"],batch=w["batch"],
                    same_level=w["level"],full_in_game_menu=w["start"]<=a<=b<=w["end"],
                    full_in_own_visible=notes["frame_fully_before_touch"],
                    full_in_common_visible=bool(global_range and global_range[0]<=a<=b<=global_range[1]),
                    pulse_trigger_opportunity=trigger_opportunity(w,peer_windows,seat,a,b),
                    pulse_counts={s:sum(a<=q<=b for q in v["pulse_qpc"]) for s,v in peer_windows.items()}))
                peaks.append(id)
            matched=[]
            for raw,c in samples:
                ids=[]
                for id in peaks:
                    f=records[id]
                    if "start" in c and f["tid_start"]==f["tid_end"]==raw["presenter_tid"]:
                        parts=[which for which,a,b in (("first",c["start"],c["first_capture_end"]),
                                                       ("second",c["second_capture_begin"],c["end"]))
                               if f["start"]<=a<=b<=f["end"]]
                        if parts:
                            f["context_intervals_inside"].append(dict(requested=raw["requested"],trigger=raw["trigger"],parts=parts))
                    if ("start" in c and f["start"]<=c["start"]<=c["end"]<=f["end"] and
                            f["tid_start"]==f["tid_end"]==raw["presenter_tid"]):
                        ids.append(id)
                        f["confirmed_samples"].append({"trigger":raw["trigger"], "requested":raw["requested"],
                                                       "start":c["start"], "end":c["end"]})
                    if f["start"]-.15<=raw["requested"]<=f["end"]+.15:
                        f["scheduled_in_or_adjacent"].append({"trigger":raw["trigger"], "requested":raw["requested"]})
                given=raw["requested"]
                nearby=frame_rows(streams,clocks,seat,given-.005,given+.005)
                during=frame_rows(streams,clocks,seat,c["start"],c["released"]) if "start" in c else []
                matched.append(dict(trigger=raw["trigger"],requested=given,quiet_ms=(given-raw["latest_local_marker"])*1000,
                    physical_frames_at_request=[peak(seat,x,clocks) for x in nearby],verified_peak_ids=ids, capture=c,
                    native_max_overlapping_full_observer_work_ms=max((f[2] for f in during),default=None)))
            diagnostics=dict(seat=seat,**{k:v for k,v in w.items() if k!="pulse_qpc"},
                pulse_count=len(w["pulse_qpc"]),whole_menu_max_overlapping_ms=max((x[2] for x in segment),default=None),
                long_frame_ids=peaks,samples=matched,
                visible_to_touch_max_inside_ms=max((f[2] for f in segment if w["visible"] and w["touch"] and
                                                   w["visible"]<=f[0] and f[1]<=w["touch"]),default=None))
            if w["visible"] is not None:
                a,b=w["visible"]-.25,w["visible"]+.75
                diagnostics["vm_around_visible"]=vm_detail(slc(vm_times[seat],vm[seat],a,b),a,b)
            diagnoses.append(diagnostics)
    cpu=cpu_for_peaks(perf/"choice-cpu",search)
    for key,v in records.items():
        v["cpu_samples_inside"]=cpu.get(key,dict(q=[],hot=[]))
    coverage={}
    for scope in ("all_overlapping", "full_in_game_menu", "full_in_own_visible", "full_in_common_visible"):
        eligible={k:f for k,f in records.items() if scope=="all_overlapping" or any(w[scope] for w in f["related_windows"])}
        verified=sorted(k for k,f in eligible.items() if any(s["trigger"]=="pulse_gap" for s in f["confirmed_samples"]))
        coverage[scope]=dict(total=len(eligible),confirmed_pulse_trigger=len(verified),
                             misses=sorted(eligible.keys()-set(verified)),
                             no_request_nearby=sorted(k for k,f in eligible.items() if not f["scheduled_in_or_adjacent"]),
                             no_pulse_request_during=sorted(k for k,f in eligible.items() if not any(
                                 r["trigger"]=="pulse_gap" and f["start"]<=r["requested"]<=f["end"]
                                 for r in f["scheduled_in_or_adjacent"])))
    requests=[(w,s) for w in diagnoses for s in w["samples"] if s["trigger"]=="pulse_gap"]
    trigger_quality=dict(requests=len(requests),double_snapshot_in_confirmed_frame=sum(bool(s["verified_peak_ids"]) for _,s in requests),
        unmatched=[dict(seat=w["seat"],round=w["round"],tick=w["tick"],batch=w["batch"],requested=s["requested"],
            own_participation=w["seat"] in (w["participants"] or "").split(","),had_visible_card=w["visible"] is not None,
            whole_menu_peak_overlapping_ms=w["whole_menu_max_overlapping_ms"]) for w,s in requests if not s["verified_peak_ids"]])
    return dict(run=room.name,frequency_hz=hz,chains=chains,trace=trace,vm_complete=vm_ok,
        completed_menus={s:len(x) for s,x in per_seat.items()},unclosed_sample_windows=[list(k) for k in caps],
        coverage=coverage,trigger_quality=trigger_quality,unique_frames=records,windows=diagnoses,all_menus=all_menus)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--frames",type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result=study(args.room,args.frames,Path(tmp))
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print("distinct >=150ms menu-overlapping frames",len(result["unique_frames"]),
          "sampled windows",sum(bool(w["samples"]) for w in result["windows"]),
          "overlapping hot snapshots",sum(bool(s["verified_peak_ids"]) and s["trigger"]=="pulse_gap"
            for w in result["windows"] for s in w["samples"]))

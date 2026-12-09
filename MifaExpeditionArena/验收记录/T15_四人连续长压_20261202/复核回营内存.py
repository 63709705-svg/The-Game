"""Reconcile identical camp checkpoints with private bytes, working set and virtual-region evidence."""
import csv
import json
from pathlib import Path
import re
import statistics
import sys
from bisect import bisect_left


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def analyze(room, frames, out):
    perf=room/"performance"
    identity=load(perf/"seat_processes.json")
    soak=load(perf/"party_soak.json")
    frame=load(frames)
    if room.name!=identity["run"] or room.name!=soak["room"] or room.name!=frame["room"]:
        raise ValueError("Room identity mismatch")
    region_receipt=None
    if (perf/"party_soak_regions.log").is_file():
        region_receipt=load(perf/"party-soak-camp-regions/receipt.json")
        if region_receipt["room"]!=room.name or region_receipt["stop"]!="supervisor stop_present":
            raise ValueError("Region observer did not finish with this supervisor")
    result,stage_samples,game_cleanup={},{},{}
    for seat,owner in identity["seats"].items():
        if region_receipt:
            check=region_receipt["seats"][seat]
            expected=list(range(soak["cycles"]+1))
            if (check["pid"]!=owner["pid"] or check["creation_filetime"]!=owner["process_start_filetime"]
                    or check["cycles"]!=expected):
                raise ValueError("Region observer missed a camp or inspected another owner")
        with (perf/f"P{seat}"/"process.csv").open(encoding="utf-8-sig",newline="") as f:
            samples=list(csv.DictReader(f))
        if any(int(r["pid"])!=owner["pid"] for r in samples):
            raise ValueError("Wrong process")
        times=[float(r["qpc_s"]) for r in samples]
        stage_samples[seat]=[]
        game_cleanup[seat]=[]
        lua_at_leave={}
        with (room/owner["log"]).open("rb") as src:
            for line in src:
                if b"event=PARTY_SOAK_CAMP " in line and b"lua_kib=" in line:
                    raw=dict(re.findall(rb"\b(\w+)=([^\s]+)",line))
                    if raw[b"client"].decode()!=seat or raw[b"run"].decode()!=room.name:
                        raise ValueError("Lua memory sample identity mismatch")
                    lua_at_leave[int(raw[b"cycle"])]=(int(raw[b"counter_ns"])/1e9,float(raw[b"lua_kib"]))
                    continue
                if b"event=ENEMY_LIFETIME_CLEAR " in line or b"event=FEEDBACK_CLEAR " in line:
                    raw=dict(re.findall(rb"\b(\w+)=([^\s]+)",line))
                    if raw[b"client"].decode()!=seat or raw[b"run"].decode()!=room.name:
                        raise ValueError("Cleanup marker identity mismatch")
                    game_cleanup[seat].append({k.decode():v.decode() for k,v in raw.items()
                                               if k not in (b"run",b"mode")})
                    continue
                if b"event=NATURAL_MARK " not in line or not any(k in line for k in
                    (b"source_event=EXPEDITION_STAGE ",b"source_event=BOSS_SPAWN ",b"source_event=TRAINING_LOCK ")):
                    continue
                raw=dict(re.findall(rb"\b(\w+)=([^\s]+)",line))
                if raw[b"client"].decode()!=seat or raw[b"run"].decode()!=room.name:
                    raise ValueError("Game marker identity mismatch")
                t=int(raw[b"counter_ns"])/1e9
                idx=bisect_left(times,t)
                a=max(0,idx-1)
                b=min(len(times),idx+1)
                j=min(range(a,b),key=lambda v:abs(times[v]-t))
                stage_samples[seat].append(dict(cycle=int(raw[b"round"]),event=raw[b"source_event"].decode(),
                                                stage=raw.get(b"stage",b"").decode(),tick=int(raw[b"tick"]),
                                                marker_qpc=t,sample_qpc=times[j],sample_offset_s=times[j]-t,
                                                private_B=int(samples[j]["private_B"]),
                                                working_set_B=int(samples[j]["working_set_B"])))
        cycle_points=[]
        previous_region=None
        for point,objects in zip(soak["seats"][seat]["camps"],frame["camp_object_peaks"][seat],strict=True):
            cycle=point["cycle"]
            if cycle!=objects["cycle"]:
                raise ValueError("Mismatched camp")
            start,finish=point["enter_qpc"],point["leave_qpc"]
            quiet=[s for s in samples if start+2<=float(s["qpc_s"])<=finish]
            if not quiet:
                raise ValueError("No process sample during quiet camp")
            row=dict(**point,quiet_sample_count=len(quiet),object_peaks=objects["peaks"])
            if cycle in lua_at_leave:
                qpc,kib=lua_at_leave[cycle]
                if abs(qpc-point["leave_qpc"])>1e-6:
                    raise ValueError("Lua heap reading is not from the same camp leave marker")
                row["lua_kib_at_leave"]=kib
            for k in ("private_B","working_set_B"):
                vals=[int(m[k]) for m in quiet]
                row["quiet_"+k]=dict(min=min(vals),median=statistics.median(vals),max=max(vals))
            path=perf/"party-soak-camp-regions"/f"P{seat}_camp{cycle}.json"
            if region_receipt and not path.is_file():
                raise ValueError("Region checkpoint missing")
            if path.exists():
                region=load(path)
                if (region["pid"]!=owner["pid"] or region["cycle"]!=cycle or
                    region["process_start_filetime"]!=owner["process_start_filetime"] or
                    not start<=region["start_qpc_s"]<=region["finish_qpc_s"]<=finish):
                    raise ValueError("Virtual-region snapshot identity or timing mismatch")
                row.update(region_private_commit_B=region["private_committed_B"],
                           region_start_after_enter_s=region["start_qpc_s"]-start,
                           region_finish_after_enter_s=region["finish_qpc_s"]-start)
                if previous_region:
                    now=region["by_reservation_size_B"]
                    old=previous_region["by_reservation_size_B"]
                    deltas=[]
                    for size in set(now)|set(old):
                        delta=now.get(size,{}).get("committed_B",0)-old.get(size,{}).get("committed_B",0)
                        if delta:
                            deltas.append(dict(reservation_B=int(size),delta_B=delta))
                    if sum(k["delta_B"] for k in deltas)!=region["private_committed_B"]-previous_region["private_committed_B"]:
                        raise ValueError("Private commit bucket totals do not reconcile")
                    row["region_previous_cycle"]=previous_region["cycle"]
                    row["region_net_by_endpoint_size"]=sorted(deltas,key=lambda r:abs(r["delta_B"]),reverse=True)
                if region["has_previous_snapshot"]:
                    by_size=[]
                    for size,v in region["by_reservation_size_B"].items():
                        net=v.get("new_commit_B",0)-v.get("removed_commit_B",0)+v.get("existing_delta_B",0)
                        if net:
                            by_size.append(dict(reservation_B=int(size),delta_B=net,
                                                retained_base_delta_B=v.get("existing_delta_B",0),
                                                new_base_commit_B=v.get("new_commit_B",0),
                                                removed_base_commit_B=v.get("removed_commit_B",0)))
                    row["region_size_deltas"]=sorted(by_size,key=lambda r:abs(r["delta_B"]),reverse=True)
                previous_region=region
            cycle_points.append(row)
        result[seat]=cycle_points
    out.write_text(json.dumps(dict(room=room.name,camps=result,stage_samples=stage_samples,
                                   region_receipt=region_receipt,game_cleanup=game_cleanup),
                              ensure_ascii=False,indent=2),encoding="utf-8")


if __name__=="__main__":
    analyze(*(Path(p) for p in sys.argv[1:]))

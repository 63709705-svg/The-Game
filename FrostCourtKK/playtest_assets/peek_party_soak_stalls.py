"""Read just the DXGI spans around captured pulse requests from a flushed, temporary ETL prefix."""
from collections import defaultdict
import argparse
import ctypes as ct
import json
from pathlib import Path
import shutil
import struct
import tempfile
import uuid

from analyze_party_soak_stalls import menus,read
from dxgi_events import Callback,consume_records


def peek(room,after):
    ct.windll.kernel32.SetPriorityClass(ct.windll.kernel32.GetCurrentProcess(),0x40)
    perf=room/"performance"
    man=read(perf/"seat_processes.json")
    if man["run"]!=room.name or set(man["seats"])!=set("1234"):
        raise ValueError("Unexpected room or seat manifest")
    pids={v["pid"]:s for s,v in man["seats"].items()}
    cap=perf/"party-soak-stacks/captures.jsonl"
    requests=[v for v in map(json.loads,cap.read_text().splitlines()) if v["trigger"]=="pulse_gap" and v["requested"]>after]
    if not requests:
        return []
    hz=read(perf/"frame_capture.json")["clock_start"]["frequency_hz"]
    spans=[(int((r["requested"]-1.4)*hz),int((r["requested"]+1.4)*hz)) for r in requests]
    provider=uuid.UUID("ca11c036-0102-4a2d-a6ad-f03cfed5d3c9").bytes_le
    calls,pending=defaultdict(list),{}
    @Callback
    def visit(ptr):
        e=ptr.contents
        h=e.header
        if h.pid not in pids or not any(a<=h.qpc<=b for a,b in spans) or bytes(h.provider)!=provider:
            return
        ident=h.pid,h.tid,h.event_id if h.event_id in (42,55) else h.event_id-1
        if h.event_id in (42,55):
            chain,flags,_=struct.unpack("<QII",ct.string_at(e.payload,16))
            pending[ident]=h.qpc,chain,flags
        elif h.event_id in (43,56) and ident in pending:
            start,chain,flags=pending.pop(ident)
            if not flags&1 and not ct.c_uint32.from_address(e.payload).value:
                calls[pids[h.pid],chain].append((start,h.tid))
    with tempfile.TemporaryDirectory() as tmp:
        copy=Path(tmp)/"partial.etl"
        shutil.copyfile(perf/"seat-present.etl",copy)
        if consume_records(copy,visit)!=hz:
            raise ValueError("Mismatched native QPC frequency")
    stats={}
    menus_by_seat=menus(room,man["seats"])
    for s in man["seats"]:
        groups=[(len(v),k[1],sorted(v)) for k,v in calls.items() if k[0]==s]
        if groups:
            _,chain,points=max(groups)
            stats[s]=chain,[(a/hz,b/hz,(b-a)*1000/hz,lt,rt) for (a,lt),(b,rt) in zip(points,points[1:])
                            if any(x<=a<=b<=y for x,y in spans)]
    result=[]
    for r in requests:
        s=r["seat"]
        if pids[r["pid"]]!=s or r["run"]!=room.name:raise ValueError("Mismatched sample")
        snap=r["sample"]
        menu=next((m for m in menus_by_seat[s] if m["tick"]==r["tick"] and m["batch"]==r["batch"]),None)
        if not menu or s not in stats:continue
        inside=[f for f in stats[s][1] if f[0]<menu["end"] and menu["start"]<f[1]]
        hit=[f for f in inside if f[0]<=snap["before_qpc"]<=snap["second_capture_end_qpc"]<=f[1] and
             f[3]==f[4]==r["presenter_tid"]]
        primary=max(inside,key=lambda f:f[2],default=None)
        result.append(dict(seat=s,tick=r["tick"],batch=r["batch"],requested=r["requested"],primary_chain=hex(stats[s][0]),
            scope=[menu["start"],menu["visible"],menu["touch"],menu["end"]],participants=menu["participants"],cards=r["options"],
            selected=menu["selected"],native_peak=primary,verified_both_contexts=hit,
            peers={p:sum(primary[0]<f[1]<=primary[1] for f in vals[1]) for p,vals in stats.items() if p!=s} if primary else {},
            evidence=[dict(tid=t["tid"],role=t["role"],first=[t["first_pc"].get("module"),t["first_pc"].get("rva")],
                depth=len(t["frames"]),kind=t["stack_status"],clear=t.get("texture_clear_counts"))
                for t in snap["threads"] if t.get("texture_clear_counts") or t["role"]=="presenter" or
                (t["first_pc"].get("module") or "").lower() not in ("ntdll.dll","kernelbase.dll","win32u.dll")]))
    return result


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("room",type=Path)
    ap.add_argument("--after",type=float,default=0)
    args=ap.parse_args()
    print(json.dumps(peek(args.room,args.after),ensure_ascii=False))

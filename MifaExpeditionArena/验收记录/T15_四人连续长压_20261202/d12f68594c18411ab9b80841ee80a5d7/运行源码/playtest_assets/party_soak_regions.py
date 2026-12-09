"""Query the four owner processes at quiet camp checkpoints. Read virtual-region metadata only."""
import ctypes as ct
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys
import time

ASSETS = Path(__file__).resolve().parent
sys.path.insert(0, str(ASSETS))
from memory_attribution import Region, SystemInfo, system_info, virtual_query
from party_soak_vm import check_room
from performance_memory import creation_filetime
from y3_test_job import close_handle, open_process

CAMP = re.compile(rb" event=PARTY_SOAK_CAMP_ENTER counter_ns=(\d+) cycle=(\d+) phase=prepare run=(\w+)")
CONFIG = SystemInfo()
system_info(ct.byref(CONFIG))


def query(owner):
    handle = open_process(0x0400, False, owner["pid"])
    if not handle:
        raise ct.WinError(ct.get_last_error())
    try:
        if creation_filetime(handle) != owner["process_start_filetime"]:
            raise ValueError("Owner identity changed")
        allocations = defaultdict(lambda:[0, 0])
        cursor = 0
        rec = Region()
        while cursor <= CONFIG.maximum:
            if virtual_query(handle,cursor,ct.byref(rec),ct.sizeof(rec)) != ct.sizeof(rec):
                raise ct.WinError(ct.get_last_error())
            end = (rec.base or 0) + rec.size
            if end <= cursor:
                raise RuntimeError("Invalid system region")
            if rec.kind == 0x20000 and rec.allocation:
                group = allocations[rec.allocation]
                group[0] += rec.size
                if rec.state == 0x1000:
                    group[1] += rec.size
            cursor = end
        return dict(allocations)
    finally:
        close_handle(handle)


def snapshot(owner, prior, enter, cycle):
    started = time.perf_counter()
    cur = query(owner)
    complete = time.perf_counter()
    totals = defaultdict(Counter)
    for base in set(cur) | set(prior):
        sz, live = cur.get(base, [0,0])
        prev_sz, previous = prior.get(base, [0,0])
        if not sz:
            totals[prev_sz]["removed_commit_B"] += previous
        elif not prev_sz:
            totals[sz]["new_commit_B"] += live
        else:
            totals[sz]["existing_delta_B"] += live - previous
        if sz:
            totals[sz]["reservation_count"] += 1
            totals[sz]["committed_B"] += live
    record = dict(cycle=cycle, pid=owner["pid"], process_start_filetime=owner["process_start_filetime"],
                  enter_qpc_s=enter, start_qpc_s=started, finish_qpc_s=complete,
                  private_committed_B=sum(v[1] for v in cur.values()), by_reservation_size_B=totals)
    return cur,record


def run(room):
    perf=room/"performance"
    deadline=time.monotonic()+120
    while not (perf/"seat_processes.json").is_file():
        if time.monotonic()>deadline:
            raise RuntimeError("Four-seat PID manifest missing")
        time.sleep(.2)
    room,seats=check_room(room)
    folder=perf/"party-soak-camp-regions"
    folder.mkdir()
    for owner in seats.values():
        handle=open_process(0x0400,False,owner["pid"])
        if not handle:
            raise ct.WinError(ct.get_last_error())
        try:
            if creation_filetime(handle)!=owner["process_start_filetime"]:
                raise ValueError("Owner identity changed")
        finally:
            close_handle(handle)
    (folder/"armed.json").write_text(json.dumps(dict(room=room.name,qpc_s=time.perf_counter(),
                                                     pids={s:o["pid"] for s,o in seats.items()})),encoding="utf-8")
    offsets={s:0 for s in seats}
    old={s:{} for s in seats}
    pending={}
    captured={s:[] for s in seats}
    deadline=time.monotonic()+3600
    while not (perf/"stop_present").is_file():
        if time.monotonic()>=deadline:
            raise TimeoutError("Supervisor did not close collection within one hour")
        for seat,o in seats.items():
            with (room/o["log"]).open("rb") as src:
                src.seek(offsets[seat])
                buf=src.read()
                end=buf.rfind(b"\n")+1
                offsets[seat]+=end
                for t,n,r in CAMP.findall(buf[:end]):
                    if r.decode()!=room.name:
                        raise ValueError("Wrong run")
                    start=int(t)/1e9
                    if abs(time.perf_counter()-start)<5:
                        pending[seat]=(start,int(n))
        for seat,(enter,cycle) in list(pending.items()):
            if time.perf_counter() < enter+2.65:
                continue
            del pending[seat]
            if time.perf_counter() > enter+5.5:
                continue
            prev=old[seat]
            old[seat],row=snapshot(seats[seat],prev,enter,cycle)
            row["has_previous_snapshot"]=bool(prev)
            path=folder/f"P{seat}_camp{cycle}.json"
            with path.open("x",encoding="utf-8") as dst:
                json.dump(row,dst,ensure_ascii=False,indent=2)
            captured[seat].append(cycle)
            print(seat,cycle,round(row["finish_qpc_s"]-enter,3),flush=True)
        time.sleep(.18)
    receipt=dict(room=room.name,seats={s:dict(pid=o["pid"],creation_filetime=o["process_start_filetime"],
                                               cycles=captured[s]) for s,o in seats.items()},
                 end_qpc_s=time.perf_counter(),stop="supervisor stop_present",
                 scope="Query-only virtual-region metadata at camp. No process memory contents or addresses stored.")
    (folder/"receipt.json").write_text(json.dumps(receipt,indent=2),encoding="utf-8")


if __name__=="__main__":
    run(Path(sys.argv[1]))

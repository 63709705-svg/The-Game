"""Read only private-region metadata in the four scheduled post-trial idle windows."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import sys
import time

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "playtest_assets"))
from party_soak_regions import CONFIG, PAGE_CAPACITY, SECOND_CAPACITY, query
from party_soak_vm import check_room
from performance_memory import creation_filetime
from y3_test_job import close_handle, open_process
import ctypes as ct


MARK = re.compile(rb" event=PARTY_CAMP_COLLECT_RETURN counter_ns=(\d+) stage=(idle|odd|even|lua) action=(\w+) ok=(\d+).*? run=(\w+)")
CAPACITIES = (PAGE_CAPACITY, SECOND_CAPACITY)


def snapshot(owner, previous):
    runs = defaultdict(list)
    start = time.perf_counter()
    allocations = query(owner, runs)
    finish = time.perf_counter()
    current = {capacity:{} for capacity in CAPACITIES}
    for address, (capacity, size) in allocations.items():
        if capacity not in current:
            continue
        pages = 0
        for first, count in runs[address]:
            pages |= ((1 << count) - 1) << first
        assert pages.bit_count() * CONFIG.page_size == size
        current[capacity][address] = pages
    totals = {}
    for capacity, values in current.items():
        total = sum(v.bit_count() for v in values.values())
        row = {"reservations":len(values), "committed_B":total * CONFIG.page_size}
        if previous is not None:
            old = previous[capacity]
            overlap = sum((v & old.get(a, 0)).bit_count() for a, v in values.items())
            row.update(persisting_position_B=overlap * CONFIG.page_size,
                       newly_committed_B=(total-overlap) * CONFIG.page_size,
                       no_longer_committed_B=(sum(v.bit_count() for v in old.values())-overlap) * CONFIG.page_size)
        totals[str(capacity)] = row
    receipt = {"start_qpc":start,"finish_qpc":finish,"private_region_B":sum(v[1] for v in allocations.values()),
               "capacity_groups":totals}
    return current, receipt


def run(room):
    room, seats = check_room(room)
    launch = json.loads((room/"supervised_gameplay_launch.json").read_text(encoding="utf-8-sig"))
    assert launch["run"] == room.name and "lua_mifa_camp_collection@yes" in launch["gameplay_options"]
    destination = Path(__file__).parent / room.name
    destination.mkdir(exist_ok=True)
    out = destination/"末营分席回收容量实测.json"
    assert not out.exists()
    for seat, owner in seats.items():
        handle = open_process(0x0400, False, owner["pid"])
        if not handle:
            raise ct.WinError(ct.get_last_error())
        try:
            assert creation_filetime(handle) == owner["process_start_filetime"], seat
        finally:
            close_handle(handle)
    print("Four owned process identities and Windows query permissions verified", flush=True)
    with (room/seats["1"]["log"]).open("rb") as log:
        for line in log:
            match=re.search(rb"event=PARTY_SOAK_BEGIN counter_ns=(\d+) target_ns=(\d+)",line)
            if match:
                earliest_finish=(int(match[1])+int(match[2]))/1e9
                break
        else:
            raise RuntimeError("Start the sidecar after the continuous trial has begun")
    while time.perf_counter() < earliest_finish-10:
        if (room/"performance/stop_present").exists():
            raise RuntimeError("Trial stopped before the post-trial checkpoint")
        time.sleep(2)
    offsets = {s:(room/o["log"]).stat().st_size for s,o in seats.items()}
    previous = dict.fromkeys(seats)
    results = {s:{} for s in seats}
    pending = {}
    deadline = time.monotonic()+3600
    while sum(map(len, results.values())) < 16:
        if time.monotonic() > deadline or (room/"performance/stop_present").exists():
            raise RuntimeError(f"Post-trial readings incomplete: {[(s,list(v)) for s,v in results.items()]}")
        for seat, owner in seats.items():
            with (room/owner["log"]).open("rb") as src:
                src.seek(offsets[seat])
                block = src.read()
            end = block.rfind(b"\n")+1
            offsets[seat] += end
            for clock, name, action, status, run_id in MARK.findall(block[:end]):
                assert run_id.decode() == room.name
                pending[seat,name.decode()] = (int(clock)/1e9,action.decode(),int(status))
        for (seat,stage), (clock,action,status) in list(pending.items()):
            elapsed = time.perf_counter()-clock
            if elapsed < 2.5:
                continue
            if elapsed >= 6:
                raise RuntimeError(f"Missed P{seat} {stage} quiet interval")
            previous[seat], row = snapshot(seats[seat],previous[seat])
            row.update(action=action,ok=status,returned_qpc=clock)
            results[seat][stage]=row
            del pending[seat,stage]
        time.sleep(.25)
    out.write_text(json.dumps({"room":room.name,"scope":"private-region metadata and position counts only",
                               "seats":results}, indent=2)+"\n",encoding="utf-8")
    print(f"Verified 16 quiet-camp readings across four owned clients: {out}")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    run(parser.parse_args().room)

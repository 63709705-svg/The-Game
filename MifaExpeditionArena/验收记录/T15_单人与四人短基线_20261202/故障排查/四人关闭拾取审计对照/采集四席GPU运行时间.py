"""Sample the Windows GPU Engine Running Time counter for only the four mapped game PIDs."""
import argparse
import csv
import ctypes as ct
from ctypes import wintypes as wt
import json
from pathlib import Path
import re
import time

pdh = ct.WinDLL("pdh")
MORE_DATA = 0x800007D2
NO_DATA = 0x800007D5
NO_INSTANCE = 0x800007D1
PERF_RUNNING_TIME = re.compile(r"pid_(\d+)_luid_(\w+?)_phys_(\d+)_eng_(\d+)_engtype_(\w+)", re.I)


class RawCounter(ct.Structure):
    _fields_ = [("status", wt.DWORD), ("timestamp", wt.FILETIME), ("first", ct.c_int64),
                ("second", ct.c_int64), ("multi", wt.DWORD)]


class CounterItem(ct.Structure):
    _fields_ = [("name", wt.LPWSTR), ("raw", RawCounter)]


def bind(name, *types):
    call = getattr(pdh, name)
    call.argtypes = types
    call.restype = wt.DWORD
    return call


H = wt.HANDLE
DWORD_PTR = ct.POINTER(wt.DWORD)
open_query = bind("PdhOpenQueryW", wt.LPCWSTR, ct.c_size_t, ct.POINTER(H))
add_counter = bind("PdhAddEnglishCounterW", H, wt.LPCWSTR, ct.c_size_t, ct.POINTER(H))
collect = bind("PdhCollectQueryData", H)
get_array = bind("PdhGetRawCounterArrayW", H, DWORD_PTR, DWORD_PTR, ct.c_void_p)
close = bind("PdhCloseQuery", H)


def checked(status):
    if status:
        raise OSError(f"PDH status 0x{status:08x}")


def read_engines(counter, expected_pid):
    size, count = wt.DWORD(), wt.DWORD()
    status = get_array(counter, ct.byref(size), ct.byref(count), None)
    if status in (NO_DATA, NO_INSTANCE) or (status == 0 and not size.value):
        return []
    if status != MORE_DATA:
        checked(status)
    for _ in range(3):
        data = ct.create_string_buffer(size.value)
        status = get_array(counter, ct.byref(size), ct.byref(count), data)
        if status == MORE_DATA:
            continue
        if status in (NO_DATA, NO_INSTANCE):
            return []
        checked(status)
        result = []
        for item in (CounterItem * count.value).from_buffer(data):
            match = PERF_RUNNING_TIME.fullmatch(item.name)
            if match and int(match[1]) == expected_pid and item.raw.status in (0, 1):
                result.append((match[2], match[3], match[4], match[5], item.raw.first))
        return result
    return []


def mapped_renderers(room):
    path = room / "performance" / "seat_processes.json"
    mapping = json.loads(path.read_text(encoding="utf-8-sig"))
    if mapping["run"] != room.name or set(mapping["seats"]) != {"1", "2", "3", "4"}:
        raise ValueError("Wrong room or seat mapping")
    seats = mapping["seats"]
    if len(set(v["pid"] for v in seats.values())) != 4:
        raise ValueError("Duplicate PID")
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
    kernel.OpenProcess.restype = H
    kernel.GetProcessTimes.argtypes = (H,) + (ct.POINTER(wt.FILETIME),) * 4
    kernel.CloseHandle.argtypes = (H,)
    for owner in seats.values():
        if owner["image"].lower() != "game_x64h.exe":
            raise ValueError("Unexpected executable")
        handle = kernel.OpenProcess(0x1000, False, owner["pid"])
        if not handle:
            raise ct.WinError(ct.get_last_error())
        try:
            stamps = [wt.FILETIME() for _ in range(4)]
            if not kernel.GetProcessTimes(handle, *(ct.byref(v) for v in stamps)):
                raise ct.WinError(ct.get_last_error())
            created = stamps[0].dwLowDateTime | (stamps[0].dwHighDateTime << 32)
            if created != owner["process_start_filetime"]:
                raise ValueError("Renderer PID was reused")
        finally:
            kernel.CloseHandle(handle)
    return seats


def sample(room, output, seconds, period):
    until = time.monotonic() + 90
    mapping = room / "performance" / "seat_processes.json"
    while not mapping.exists() and time.monotonic() < until:
        time.sleep(0.25)
    seats = mapped_renderers(room)
    output.mkdir(parents=True, exist_ok=True)
    query = H()
    checked(open_query(None, 0, ct.byref(query)))
    counters = {}
    start = time.perf_counter()
    polls = 0
    available = {seat: 0 for seat in seats}
    activity = {seat: set() for seat in seats}
    try:
        for seat, owner in seats.items():
            counter = H()
            checked(add_counter(query, rf"\GPU Engine(pid_{owner['pid']}_*)\Running Time", 0, ct.byref(counter)))
            counters[seat] = counter
        with (output / "gpu_engine.csv").open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("qpc_start_s", "qpc_end_s", "seat", "pid", "luid", "physical", "engine",
                             "engine_type", "running_100ns"))
            while time.perf_counter()-start < seconds and not (room/"performance"/"stop_present").exists():
                t0 = time.perf_counter()
                status = collect(query)
                t1 = time.perf_counter()
                if status != NO_DATA:
                    checked(status)
                    for seat, counter in counters.items():
                        rows = read_engines(counter, seats[seat]["pid"])
                        if rows:
                            available[seat] += 1
                        for luid, physical, engine, kind, raw in rows:
                            if raw > 0:
                                activity[seat].add(kind)
                            writer.writerow((f"{t0:.7f}", f"{t1:.7f}", seat, seats[seat]["pid"], luid, physical, engine, kind, raw))
                polls += 1
                if polls % 10 == 0:
                    stream.flush()
                time.sleep(max(0, t0 + period - time.perf_counter()))
    finally:
        close(query)
    result = {"run": room.name, "pids": {s:v["pid"] for s,v in seats.items()}, "polls": polls,
              "polls_with_counters": available, "nonzero_counter_types": {s:sorted(v) for s,v in activity.items()},
              "period_s": period, "qpc_start": start, "qpc_end": time.perf_counter(),
              "source": "Windows GPU Engine Running Time; per-PID per-engine cumulative 100ns; not queue depth"}
    (output / "gpu_receipt.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    if not all(available.values()):
        raise ValueError("One or more seats missing GPU engine counters")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--seconds", type=float, default=670)
    parser.add_argument("--period", type=float, default=.1)
    args = parser.parse_args()
    sample(args.room, args.out, args.seconds, args.period)

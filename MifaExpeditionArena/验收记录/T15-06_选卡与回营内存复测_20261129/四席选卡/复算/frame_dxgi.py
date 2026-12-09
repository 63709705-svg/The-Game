"""Capture only DXGI Present entry/exit events for an already-running four-seat test."""
import argparse
import ctypes as ct
from ctypes import wintypes as wt
import json
from pathlib import Path
import time
import uuid


class Guid(ct.Structure):
    _fields_ = [("data", ct.c_ubyte * 16)]


class Wnode(ct.Structure):
    _fields_ = [("BufferSize", wt.ULONG), ("ProviderId", wt.ULONG), ("HistoricalContext", ct.c_ulonglong),
                ("TimeStamp", ct.c_longlong), ("Guid", Guid), ("ClientContext", wt.ULONG), ("Flags", wt.ULONG)]


class Properties(ct.Structure):
    _fields_ = [("Wnode", Wnode), *[(name, wt.ULONG) for name in (
        "BufferSize", "MinimumBuffers", "MaximumBuffers", "MaximumFileSize", "LogFileMode", "FlushTimer",
        "EnableFlags", "AgeLimit", "NumberOfBuffers", "FreeBuffers", "EventsLost", "BuffersWritten",
        "LogBuffersLost", "RealTimeBuffersLost")], ("LoggerThreadId", wt.HANDLE),
        ("LogFileNameOffset", wt.ULONG), ("LoggerNameOffset", wt.ULONG)]


class Filter(ct.Structure):
    _fields_ = [("Ptr", ct.c_ulonglong), ("Size", wt.ULONG), ("Type", wt.ULONG)]


class Parameters(ct.Structure):
    _fields_ = [("Version", wt.ULONG), ("EnableProperty", wt.ULONG), ("ControlFlags", wt.ULONG),
                ("SourceId", Guid), ("EnableFilterDesc", ct.POINTER(Filter)), ("FilterDescCount", wt.ULONG)]


def checked(result):
    if result:
        raise ct.WinError(result)


def capture(run, seconds=250):
    folder = run / "performance"
    mapping = folder / "seat_processes.json"
    deadline = time.monotonic() + seconds
    while not mapping.exists() and time.monotonic() < deadline:
        time.sleep(.1)
    seats = json.loads(mapping.read_text(encoding="utf-8"))
    assert seats["players"] == 4 and seats["run"] == run.name
    if (folder/"stop_present").exists():
        raise RuntimeError("Run already ended")
    name = "Mifa4Present-" + run.name
    target = (folder / "seat-present.etl").resolve()
    if target.exists():
        raise FileExistsError(target)
    adv = ct.WinDLL("advapi32")
    adv.StartTraceW.argtypes = [ct.POINTER(ct.c_ulonglong), wt.LPCWSTR, ct.c_void_p]
    adv.ControlTraceW.argtypes = [ct.c_ulonglong, wt.LPCWSTR, ct.c_void_p, wt.ULONG]
    adv.EnableTraceEx2.argtypes = [ct.c_ulonglong, ct.POINTER(Guid), wt.ULONG, wt.BYTE,
                                   ct.c_ulonglong, ct.c_ulonglong, wt.ULONG, ct.POINTER(Parameters)]
    buffer = ct.create_string_buffer(ct.sizeof(Properties) + 4096)
    prop = Properties.from_buffer(buffer)
    prop.Wnode.BufferSize = len(buffer)
    prop.Wnode.ClientContext = 1  # QueryPerformanceCounter
    prop.Wnode.Flags = 0x20000  # WNODE_FLAG_TRACED_GUID
    prop.LogFileMode = 1
    prop.BufferSize, prop.MinimumBuffers, prop.MaximumBuffers, prop.MaximumFileSize = 64, 4, 32, 64
    prop.LoggerNameOffset, prop.LogFileNameOffset = ct.sizeof(Properties), ct.sizeof(Properties) + 256
    for value, offset in ((name, prop.LoggerNameOffset), (str(target), prop.LogFileNameOffset)):
        data = (value + "\x00").encode("utf-16le")
        assert len(data)+offset <= len(buffer)
        ct.memmove(ct.addressof(buffer)+offset, data, len(data))
    provider = Guid.from_buffer_copy(uuid.UUID("ca11c036-0102-4a2d-a6ad-f03cfed5d3c9").bytes_le)
    pids = (wt.ULONG * 4)(*[owner["pid"] for owner in seats["seats"].values()])
    # EVENT_FILTER_EVENT_ID: FilterIn, Reserved, Count, Events[].
    events = (ct.c_ushort * 6)(1, 4, 42, 43, 55, 56)
    filters = (Filter * 2)(Filter(ct.addressof(pids), ct.sizeof(pids), 0x80000004),
                           Filter(ct.addressof(events), ct.sizeof(events), 0x80000200))
    params = Parameters(Version=2, EnableFilterDesc=filters, FilterDescCount=2)
    handle = ct.c_ulonglong()
    checked(adv.StartTraceW(ct.byref(handle), name, buffer))
    start = time.perf_counter()
    try:
        checked(adv.EnableTraceEx2(handle, ct.byref(provider), 1, 5, 2, 0, 0, ct.byref(params)))
        while time.monotonic() < deadline and not (folder/"stop_present").exists():
            time.sleep(.2)
    finally:
        checked(adv.ControlTraceW(handle, None, buffer, 1))
        (folder/"seat-present.json").write_text(json.dumps(dict(run=run.name,pids=list(pids),
            event_ids=[42,43,55,56],started_qpc_s=start,stopped_qpc_s=time.perf_counter(),
            buffers_written=prop.BuffersWritten,events_lost=prop.EventsLost,
            log_buffers_lost=prop.LogBuffersLost),indent=2),encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--seconds", type=int, default=250)
    args=parser.parse_args()
    capture(args.run,args.seconds)

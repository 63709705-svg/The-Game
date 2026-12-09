"""Stream QPC-stamped virtual allocation/free events of the four bound Y3 clients."""
from collections import Counter
from contextlib import ExitStack
import csv
import ctypes as ct
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid

ASSETS = Path(__file__).resolve().parent
sys.path.insert(0, str(ASSETS))
from dxgi_events import Callback, Logfile
from frame_dxgi import Guid, Properties, checked
from performance_memory import creation_filetime
from y3_test_job import api

SYSTEM_REALTIME = 0x02000000 | 0x100
PAGE = uuid.UUID("3d6fa8d3-fe05-11d0-9dda-00c04fd7ba7c").bytes_le
U64 = ct.c_ulonglong
adv = ct.WinDLL("advapi32", use_last_error=True)
kernel = ct.WinDLL("kernel32", use_last_error=True)
start_trace = api(adv, "StartTraceW", wt.ULONG, ct.POINTER(U64), wt.LPCWSTR, ct.c_void_p)
control = api(adv, "ControlTraceW", wt.ULONG, U64, wt.LPCWSTR, ct.c_void_p, wt.ULONG)
open_trace = api(adv, "OpenTraceW", U64, ct.POINTER(Logfile))
process = api(adv, "ProcessTrace", wt.ULONG, ct.POINTER(U64), wt.ULONG, ct.c_void_p, ct.c_void_p)
close_trace = api(adv, "CloseTrace", wt.ULONG, U64)
open_proc = api(kernel, "OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
close = api(kernel, "CloseHandle", wt.BOOL, wt.HANDLE)
wait = api(kernel, "WaitForSingleObject", wt.DWORD, wt.HANDLE, wt.DWORD)
image_name = api(kernel, "QueryFullProcessImageNameW", wt.BOOL, wt.HANDLE, wt.DWORD,
                 wt.LPWSTR, ct.POINTER(wt.DWORD))


def props(name, guid):
    raw = ct.create_string_buffer(4096)
    p = Properties.from_buffer(raw)
    p.Wnode.BufferSize = len(raw)
    p.Wnode.Guid = Guid.from_buffer_copy(guid.bytes_le)
    p.Wnode.ClientContext = 1
    p.Wnode.Flags = 0x20000
    p.BufferSize, p.MinimumBuffers, p.MaximumBuffers, p.FlushTimer = 64, 8, 64, 1
    p.LogFileMode = SYSTEM_REALTIME
    p.EnableFlags = 0x4000
    p.LoggerNameOffset = ct.sizeof(Properties)
    encoded = (name + "\0").encode("utf-16-le")
    ct.memmove(ct.addressof(raw) + p.LoggerNameOffset, encoded, len(encoded))
    return raw, p


def check_room(room):
    room = room.resolve(strict=True)
    if room.parent != ASSETS.parent / "maps/EntryMap/script/.log" or not re.fullmatch("[0-9a-f]{32}", room.name):
        raise ValueError("Expected this project's supervised Y3 room")
    manifest = json.loads((room/"performance/seat_processes.json").read_text(encoding="utf-8"))
    seats = manifest["seats"]
    if (manifest["run"] != room.name or manifest["players"] != 4 or set(seats) != set("1234") or
            len({e["pid"] for e in seats.values()}) != 4 or any(e["image"].lower() != "game_x64h.exe" for e in seats.values())):
        raise ValueError("Expected four different mapped Y3 renderers")
    return room, seats


def query_owned(name, guid, stop=False):
    raw, p = props(name, guid)
    result = control(0, name, raw, 0)
    if result == 4201:
        return "absent"
    checked(result)
    if bytes(p.Wnode.Guid.data) != guid.bytes_le or p.LogFileMode & SYSTEM_REALTIME != SYSTEM_REALTIME or p.LogFileNameOffset:
        raise ValueError("Unexpected session identity")
    if stop:
        checked(control(0, name, raw, 1))
    return "stopped" if stop else "active"


def guard(room, caller_pid, born):
    room, _ = check_room(room)
    folder = room / "performance/party-soak-vm"
    armed = json.loads((folder/"owner.json").read_text(encoding="utf-8"))
    if armed["pid"] != caller_pid or armed["created"] != born or armed["run"] != room.name:
        raise ValueError("Unexpected observer identity")
    name, guid = "MifaSoakVA-"+room.name, uuid.UUID(armed["session_guid"])
    handle = open_proc(0x1000 | 0x100000, False, caller_pid)
    try:
        if handle and creation_filetime(handle) == born:
            while time.perf_counter() < armed["deadline_qpc"]:
                if (folder/"guard-done").is_file() or wait(handle, 250) != 258:
                    break
        status = query_owned(name, guid, stop=True)
        (folder/"guard.json").write_text(json.dumps({"run":room.name, "own_session":status}), encoding="utf-8")
    finally:
        if handle:
            close(handle)


def run(room, boss_va=False):
    room, seats = check_room(room)
    perf = room / "performance"
    if (perf/"stop_present").exists() or (perf/"seat_exits.json").exists():
        raise ValueError("Room has already stopped")
    folder = perf / "party-soak-vm"
    folder.mkdir()
    name, guid = "MifaSoakVA-"+room.name, uuid.uuid4()
    raw, p = props(name, guid)
    handle, consumer = U64(), U64()
    origin = {e["pid"]:s for s,e in seats.items()}
    counts, post_exit, errors, reader_rc = Counter(), Counter(), [], []
    handles = {}
    with ExitStack() as stack:
        for seat, e in seats.items():
            h = open_proc(0x1000 | 0x100000, False, e["pid"])
            if not h:
                raise ct.WinError(ct.get_last_error())
            stack.callback(close, h)
            path = ct.create_unicode_buffer(32768)
            n = wt.DWORD(len(path))
            if (not image_name(h, 0, path, ct.byref(n)) or Path(path.value).name.lower() != e["image"].lower()
                    or creation_filetime(h) != e["process_start_filetime"] or wait(h,0) != 258):
                raise ValueError("Windows process identity no longer matches the manifest")
            handles[e["pid"]] = h
        src = stack.enter_context((folder/"vm.csv").open("x", encoding="utf-8", newline=""))
        writer = csv.writer(src)
        writer.writerow(("qpc_ticks","seat","pid","tid","op","size_B","flags"))
        subset=None
        camp_source=None
        launch=room/"supervised_gameplay_launch.json"
        if launch.is_file():
            started=json.loads(launch.read_text(encoding="utf-8-sig"))
            if started.get("run")!=room.name:
                raise ValueError("Supervised native argv receipt has a different room identity")
            if "lua_mifa_party_warm_sources@yes" in started.get("gameplay_options",[]):
                if "lua_mifa_party_soak@yes" not in started["gameplay_options"]:
                    raise ValueError("Camp source correlation requires a four-seat party soak")
                from party_camp_source import CampSource
                camp_source=CampSource(room,seats["1"])
        if boss_va:
            from party_boss_va import BossVaWindow
            subset=BossVaWindow(stack,room,seats["1"])
        @Callback
        def receive(record):
            if errors:
                return
            try:
                event = record.contents
                h = event.header
                if h.pid not in origin or bytes(h.provider) != PAGE:
                    return
                op = h.descriptor_other[3]
                if op not in (98,99) or event.length < 24:
                    return
                if ct.c_uint32.from_address(event.payload+16).value != h.pid:
                    return
                # Discard final buffered events once the exact bound process has exited.
                if wait(handles[h.pid],0) != 258:
                    if camp_source and h.pid==seats["1"]["pid"]:
                        camp_source.omitted_after_exit(h.qpc)
                    post_exit[origin[h.pid]] += 1
                    return
                extent = ct.c_uint64.from_address(event.payload+8).value
                flags = ct.c_uint32.from_address(event.payload+20).value
                if camp_source and h.pid==seats["1"]["pid"]:
                    camp_source.event(h.qpc,h.tid,op,ct.c_uint64.from_address(event.payload).value,extent,flags)
                if subset and subset.accepts(h.qpc,h.pid,hz.value):
                    subset.record(h.qpc,h.pid,h.tid,op,flags,extent,ct.c_uint64.from_address(event.payload).value)
                writer.writerow((h.qpc,origin[h.pid],h.pid,h.tid,op,extent,flags))
                counts[origin[h.pid]] += 1
                if sum(counts.values()) % 128 == 0:
                    src.flush()
            except Exception as exc:
                errors.append(str(exc))

        logfile = Logfile(logger=name, mode=0x10001100, callback=receive)
        hz = ct.c_longlong()
        if not kernel.QueryPerformanceFrequency(ct.byref(hz)) or hz.value <= 0:
            raise ct.WinError(ct.get_last_error())
        me = open_proc(0x1000, False, os.getpid())
        if not me:
            raise ct.WinError(ct.get_last_error())
        stack.callback(close, me)
        born = creation_filetime(me)
        start = time.perf_counter()
        deadline = start + 4000
        owner = {"run":room.name, "pid":os.getpid(), "created":born, "session_guid":str(guid), "deadline_qpc":deadline+10}
        (folder/"owner.json").write_text(json.dumps(owner), encoding="utf-8")
        watcher = subprocess.Popen([sys.executable,"-I","-B",__file__,str(room),"--guard",str(os.getpid()),str(born)],
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        active = False
        reader = None
        exit_seen = {}
        try:
            checked(start_trace(ct.byref(handle), name, raw))
            active = True
            consumer = U64(open_trace(ct.byref(logfile)))
            if consumer.value == 2**64-1:
                raise ct.WinError(ct.get_last_error())
            reader = threading.Thread(target=lambda:reader_rc.append(process(ct.byref(consumer),1,None,None)),daemon=True)
            reader.start()
            (folder/"armed.json").write_text(json.dumps(dict(run=room.name,pids=origin,frequency_hz=hz.value,
                armed_qpc=time.perf_counter(),scope="Same origin and owner PID from verified game seats; no addresses or stacks retained")),
                encoding="utf-8")
            while time.perf_counter() < deadline and not (perf/"stop_present").exists() and reader.is_alive():
                if errors or watcher.poll() is not None:
                    raise RuntimeError("VA consumer or owned-session watchdog failed: "+str(errors))
                for pid,h in handles.items():
                    if pid not in exit_seen and wait(h,0)==0:
                        exit_seen[pid] = int(time.perf_counter()*hz.value)
                if len(exit_seen)==4:
                    break
                if camp_source:
                    cycle=camp_source.cycle
                    try:
                        camp_source.poll(hz.value)
                    except Exception as exc:
                        camp_source.errors.append(dict(cycle=cycle,error=type(exc).__name__))
                        camp_source.cycle=max(camp_source.cycle,cycle+1)
                # Only the consumer thread writes. Flush there or after joining.
                time.sleep(.2)
        finally:
            if active:
                checked(control(handle,None,raw,1))
            if reader:
                reader.join(10)
            if consumer.value not in (0,2**64-1):
                close_trace(consumer)
            (folder/"guard-done").touch()
            watcher.wait(10)
        src.flush()
        receipt = dict(run=room.name,pids=origin,frequency_hz=hz.value,start_qpc=start,stop_qpc=time.perf_counter(),
                       rows=counts,after_exit_omitted=post_exit,events_lost=p.EventsLost,realtime_buffers_lost=p.RealTimeBuffersLost,
                       consumer_events_lost=logfile.lost,read_status=reader_rc,errors=errors,guard_exit=watcher.returncode)
        (folder/"receipt.json").write_text(json.dumps(receipt,indent=2),encoding="utf-8")
        if camp_source:
            camp_source.finish(receipt)
        if errors or reader_rc != [0] or watcher.returncode or p.EventsLost or p.RealTimeBuffersLost or logfile.lost:
            raise RuntimeError("Incomplete VM event capture; inspect receipt.json")


if __name__=="__main__":
    if len(sys.argv) == 5 and sys.argv[2] == "--guard":
        guard(Path(sys.argv[1]), int(sys.argv[3]), int(sys.argv[4]))
    elif len(sys.argv)==3 and sys.argv[2]=="--boss-va":
        run(Path(sys.argv[1]),boss_va=True)
    elif len(sys.argv)==2:
        run(Path(sys.argv[1]))
    else:
        raise SystemExit("Expected a supervised room and optional --boss-va")

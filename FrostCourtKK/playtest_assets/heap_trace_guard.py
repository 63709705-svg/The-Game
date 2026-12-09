"""Stop an owned short heap trace if the supervising process exits or reaches its deadline."""
import argparse
import ctypes as ct
from ctypes import wintypes as wt
import json
import math
import os
from pathlib import Path
import re
import time

from frame_dxgi import Properties
from performance_memory import creation_filetime
from y3_test_job import (api, checked, close_handle, kernel, open_process, wait_handle,
                         PROCESS_QUERY_LIMITED_INFORMATION, SYNCHRONIZE, WAIT_TIMEOUT)


class ModuleEntry(ct.Structure):
    _fields_ = [(name, wt.DWORD) for name in ("dwSize", "module", "pid", "global_uses", "process_uses")] + [
        ("base", ct.c_void_p), ("size", wt.DWORD), ("hModule", wt.HMODULE),
        ("name", ct.c_wchar * 256), ("path", ct.c_wchar * 260)]


snapshot = api(kernel, "CreateToolhelp32Snapshot", wt.HANDLE, wt.DWORD, wt.DWORD)
module_first = api(kernel, "Module32FirstW", wt.BOOL, wt.HANDLE, ct.POINTER(ModuleEntry))
module_next = api(kernel, "Module32NextW", wt.BOOL, wt.HANDLE, ct.POINTER(ModuleEntry))
control_trace = api(ct.WinDLL("advapi32", use_last_error=True), "ControlTraceW",
                    wt.ULONG, ct.c_ulonglong, wt.LPCWSTR, ct.c_void_p, wt.ULONG)
LOG_ROOT = Path(__file__).resolve().parents[1] / "maps/EntryMap/script/.log"
NOT_FOUND = 4201  # ERROR_WMI_INSTANCE_NOT_FOUND


def modules(pid):
    """Take a read-only Toolhelp snapshot for one process. Addresses and sizes are integers."""
    if not 0 < pid <= 0xffffffff:
        raise ValueError("Expected a single nonzero PID")
    for _ in range(6):
        handle = snapshot(0x08 | 0x10, pid)  # TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32
        if handle != ct.c_void_p(-1).value:
            break
        error = ct.get_last_error()
        if error != 24:  # ERROR_BAD_LENGTH while the loader changes its module list
            raise ct.WinError(error)
        time.sleep(.01)
    else:
        raise ct.WinError(24)
    try:
        entry = ModuleEntry(dwSize=ct.sizeof(ModuleEntry))
        result = []
        ok = module_first(handle, ct.byref(entry))
        while ok:
            if entry.pid != pid:
                raise ValueError("Module snapshot returned an unexpected PID")
            result.append(dict(name=entry.name, path=entry.path, base=entry.base, size=entry.size))
            ok = module_next(handle, ct.byref(entry))
        if ct.get_last_error() != 18:  # ERROR_NO_MORE_FILES
            raise ct.WinError(ct.get_last_error())
        return result
    finally:
        close_handle(handle)


def process_filetime(pid):
    handle = checked(open_process(PROCESS_QUERY_LIMITED_INFORMATION, False, pid))
    try:
        return creation_filetime(handle)
    finally:
        close_handle(handle)


def scope(folder, session):
    if not folder.is_absolute():
        raise ValueError("An absolute performance directory is required")
    folder = folder.resolve(strict=True)
    run = folder.parent.name
    if (not folder.is_dir() or folder.name != "performance" or folder.parent.parent != LOG_ROOT.resolve()
            or not re.fullmatch("[0-9a-f]{32}", run)
            or not re.fullmatch("MifaHeap_" + run + "_[0-9a-f]{8}", session)):
        raise ValueError("Session or path is outside this playtest")
    etl = folder / "solo-heap.etl"
    if etl.resolve() != etl:
        raise ValueError("Redirected trace output")
    return folder, run, etl


def text_at(buffer, offset):
    if not ct.sizeof(Properties) <= offset < len(buffer) or offset % 2:
        raise ValueError("Invalid string offset in trace properties")
    raw = buffer.raw[offset:]
    text = raw.decode("utf-16-le", errors="strict")
    value, sep, _ = text.partition("\0")
    if not sep:
        raise ValueError("Truncated trace properties")
    return value


def normalized_etl(name):
    for prefix in ("\\\\?\\", "\\??\\"):
        if name.startswith(prefix):
            name = name[len(prefix):]
            if name.startswith("UNC\\"):
                name = "\\\\" + name[4:]
            break
    path = Path(name)
    return path.resolve() if path.is_absolute() else None


def checked_stop(session, etl):
    # ETW documents 1024 wide characters each for the returned session and file names.
    prop_size = ct.sizeof(Properties)
    span = 1025 * ct.sizeof(wt.WCHAR)
    block = ct.create_string_buffer(prop_size + span * 2)
    prop = Properties.from_buffer(block)
    prop.Wnode.BufferSize = len(block)
    prop.Wnode.Flags = 0x20000
    prop.LoggerNameOffset, prop.LogFileNameOffset = prop_size, prop_size + span
    status = control_trace(0, session, block, 0)  # EVENT_TRACE_CONTROL_QUERY
    if status == NOT_FOUND:
        return False
    if status:
        raise ct.WinError(status)
    actual_name = text_at(block, prop.LoggerNameOffset)
    actual_file = normalized_etl(text_at(block, prop.LogFileNameOffset))
    if actual_name != session or actual_file != etl:
        raise RuntimeError("Refusing to stop a session with a different name or ETL path")
    status = control_trace(0, session, block, 1)  # EVENT_TRACE_CONTROL_STOP
    if status not in (0, NOT_FOUND, 234):  # ERROR_MORE_DATA on STOP still stops it
        raise ct.WinError(status)
    return True


def closed(marker, run, session):
    try:
        receipt = json.loads(marker.read_text(encoding="utf-8-sig"))
        return isinstance(receipt, dict) and receipt.get("run") == run and receipt.get("session") == session
    except (FileNotFoundError, ValueError):
        return False


def guard(folder, session, caller_pid, caller_filetime, deadline_qpc):
    folder, run, etl = scope(folder, session)
    now = time.perf_counter()
    if not math.isfinite(deadline_qpc) or deadline_qpc > now + 25 or caller_filetime <= 0:
        raise ValueError("Invalid identity or QPC deadline")
    handle = open_process(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, caller_pid)
    if not handle and ct.get_last_error() != 87:  # invalid PID when caller has already exited
        raise ct.WinError(ct.get_last_error())
    try:
        if handle and creation_filetime(handle) == caller_filetime and now < deadline_qpc:
            marker = folder / "solo-heap-closed.json"
            ready = folder / "solo-heap-guard-ready.json"
            payload = dict(run=run, session=session, caller_pid=caller_pid, caller_filetime=caller_filetime,
                           guard_pid=os.getpid(), deadline_qpc=deadline_qpc)
            temporary = ready.with_suffix("." + str(os.getpid()) + ".tmp")
            with temporary.open("x", encoding="utf-8") as out:
                json.dump(payload, out)
            os.replace(temporary, ready)
            while time.perf_counter() < deadline_qpc and not closed(marker, run, session):
                remaining = max(0.0, deadline_qpc - time.perf_counter())
                status = wait_handle(handle, min(50, int(remaining*1000)))
                if status == 0:
                    break
                if status != WAIT_TIMEOUT:
                    raise ct.WinError(ct.get_last_error())
    finally:
        if handle:
            close_handle(handle)
        if not checked_stop(session, etl):
            # The caller can die while StartHeapTrace is still registering the session.
            time.sleep(.3)
            checked_stop(session, etl)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--caller-pid", type=int, required=True)
    parser.add_argument("--caller-filetime", type=int, required=True)
    parser.add_argument("--deadline-qpc", type=float, required=True)
    args = parser.parse_args()
    guard(args.folder, args.session, args.caller_pid, args.caller_filetime, args.deadline_qpc)

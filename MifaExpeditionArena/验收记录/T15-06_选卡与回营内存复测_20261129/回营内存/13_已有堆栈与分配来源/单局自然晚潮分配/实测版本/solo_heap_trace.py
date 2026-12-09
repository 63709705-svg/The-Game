"""Bounded Windows heap ETW for the owned Y3 unit-model test client."""
import ctypes as ct
from ctypes import wintypes as wt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

from frame_dxgi import Guid, Properties
from performance_memory import creation_filetime
from fault_exit import image_name
from heap_trace_guard import checked_stop, modules, process_filetime


class StackEvent(ct.Structure):
    _fields_ = [("guid", Guid), ("opcode", wt.BYTE), ("reserved", wt.BYTE * 7)]


def atomic_json(path, value):
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(value, indent=2), encoding="utf-8")
    pending.replace(path)


COMPRESSED_MODE = 0x04000000  # EVENT_TRACE_COMPRESSED_MODE, Windows SDK evntrace.h


def properties(name, target, compressed=False):
    # The trace-control DLL may append its PID and stack filter extensions.
    buffer = ct.create_string_buffer(16384)
    prop = Properties.from_buffer(buffer)
    prop.Wnode.BufferSize, prop.Wnode.ClientContext, prop.Wnode.Flags = len(buffer), 1, 0x20000
    prop.BufferSize, prop.MinimumBuffers, prop.MaximumBuffers = 128, 16, 48
    prop.LogFileMode = 1 | (COMPRESSED_MODE if compressed else 0)
    prop.MaximumFileSize, prop.FlushTimer = 128, 1
    prop.LoggerNameOffset = ct.sizeof(Properties)
    prop.LogFileNameOffset = prop.LoggerNameOffset + 512
    for value, offset, available in ((name, prop.LoggerNameOffset, 512), (str(target), prop.LogFileNameOffset, 8192)):
        encoded = (value + "\x00").encode("utf-16le")
        if len(encoded) > available:
            raise ValueError("Heap trace session name or evidence path too long")
        ct.memmove(ct.addressof(buffer) + offset, encoded, len(encoded))
    return buffer, prop


class BoundHeap:
    def __init__(self, job, performance, exe, compressed=False, commit_stacks=False):
        self.folder = performance.folder.resolve()
        self.run = self.folder.parent.name
        self.target = self.folder / "solo-heap.etl"
        self.file = self.folder / "solo-heap.json"
        self.job, self.performance, self.exe = job, performance, exe.resolve()
        self.session = "MifaHeap_" + self.run + "_" + uuid.uuid4().hex[:8]
        self.guard = None
        self.handle = ct.c_ulonglong()
        self.armed = False
        self.active = False
        self.compressed = compressed
        self.vision_regions = False
        self.deadline = 0.0
        self.meta = {"run": self.run, "pid": job.root_pid, "session": self.session,
                     "creation_filetime": creation_filetime(performance.handle),
                     "etl_mode": "compressed_sequential" if compressed else "sequential",
                     "limit_bytes": 128 * 1024**2, "watchdog_limit_s": 25,
                     "selected": "round 1 block 2 direct unit model probe",
                     "stack_opcodes": [33, 34, 37, 42] if commit_stacks else [33, 34],
                     "start_result": None, "stop_result": None,
                     "events_lost": None, "log_buffers_lost": None, "status": "waiting_for_block"}
        frequency = ct.c_longlong()
        if not ct.windll.kernel32.QueryPerformanceFrequency(ct.byref(frequency)):
            raise ct.WinError()
        self.meta["qpc_frequency_hz"] = frequency.value
        self.verify_target()

    def verify_target(self):
        handle = self.performance.handle
        path = ct.create_unicode_buffer(32768)
        length = wt.DWORD(len(path))
        if not self.job.owns_process(handle) or not image_name(handle, 0, path, ct.byref(length)):
            raise RuntimeError("Heap trace target is not an owned live process")
        if (not re.fullmatch("[0-9a-f]{32}", self.run) or self.folder.name != "performance"
                or self.performance.pid != self.job.root_pid or self.exe.name.lower() != "game_x64h.exe"
                or Path(path.value).resolve() != self.exe or creation_filetime(handle) != self.meta["creation_filetime"]):
            raise ValueError("Heap trace PID, image or creation time did not match the supervised game")

    def __enter__(self):
        if any((self.folder / name).exists() for name in
               ("solo-heap.etl", "solo-heap.json", "solo-heap-closed.json", "solo-heap-guard-ready.json")):
            raise FileExistsError("Heap evidence already exists for this run")
        atomic_json(self.file, self.meta)
        return self

    def marker(self, line):
        if b" event=HEAP_VISION_MODE scope=block2 region_correlation=1 " in line:
            self.vision_regions = b"client=1 round=1 " in line and b"run=" + self.run.encode() in line
        if self.vision_regions and b" event=MEMDIAG_POINT stage=resource_" in line and b" block=2 sink=direct " in line:
            match = re.search(rb"stage=resource_(before|after) .+ counter_ns=(\d+)", line)
            if match and b"run=" + self.run.encode() in line:
                self.snapshot_unit_regions(match.group(1).decode(), int(match.group(2)) / 1e9)
        if self.vision_regions and b" event=MEMDIAG_POINT_END stage=resource_after " in line and b" block=2 sink=direct " in line:
            match = re.search(rb" counter_ns=(\d+)", line)
            if match and b"run=" + self.run.encode() in line:
                self.snapshot_unit_regions("stable_end", int(match.group(1)) / 1e9)
        if self.armed or b" event=MEMDIAG_POINT stage=resource_before " not in line or b" block=2 sink=direct " not in line:
            return
        values = dict(re.findall(rb"(\w+)=([^\s]+)", line.split(b"[MIFA] ", 1)[-1]))
        if (values.get(b"run") != self.run.encode() or values.get(b"client") != b"1"
                or values.get(b"round") != b"1" or values.get(b"family") != b"units"):
            return
        self.armed = True
        self.meta["native_before_qpc_s"] = int(values[b"counter_ns"]) / 1e9
        try:
            self.start()
        except Exception as error:
            self.meta["error"] = str(error)
            self.meta["status"] = "start_failed"
            self.finish("start_error")
            print("Bounded heap trial:", self.meta["status"], self.meta["error"], flush=True)

    def snapshot_unit_regions(self, stage, native_qpc, prefix="vision-regions-"):
        from camp_region_sidecar import snapshot, SystemInfo, system_info
        path = self.folder / (prefix + stage + ".json")
        if path.exists():
            raise FileExistsError(path)
        row = dict(run=self.run, pid=self.job.root_pid, creation_filetime=self.meta["creation_filetime"],
                   stage=stage, native_qpc=native_qpc)
        try:
            self.verify_target()
            config = SystemInfo()
            system_info(ct.byref(config))
            # The trace already contains this PID's heap pointers. A run-local digest lets the offline reader
            # compare only reservation identity and capacity, without recording raw reservation bases.
            def token(base):
                return hashlib.blake2s(base.to_bytes(8, "little"), key=bytes.fromhex(self.run), digest_size=12).hexdigest()
            capacities = (16580608, 33554432, 1048576) if 37 in self.meta["stack_opcodes"] else ()
            result = snapshot(self.job.root_process_handle, config, token, committed_ranges_for=capacities)
            row.update(result, allocation_granularity=int(config.allocation_granularity), status="sampled")
        except (OSError, RuntimeError, ValueError) as error:
            row.update(status="unavailable", reason=str(error))
        atomic_json(path, row)

    def start(self):
        self.verify_target()
        self.meta["modules_before"] = modules(self.job.root_pid)
        lib = ct.WinDLL(str(Path(os.environ["SystemRoot"]) / "System32/DiagSvcs/KernelTraceControl.dll"),
                        use_last_error=True)
        start = lib.StartHeapTrace
        start.argtypes = [ct.POINTER(ct.c_ulonglong), ct.c_void_p, wt.LPCWSTR, ct.POINTER(wt.ULONG),
                          wt.ULONG, ct.POINTER(StackEvent), wt.ULONG]
        start.restype = wt.ULONG
        self.control = ct.WinDLL("advapi32", use_last_error=True).ControlTraceW
        self.control.argtypes = [ct.c_ulonglong, wt.LPCWSTR, ct.c_void_p, wt.ULONG]
        self.control.restype = wt.ULONG
        self.buffer, self.prop = properties(self.session, self.target, self.compressed)
        provider = Guid.from_buffer_copy(uuid.UUID("222962ab-6180-4b88-a825-346b75f2a24a").bytes_le)
        opcodes = self.meta["stack_opcodes"]
        events = (StackEvent * len(opcodes))()
        for event, opcode in zip(events, opcodes):
            event.guid, event.opcode = provider, opcode
        # Refuse to borrow an existing session. The guard verifies the ETL path independently.
        query_buffer, _ = properties(self.session, self.target)
        result = self.control(0, self.session, query_buffer, 0)
        if result != 4201:  # ERROR_WMI_INSTANCE_NOT_FOUND
            raise OSError(result, f"ETW session preflight returned {result}")
        self.deadline = time.perf_counter() + 25
        with (self.folder / "solo-heap-guard.log").open("xb") as guard_log:
            self.guard = subprocess.Popen([sys.executable, "-I", "-B", str(Path(__file__).with_name("heap_trace_guard.py")),
                "--folder", str(self.folder), "--session", self.session, "--caller-pid", str(os.getpid()),
                "--caller-filetime", str(process_filetime(os.getpid())), "--deadline-qpc", str(self.deadline)],
                stdout=guard_log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        ready = self.folder / "solo-heap-guard-ready.json"
        until = time.perf_counter() + 2
        while not ready.exists() and self.guard.poll() is None and time.perf_counter() < until:
            time.sleep(.015)
        if not ready.exists() or self.guard.poll() is not None or json.loads(ready.read_text(encoding="utf-8")).get("session") != self.session:
            raise RuntimeError("Independent ETW stop guard did not arm")
        pid = wt.ULONG(self.job.root_pid)
        self.meta["start_qpc_s"] = time.perf_counter()
        result = start(ct.byref(self.handle), self.buffer, self.session, ct.byref(pid), 1, events, len(events))
        self.meta["start_result"] = result
        if result:
            raise ct.WinError(result)
        self.active = True
        self.meta["enabled_qpc_s"] = time.perf_counter()
        active_buffer, active_props = properties(self.session, self.target)
        query = self.control(self.handle, None, active_buffer, 0)
        self.meta.update(query_result=query, active_logfile_mode=active_props.LogFileMode,
                         active_file_limit_mib=active_props.MaximumFileSize)
        if query or active_props.MaximumFileSize != 128 or not active_props.LogFileMode & 1:
            raise RuntimeError("Could not confirm the requested bounded sequential ETW session")
        if self.compressed and not active_props.LogFileMode & COMPRESSED_MODE:
            raise RuntimeError("ETW did not enable native buffer compression on this heap session")
        self.meta["status"] = "recording"
        atomic_json(self.file, self.meta)

    def poll(self):
        if not self.active:
            if self.guard and self.guard.poll() is not None:
                self.finish("guard_complete")
            return
        now = time.perf_counter()
        size = self.target.stat().st_size if self.target.exists() else 0
        if now >= min(self.meta["start_qpc_s"] + 22, self.deadline - 1) or size >= 120 * 1024**2 or self.guard.poll() is not None:
            reason = "size_guard" if size >= 120 * 1024**2 else "watchdog_exit" if self.guard.poll() is not None else "time"
            self.finish(reason)

    def finish(self, reason, wait_for_guard=False):
        if self.active:
            self.active = False
            self.meta["stop_requested_qpc_s"] = time.perf_counter()
            result = self.control(self.handle, None, self.buffer, 1)
            self.meta.update(stop_result=result, stop_qpc_s=time.perf_counter(), stop_reason=reason,
                             events_lost=self.prop.EventsLost if result == 0 else None,
                             log_buffers_lost=self.prop.LogBuffersLost if result == 0 else None,
                             buffers_written=self.prop.BuffersWritten if result == 0 else None,
                             status="stopped" if result == 0 else "stop_error_or_session_ended")
            if result:
                lookup, _ = properties(self.session, self.target)
                self.meta["post_stop_query"] = self.control(0, self.session, lookup, 0)
            try:
                self.meta["modules_after"] = modules(self.job.root_pid)
            except OSError as error:
                self.meta["module_snapshot_error"] = str(error)
        if self.guard:
            # On an unexpected ControlTrace error leave the independent, path-checked guard armed.
            if (self.meta["start_result"] != 0 or self.meta["stop_result"] in (0, 4201)
                    or self.meta.get("post_stop_query") == 4201):
                atomic_json(self.folder / "solo-heap-closed.json", {"run": self.run, "session": self.session})
            if wait_for_guard:
                try:
                    self.guard.wait(timeout=max(2, self.deadline - time.perf_counter() + 2))
                except subprocess.TimeoutExpired:
                    try:
                        self.meta["guard_timeout_stopped_session"] = checked_stop(self.session, self.target)
                    finally:
                        self.guard.terminate()
                        self.guard.wait(timeout=3)
            if self.guard.poll() is not None:
                self.meta["guard_exit_code"] = self.guard.returncode
                self.guard = None
        self.meta["etl_bytes"] = self.target.stat().st_size if self.target.exists() else 0
        atomic_json(self.file, self.meta)

    def __exit__(self, exc_type, exc, tb):
        if self.active or self.guard or not self.armed:
            self.finish("supervisor_exit", wait_for_guard=True)

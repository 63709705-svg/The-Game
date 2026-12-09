"""Sample the supervised Y3 process and timestamp flushed gameplay markers on the host clock."""
import csv
import ctypes as ct
from ctypes import wintypes as wt
from contextlib import ExitStack
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

from y3_test_job import (api, checked, close_handle, enum_windows, kernel, open_process,
                         PROCESS_QUERY_LIMITED_INFORMATION, user, WINDOW_CALLBACK, window_pid)


class MemoryCounters(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("page_faults", wt.DWORD)] + [
        (name, ct.c_size_t) for name in ("peak_working_set", "working_set", "peak_paged",
                                        "paged", "peak_nonpaged", "nonpaged", "pagefile",
                                        "peak_pagefile", "private_bytes")]


read_memory = api(kernel, "K32GetProcessMemoryInfo", wt.BOOL, wt.HANDLE,
                  ct.POINTER(MemoryCounters), wt.DWORD)
foreground_window = api(user, "GetForegroundWindow", wt.HWND)
is_visible = api(user, "IsWindowVisible", wt.BOOL, wt.HWND)
is_minimized = api(user, "IsIconic", wt.BOOL, wt.HWND)
get_rect = api(user, "GetClientRect", wt.BOOL, wt.HWND, ct.POINTER(wt.RECT))
set_dpi = api(user, "SetThreadDpiAwarenessContext", wt.HANDLE, wt.HANDLE)
process_times = api(kernel, "GetProcessTimes", wt.BOOL, wt.HANDLE, *([ct.POINTER(wt.FILETIME)] * 4))
exit_code = api(kernel, "GetExitCodeProcess", wt.BOOL, wt.HANDLE, ct.POINTER(wt.DWORD))


def creation_filetime(handle):
    created, exited, system, user_time = (wt.FILETIME() for _ in range(4))
    checked(process_times(handle, ct.byref(created), ct.byref(exited), ct.byref(system), ct.byref(user_time)))
    return (created.dwHighDateTime << 32) | created.dwLowDateTime


class PerformanceTrace:
    """Timestamp both logs and OS samples with the same wall/QPC clocks."""

    def __init__(self, pid, folder, present=False, attribution=False, max_present_seconds=2450, solo_dxgi=False):
        self.pid = pid
        self.folder = folder
        self.folder.mkdir()
        self.handle = checked(open_process(PROCESS_QUERY_LIMITED_INFORMATION, False, pid))
        self.files = []
        self.next_sample = 0
        self.solo_dxgi = None
        self.present = None
        self.attribution = None
        self.region_observer = None
        self.region_error_file = "listener_region_unavailable.json"
        self.present_started = time.perf_counter()
        try:
            self.memory = self._csv("process.csv", ["unix_s","qpc_s","pid","working_set_B","private_B",
                                                    "peak_working_set_B","client_w","client_h","foreground","minimized","window_observed"])
            self.markers = self._csv("markers.csv", ["unix_s","qpc_s","log_stamp","event","tick"])
            if present or attribution:
                from collect_present import SDK, process_name
                image_name = process_name(pid)
                if (present and not SDK.is_file()) or (image_name or "").lower() != "game_x64h.exe":
                    raise RuntimeError(f"Missing FrameView SDK or PID {pid} is not Game_x64h.exe")
                identity = {"run": self.folder.parent.name, "pid": pid, "image": image_name,
                            "creation_filetime": creation_filetime(self.handle), "source":"supervised Y3 process handle",
                            "observed_utc":datetime.now(timezone.utc).isoformat(), "observed_qpc_s":time.perf_counter()}
                (self.folder / "target.json").write_text(json.dumps(identity, indent=2), encoding="utf-8")
            if attribution:
                from memory_attribution import Attribution
                self.attribution = Attribution(pid, identity, self.folder)
            if present:
                self.present_dir = self.folder / "frames"
                self.present_dir.mkdir()
                diagnostic = (self.present_dir / "collector.log").open("x", encoding="utf-8")
                self.files.append(diagnostic)
                self.present = subprocess.Popen(
                    [sys.executable, "-B", str(Path(__file__).with_name("collect_present.py")),
                     "--pid", str(pid), "--seconds", str(max_present_seconds), "--output", str(self.present_dir)],
                    stdout=diagnostic, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
            if solo_dxgi:
                diagnostic=(self.present_dir/"solo-dxgi.log").open("w",encoding="utf-8")
                self.files.append(diagnostic)
                self.solo_dxgi=subprocess.Popen(
                    [sys.executable, "-B", str(Path(__file__).with_name("frame_dxgi.py")), str(self.folder.parent),
                     "--single-lifecycle", "--seconds", "170"], stdout=diagnostic, stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW)
        except BaseException:
            self.close()
            raise

    def _csv(self, name, headings):
        f = (self.folder / name).open("x", encoding="utf-8", newline="")
        self.files.append(f)
        writer = csv.writer(f)
        writer.writerow(headings)
        return writer

    def region_unavailable(self, error):
        self.region_observer = None
        note = {"qpc_s": time.perf_counter(), "reason": str(error)}
        try:
            (self.folder / self.region_error_file).write_text(json.dumps(note), encoding="utf-8")
        except OSError:
            print("Optional region metadata unavailable:", note, flush=True)

    def marker(self, line):
        # Input is already scoped to this run's fresh log folder.
        if self.region_observer is not None:
            try:
                self.region_observer.marker(line)
            except Exception as exc:
                self.region_unavailable(exc)
        if self.attribution is not None and b" event=MEMDIAG_POINT " in line:
            self.attribution.sample(line)
            return
        for name in (b"PACE_RUN", b"BOSS_SPAWN", b"BOSS_DEATH", b"ART_TEST_END",
                     b"SOAK30_BEGIN", b"SOAK30_FINISH"):
            if b"event=" + name + b" " in line:
                tick = line.split(b" tick=", 1)[1].split(None, 1)[0].decode("ascii")
                self.markers.writerow([time.time(), time.perf_counter(), line[1:line.index(b"]")].decode("ascii"),
                                       name.decode("ascii"), tick])
                self.files[1].flush()
                if name == b"SOAK30_FINISH":
                    self.next_sample = 0
                    self.sample()
                return

    def sample(self):
        now = time.perf_counter()
        if now < self.next_sample:
            return
        self.next_sample = now + (.35 if self.attribution is not None else .9)
        if self.present is not None:
            if self.present.poll() is not None:
                raise RuntimeError(f"FrameView collector exited early ({self.present.returncode}); see {self.present_dir}")
            if now - self.present_started >= 60:
                status_path = self.present_dir / "frame_capture.json"
                status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
                freq = status.get("clock_start", {}).get("frequency_hz", 1)
                if not status.get("last_event_qpc") or now - status["last_event_qpc"] / freq > 45:
                    raise RuntimeError(f"No recent FrameView Present for PID {self.pid}; see {self.present_dir}")
        info = MemoryCounters()
        info.size = ct.sizeof(info)
        checked(read_memory(self.handle, ct.byref(info), ct.sizeof(info)))
        dimensions = []
        old_dpi = set_dpi(-4)  # Per-monitor-aware physical client pixels.
        @WINDOW_CALLBACK
        def scan(hwnd, _):
            owner = wt.DWORD()
            window_pid(hwnd, ct.byref(owner))
            if owner.value == self.pid and is_visible(hwnd):
                rect = wt.RECT()
                if get_rect(hwnd, ct.byref(rect)):
                    dimensions.append((rect.right * rect.bottom, rect.right, rect.bottom, int(bool(is_minimized(hwnd)))))
            return True
        try:
            enumerated = bool(enum_windows(scan, 0))
        finally:
            if old_dpi:
                set_dpi(old_dpi)
        _, width, height, minimized = max(dimensions, default=(0,0,0,0))
        owner = wt.DWORD()
        window_pid(foreground_window(), ct.byref(owner))
        observed = bool(enumerated and width and height)
        self.memory.writerow([time.time(), now, self.pid, info.working_set, info.private_bytes,
                              info.peak_working_set, width, height, int(owner.value == self.pid),
                              minimized, int(observed)])
        self.files[0].flush()

    def close(self):
        try:
            if self.present is not None:
                (self.present_dir / "stop_present").touch()
                try:
                    self.present.wait(timeout=45)
                except subprocess.TimeoutExpired:
                    self.present.kill()
                    self.present.wait()
                    raise RuntimeError(f"FrameView collector did not flush; see {self.present_dir}")
                if self.present.returncode:
                    raise RuntimeError(f"FrameView collector failed ({self.present.returncode}); see {self.present_dir}")
        finally:
            if self.solo_dxgi is not None:
                (self.present_dir / "stop_present").touch()
                self.solo_dxgi.wait(timeout=20)
                if self.solo_dxgi.returncode:
                    print("Single-client DXGI capture failed", self.solo_dxgi.returncode, flush=True)
            if self.attribution is not None:
                self.attribution.close()
            for f in self.files:
                f.close()
            close_handle(self.handle)


def sample_cleanup_memory(folder):
    """Optional higher-rate readback for the short camp transitions in a running soak."""
    from collect_present import process_name
    identity = json.loads((folder/"target.json").read_text(encoding="utf-8"))
    pid = int(identity["pid"])
    if identity["run"] != folder.parent.name or (process_name(pid) or "").lower() != "game_x64h.exe":
        raise ValueError("The running game does not match this test folder")
    handle = checked(open_process(PROCESS_QUERY_LIMITED_INFORMATION, False, pid))
    try:
        if creation_filetime(handle) != identity["creation_filetime"]:
            raise ValueError("PID was reused since the native logger was identified")
        log, = folder.parent.glob("lua_player01_*.log")
        with ExitStack() as files:
            native = files.enter_context(log.open("rb"))
            # Scanning before acquisition also prevents attaching to an already finished run.
            saw_begin = False
            capture_deadline = 2450
            for line in native:
                if b" event=SOAK30_BEGIN " in line:
                    saw_begin = True
                    if b" profile=full_expeditions " in line:
                        capture_deadline = 3850
                if b" event=SOAK30_FINISH " in line or b" event=SOAK30_END " in line:
                    raise ValueError("The native soak already finished")
            if not saw_begin:
                raise ValueError("No start marker for this soak")
            stream = files.enter_context((folder/"cleanup_memory.csv").open("x",encoding="utf-8",newline=""))
            writer = csv.writer(stream)
            writer.writerow(["qpc_s","unix_s","pid","creation_filetime","working_set_B","private_B"])
            started = time.perf_counter()
            receipt = {"run":identity["run"], "pid":pid, "creation_filetime":identity["creation_filetime"],
                       "start_utc":datetime.now(timezone.utc).isoformat(), "start_qpc_s":started, "target_period_s":.25}
            receipt_file = folder/"cleanup_memory_session.json"
            receipt_file.write_text(json.dumps(receipt,indent=2),encoding="utf-8")
            info, status = MemoryCounters(), wt.DWORD()
            info.size = ct.sizeof(info)
            while True:
                checked(exit_code(handle,ct.byref(status)))
                if status.value != 259:
                    reason = "observed_game_exit"
                    break
                now = time.perf_counter()
                checked(read_memory(handle,ct.byref(info),ct.sizeof(info)))
                writer.writerow([now,time.time(),pid,identity["creation_filetime"],info.working_set,info.private_bytes])
                stream.flush()
                if any(b" event=SOAK30_FINISH " in line or b" event=SOAK30_END " in line for line in native):
                    reason = "native_completion"
                    break
                if (folder/"frames"/"stop_present").exists() or now-started >= capture_deadline:
                    reason = "supervisor_stop_or_deadline"
                    break
                time.sleep(.25)
            receipt.update(stop_reason=reason, stop_qpc_s=time.perf_counter(), stop_utc=datetime.now(timezone.utc).isoformat())
            receipt_file.write_text(json.dumps(receipt,indent=2),encoding="utf-8")
    finally:
        close_handle(handle)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Read 4 Hz WS/private samples from an already identified soak game PID.")
    parser.add_argument("--cleanup-memory",required=True,type=Path,metavar="PERFORMANCE_DIR")
    sample_cleanup_memory(parser.parse_args().cleanup_memory)

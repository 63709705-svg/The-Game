"""Observe a native P1 exit against its original read-only Windows process handle."""
import ctypes as ct
from ctypes import wintypes as wt
import json
from pathlib import Path
import re
import time

from multiplayer_present import holders
from performance_memory import creation_filetime
from y3_test_job import (DWORD_P, PROCESS_QUERY_LIMITED_INFORMATION, SYNCHRONIZE, TestJob,
                         WAIT_TIMEOUT, api, belongs_to, checked, close_handle, kernel, open_process, wait_handle)


image_name = api(kernel, "QueryFullProcessImageNameW", wt.BOOL, wt.HANDLE, wt.DWORD, wt.LPWSTR, DWORD_P)
exit_code = api(kernel, "GetExitCodeProcess", wt.BOOL, wt.HANDLE, DWORD_P)
REASONS = {"ending_after_timeout": "native_end_after_choice_timeout", "ending_session": "native_game_end"}


class SessionExitObserver:
    def __init__(self, job, args):
        if not isinstance(job, TestJob) or not job._job:
            raise ValueError("The exit observer needs an active private test job.")
        self.job = job
        self.folder = Path(args.log_dir).resolve()
        self.suite = args.suite
        self.exe = Path(args.exe).resolve()
        if self.exe.name.lower() != "game_x64h.exe" or self.exe != job._exe:
            raise ValueError("The exit observer requires this run's exact game executable.")
        self.path = self.handle = self.pid = self.created = None
        self.stage = self.request_ns = self.call_ns = self.reason = None
        self.next_lookup = 0
        self.closed = False
        self.inspect_solo = getattr(args,"inspect_solo_exit",False)
        if self.inspect_solo and (self.suite != "faultsave" or args.players != 1):
            raise ValueError("Window exit inspection requires a single isolated faultsave client.")
        self.window = None
        self.check_owner = args.check_owner

    def owned_and_alive(self):
        self.check_owner()
        inside = wt.BOOL()
        checked(belongs_to(self.handle,self.job._job,ct.byref(inside)))
        return bool(inside.value) and wait_handle(self.handle,0) == WAIT_TIMEOUT

    def _bind(self):
        if self.handle or not self.path or time.monotonic() < self.next_lookup:
            return
        self.next_lookup = time.monotonic() + .5
        owners = [p for p in holders(self.path) if (p["image"] or "").lower() == "game_x64h.exe"]
        if not owners:
            return
        if len(owners) != 1:
            raise RuntimeError(f"{self.path.name} has multiple game renderers.")
        owner, = owners
        handle = checked(open_process(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, owner["pid"]))
        try:
            inside = wt.BOOL()
            checked(belongs_to(handle, self.job._job, ct.byref(inside)))
            created = creation_filetime(handle)
            path = ct.create_unicode_buffer(32768)
            length = wt.DWORD(len(path))
            checked(image_name(handle, 0, path, ct.byref(length)))
            if not inside.value or created <= 0 or created != owner["process_start_filetime"] or Path(path.value).resolve() != self.exe:
                raise RuntimeError(f"{self.path.name} disagrees with the job, executable or creation time.")
            self.pid, self.created, self.handle = owner["pid"], created, handle
            if self.inspect_solo:
                from solo_exit_window import SoloExitWindow
                self.window = SoloExitWindow(self.folder,self.pid,self.created,self.path.name)
                self.window.snapshot("bound")
        finally:
            if self.handle != handle:
                close_handle(handle)

    def observe(self, path, client, line):
        if self.closed or client != 1 or b"[MIFA] " not in line:
            return
        if not any(marker in line for marker in (b"event=READY ", b"event=FAULT_SESSION_REQUEST ", b"event=FAULT_EXIT_CALL ")):
            return
        fields = dict(re.findall(rb"(\w+)=([^\s]+)", line.split(b"[MIFA] ", 1)[1]))
        if fields.get(b"run") != self.folder.name.encode("ascii") or fields.get(b"client") != b"1":
            return
        path = Path(path).resolve()
        if path.parent != self.folder or not re.fullmatch(r"lua_player01_.+\.log", path.name):
            raise ValueError("The P1 exit marker came from a different log.")
        if self.path and path != self.path:
            raise ValueError("P1 changed its native log in the same run.")
        event = fields.get(b"event")
        if event == b"READY":
            self.path = path
            self._bind()
            return
        if event not in (b"FAULT_SESSION_REQUEST", b"FAULT_EXIT_CALL") or fields.get(b"api") != b"exit_game":
            return
        if not self.path or fields.get(b"seat") != b"1":
            raise ValueError("A P1 exit call must follow READY for the same native log.")
        stage = fields.get(b"stage", b"").decode("ascii")
        stamp = int(fields.get(b"counter_ns", b"0"))
        if stage not in REASONS or stamp <= 0 or stamp > time.perf_counter_ns():
            raise ValueError("Unexpected stage or host clock on a P1 exit marker.")
        if event == b"FAULT_SESSION_REQUEST":
            if self.request_ns is not None and (stamp, stage) != (self.request_ns, self.stage):
                raise ValueError("Conflicting P1 exit requests.")
            self.stage, self.request_ns = stage, stamp
            if self.window and not self.window.proof.get("request_qpc_s"):
                self.window.proof["request_qpc_s"] = stamp/1e9
                self.window.snapshot("camp")
        else:
            if stage != self.stage or stamp <= self.request_ns or self.call_ns not in (None, stamp):
                raise ValueError("P1 exit call disagrees with its earlier request.")
            self.call_ns = stamp

    def poll(self):
        """Call before supervisor cleanup. Repeated successful polls return the same reason."""
        if self.closed or self.reason:
            return self.reason
        self._bind()
        if not self.handle or self.call_ns is None:
            return None
        state = wait_handle(self.handle, 0)
        if state == WAIT_TIMEOUT:
            if self.window:
                self.window.inspect(self.call_ns/1e9,self.owned_and_alive)
            return None
        if state != 0:
            raise ct.WinError(ct.get_last_error())
        code = wt.DWORD()
        checked(exit_code(self.handle, ct.byref(code)))
        if code.value != 0:
            raise RuntimeError(f"P1 requested a native exit but returned Windows exit code {code.value}.")
        observed = time.perf_counter()
        receipt = {"run": self.folder.name, "suite": self.suite, "seat": 1, "pid": self.pid,
                   "creation_filetime": self.created, "exit_code": code.value, "stage": self.stage,
                   "request_qpc_s": self.request_ns / 1e9, "call_qpc_s": self.call_ns / 1e9,
                   "observed_exit_qpc_s": observed, "log_file": self.path.name,
                   "method": self.window.method() if self.window else "native_exit_observed_before_cleanup"}
        if self.window:
            self.window.proof["observed_exit_qpc_s"] = observed
            self.window.proof["exit_code"] = code.value
            self.window.proof["method"] = receipt["method"]
            self.window.save()
        with (self.folder / "session-exit.json").open("x", encoding="utf-8") as out:
            json.dump(receipt, out, indent=2)
        self.reason = {"verified_window_close_before_cleanup": "window_close_exit",
                       "confirmed_native_dialog_before_cleanup": "confirmed_single_exit"}.get(receipt["method"],REASONS[self.stage])
        return self.reason

    def begin_cleanup(self):
        if self.window and self.handle:
            alive = wait_handle(self.handle,0) == WAIT_TIMEOUT
            self.window.proof["before_cleanup"] = {"qpc_s":time.perf_counter(),"process_alive":alive}
            if alive:
                self.window.snapshot("before-cleanup")
            else:
                self.window.save()

    def close(self):
        self.closed = True
        if self.handle:
            close_handle(self.handle)
            self.handle = None

    def cleanup_complete(self):
        if self.window and self.handle:
            if wait_handle(self.handle,0) != 0:
                raise RuntimeError("The bound single-client process remains after private job cleanup.")
            code = wt.DWORD()
            checked(exit_code(self.handle,ct.byref(code)))
            self.window.proof["exit_code_after_cleanup"] = code.value
            self.window.proof["private_job_cleanup_complete_qpc_s"] = time.perf_counter()
            self.window.save()

"""Supervise P3's own voluntary exit while P1 and P2 finish the companion armor test."""
import ctypes as ct
from ctypes import wintypes as wt
import json
from pathlib import Path
import re
import time

from fault_exit import SessionExitObserver, exit_code
from multiplayer_present import holders
from solo_exit_window import SoloExitWindow
from y3_test_job import WAIT_TIMEOUT, checked, wait_handle


class CompanionExitObserver(SessionExitObserver):
    def __init__(self, job, args):
        if args.suite != "companiontrio" or args.players != 3 or not args.check_owner:
            raise ValueError("P3 exit confirmation requires the supervised three-seat companion room.")
        super().__init__(job, args)
        self.armed = False
        self.marker_time = None
        self.exit_observed = False
        self.peer_pids = {}

    def observe(self, path, client, line):
        if client != 3 or b"[MIFA] " not in line or not any(event in line for event in
                (b"event=READY ", b"event=COMPANION_EXIT_ARMED ", b"event=COMPANION_NATIVE_EXIT ")):
            return
        fields = dict(re.findall(rb"(\w+)=([^\s]+)", line.split(b"[MIFA] ", 1)[1]))
        if fields.get(b"client") != b"3" or fields.get(b"run") != self.folder.name.encode("ascii"):
            return
        path = Path(path).resolve()
        if path.parent != self.folder or not re.fullmatch(r"lua_player03_.+\.log", path.name):
            raise RuntimeError("The P3 exit marker does not belong to this room's native P3 log.")
        if self.path and path != self.path:
            raise RuntimeError("The P3 log changed within the companion room.")
        event = fields.get(b"event")
        if event == b"READY":
            if fields.get(b"players") != b"3" or fields.get(b"roster") != b"1,2,3":
                raise RuntimeError("The P3 log reports a different roster.")
            self.path = path
            self._bind()  # Pin the original process handle before native exit can close the log.
        elif self.path == path and fields.get(b"seat") == b"3":
            if event == b"COMPANION_EXIT_ARMED":
                self.armed = True
            elif event == b"COMPANION_NATIVE_EXIT" and fields.get(b"api") == b"player.exit_game":
                if not self.armed:
                    raise RuntimeError("P3 called exit_game before the companion exit checkpoint.")
                stamp = int(fields.get(b"counter_ns", b"0"))
                if stamp <= 0 or stamp > time.perf_counter_ns() or self.call_ns not in (None, stamp):
                    raise RuntimeError("Invalid or conflicting native P3 exit timestamp.")
                if self.marker_time is None:
                    self.marker_time = time.perf_counter()
                    self.call_ns = stamp

    def still_owns_log(self):
        if not self.owned_and_alive():
            return False
        renderers = [p for p in holders(self.path) if (p["image"] or "").lower() == "game_x64h.exe"]
        if not renderers:
            return False
        if len(renderers) != 1 or (renderers[0]["pid"], renderers[0]["process_start_filetime"]) != (self.pid, self.created):
            raise RuntimeError("P3's native log no longer belongs to the verified renderer.")
        if not self.peer_pids:
            peers = {}
            for seat in (1, 2):
                logs = list(self.folder.glob(f"lua_player0{seat}_*.log"))
                if len(logs) != 1:
                    return False
                owners = [p for p in holders(logs[0]) if (p["image"] or "").lower() == "game_x64h.exe"]
                if not owners:
                    return False
                if len(owners) != 1 or owners[0]["pid"] in (self.pid, *peers.values()):
                    raise RuntimeError("The three seat logs do not identify three distinct renderers.")
                peers[seat] = owners[0]["pid"]
            self.peer_pids = peers
        return True

    def poll(self):
        if self.exit_observed:
            return True
        self._bind()
        if not self.handle or self.marker_time is None:
            return False
        state = wait_handle(self.handle, 0)
        if state == WAIT_TIMEOUT:
            if self.window is None and self.still_owns_log():
                self.window = SoloExitWindow(self.folder, self.pid, self.created, self.path.name,
                                             suite=self.suite, seat=3)
            if self.window:
                self.window.inspect(self.marker_time, self.still_owns_log)
            return False
        if state != 0:
            raise ct.WinError(ct.get_last_error())
        status = wt.DWORD()
        checked(exit_code(self.handle, ct.byref(status)))
        if status.value != 0:
            raise RuntimeError(f"P3 requested a voluntary exit but returned process code {status.value}.")
        receipt = dict(run=self.folder.name, suite=self.suite, seat=3, pid=self.pid,
                       creation_filetime=self.created, job_root_pid=self.job.root_pid, log_file=self.path.name,
                       method=self.window.method() if self.window else "native_exit_observed_before_cleanup",
                       native_call_counter_ns=self.call_ns, marker_observed_qpc_s=self.marker_time,
                       observed_exit_qpc_s=time.perf_counter(), before_cleanup=True, exit_code=status.value,
                       peer_pids=self.peer_pids, actions=self.window.actions if self.window else [])
        with (self.folder/"companion-exit.json").open("x", encoding="utf-8") as out:
            json.dump(receipt, out, ensure_ascii=False, indent=2)
        self.exit_observed = True
        return True

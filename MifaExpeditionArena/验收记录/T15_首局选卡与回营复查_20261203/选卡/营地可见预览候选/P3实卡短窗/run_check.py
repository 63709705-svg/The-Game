"""Supervise one automated Y3 playtest until its logs and renderer outputs are complete."""
import argparse
from contextlib import contextmanager, nullcontext, redirect_stderr, redirect_stdout
import ctypes as ct
from ctypes import wintypes as wt
import hashlib
from importlib import import_module
import json
import msvcrt
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import traceback
from uuid import uuid4

# Embedded Windows Python starts with an isolated ._pth and omits script dirs.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from y3_test_job import ShellTestProcess, TestJob, WAIT_TIMEOUT, api, checked, close_handle, kernel, user, wait_handle


# For the wall and training drills the final capture is requested after the result event.
SUITES = {
    "storagecare": ("STORAGECARE_END", "storagecare", ""),
    "round": ("ROUND_END", "round", "prepare failure defeat battle win"),
    "seal": ("SEAL_CHECK_END", "seal", "active timeout"),
    "boss": ("BOSS_TEST_END", "boss", ""),
    "art": ("ART_TEST_END", "art", ""),
    "mobload": ("MOBLOAD_END", "mobload", ""),
    "overlap": ("OVERLAP_END", "overlap", ""),
    "naturalparty": ("NATURAL_END", "naturalparty", ""),
    "choiceprobe": ("CHOICE_VIS_END", "choiceprobe", ""),
    "campair": ("CAMPAIR_END", "campair", ""),
    "inpair": ("INPAIR_END", "inpair", ""),
    "idpair": ("IDPAIR_END", "idpair", ""),
    "account": ("ACCOUNT_TEST_END", "account", "prepare tasks first_strength locked_offer result unlocked ranking bought"),
    "accountread": ("ACCOUNT_TEST_END", "account", "reopened next_strength open_offer hunt_selected"),
    "accountedges": ("ACCOUNT_EDGE_END", "account", "read_error migrated saving max_rank partial_loss"),
    "restart10": ("RESTART_TEN_END", "restart10", "result1 result10 battle11"),
    "soak30": ("SOAK30_END", "soak30", "opening middle final"),
    "campmemory": ("SOAK30_END", "soak30", ""),
    "lifetimes": ("LIFETIME_END", "lifetimes", ""),
    "movememory": ("MOVEMEM_END", "movememory", ""),
    "enemylife": ("ENEMYLIFE_END", "enemylife", ""),
    "resourceprobe": ("RESOURCE_END", "resourceprobe", ""),
    "dropchoice": ("FAULT_END", "dropchoice", "p1_wait p2_wait p1_retry p1_saved"),
    "dropevent": ("FAULT_END", "dropevent", "p1_wait p2_wait p1_retry p1_saved"),
    "faultsave": ("FAULT_END", "faultsave", "p1_retry p1_saved"),
    "pace": ("PACE_END", "pace", ""),
    "cardinal": ("CARDINAL_END", "cardinal", ""),
    "duoroles": ("DUOROLE_END", "duoroles", ""),
    "piercing": ("PIERCING_END", "piercing", ""),
    "lampfield": ("LAMPFIELD_END", "lampfield", ""),
    "stepmark": ("STEPMARK_END", "stepmark", ""),
    "beam": ("BEAMCHECK_END", "beam", ""),
    "seeking": ("SEEKING_END", "seeking", ""),
    "forkbeam": ("FORKBEAM_END", "forkbeam", ""),
    "beamaura": ("BEAMAURA_END", "beamaura", ""),
    "orbit": ("ORBITCHECK_END", "orbit", ""),
    "wings": ("WINGSCHECK_END", "wings", ""),
    "falling": ("FALLINGCHECK_END", "falling", ""),
    "returnblade": ("RETURNCHECK_END", "returnblade", ""),
    "familiar": ("FAMILIARCHECK_END", "familiar", ""),
    "hexbomb": ("HEXBOMBCHECK_END", "hexbomb", ""),
    "phantom": ("PHANTOMCHECK_END", "phantom", ""),
    "rockyroad": ("ROCKYROADCHECK_END", "rockyroad", ""),
    "scepter": ("SCEPTERCHECK_END", "scepter", ""),
    "slam": ("SLAMCHECK_END", "slam", ""),
    "barrage": ("BARRAGECHECK_END", "barrage", ""),
    "scythe": ("SCYTHECHECK_END", "scythe", ""),
    "swipe": ("SWIPECHECK_END", "swipe", ""),
    "vine": ("VINECHECK_END", "vine", ""),
    "dice": ("DICECHECK_END", "dice", ""),
    "tremor": ("TREMORCHECK_END", "tremor", ""),
    "buzzsaw": ("BUZZSAWCHECK_END", "buzzsaw", ""),
    "elements": ("ELEMENT_END", "elements", "attune plain second fire frost frostash"),
    "build": ("BUILD_END", "build", "spells reward mark vortex trio"),
    "imprint": ("IMPRINT_END", "imprint", "award"),
    "roundpeer": ("ROUND_PAIR_END", "roundpair", "p1win p2win"),
    "roundread": ("ROUND_READ_END", "roundread", ""),
    "save": ("SAVE_END", "save", ""),
    "rescue": ("RESCUE_END", "rescue", "progress revived"),
    "coop": ("COOP_END", "coop", "ghost defeat"),
    "choices": ("CARD_END", "choice", "three applied waiting"),
    "growth": ("GROWTH_END", "growth", "drop progress level reset opening"),
    "shardpair": ("SHARDPAIR_END", "shardpair", ""),
    "combat": ("COMBAT_END", "combat", "chase moving_cast kite_rock spawn_points opening"),
    "spitter": ("SPITTER_END", "spitter", "stand_warning stand_flight dodge_before dodge_warning dodge_flight diagonal_warning diagonal_flight opening"),
    "directions": ("DIRECTION_END", "direction", "default"),
    "field": ("FIELD_END", "field", "spawn locked walk rock bypass return moving_cast north south east west props"),
    "camwindow": ("FIELD_WINDOW_END", "field", "before_input after_i after_e after_f after_wheel_up after_wheel_down after_end after_home"),
    "walls": ("WALL_TEST_END", "arena", "combat wall_height overview"),
    "wasd": ("WASD_END", "arena", ""),
    "training": ("RESULT", "arena", ""),
}

PARTY_FRAME_SUITES = {"overlap", "naturalparty", "choiceprobe"}
FIELD_SPELL_STAGES = {
    "falling": ("idle", "warning", "impact", "ended"),
    "returnblade": ("idle", "outbound", "returning", "ended"),
    "familiar": ("idle", "active", "follow", "ended"),
    "hexbomb": ("expansion_imprint", "idle", "throw", "bounce", "split", "ended"),
    "phantom": ("expansion_imprint", "idle", "fan", "piercing", "ended"),
    "rockyroad": ("idle", "trail", "linger", "ended"),
    "barrage": ("idle", "first", "last", "ended"),
    "scepter": ("idle", "short", "removed", "long", "expired"),
    "slam": ("idle", "opened", "closing", "ended"),
    "scythe": ("idle", "quarter", "moving", "expired"),
    "swipe": ("idle", "leading", "trailing", "ended"),
    "vine": ("idle", "rooted", "retarget", "ended"),
    "dice": ("idle", "rolling", "face_low", "face_high", "blast", "expired"),
    "tremor": ("idle", "quake1", "quake2", "quake3", "ended"),
    "buzzsaw": ("idle", "spin", "dash", "ended"),
}
SPELL_PAIR_SUITES = {"duoroles", "cardinal", "piercing", "lampfield", "stepmark", "beam", "seeking", "forkbeam", "beamaura", "orbit", "wings", *FIELD_SPELL_STAGES}
MULTIPLAYER_SUITES = {"roundpeer", "shardpair", "imprint", "build", "elements", *SPELL_PAIR_SUITES, "pace", "boss", "art", "mobload", *PARTY_FRAME_SUITES, "campair", "idpair", "inpair"}
FAULT_SUITES = {"dropchoice", "dropevent"}
MONITORED_SUITES = {"movememory", "soak30", "resourceprobe", "faultsave", *PARTY_FRAME_SUITES, *FAULT_SUITES}

ASSETS = Path(__file__).resolve().parent
LOG_ROOT = ASSETS.parent / "maps" / "EntryMap" / "script" / ".log"
WINDOW_DRIVERS = {"play": ("drive_camera_window.py", ["play"]),
                  "developer": ("drive_camera_window.py", ["developer"]),
                  "inpair": ("click_input_pair.py", []),
                  "duoroles": ("click_duo_roles.py", [])}
get_process_code = api(kernel, "GetExitCodeProcess", wt.BOOL, wt.HANDLE, ct.POINTER(wt.DWORD))
allow_foreground = api(user, "AllowSetForegroundWindow", wt.BOOL, wt.DWORD)
lock_byte = api(kernel, "LockFile", wt.BOOL, wt.HANDLE, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD)
unlock_byte = api(kernel, "UnlockFile", wt.BOOL, wt.HANDLE, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD)

create_read_handle = api(kernel, "CreateFileW", wt.HANDLE, wt.LPCWSTR, wt.DWORD, wt.DWORD,
                         wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE)


def grant_run_read_access(folder):
    # An elevated Y3 client may own its newly created files. Grant the
    # supervising user's SID inherited read access before either client starts.
    if folder.parent.name != ".log" or not re.fullmatch(r"[0-9a-fA-F]{32}", folder.name):
        raise ValueError("Expected an individual .log/<run GUID> directory for the playtest.")
    folder.mkdir(exist_ok=True)
    if folder.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("The individual playtest log directory must not be a reparse point.")
    system = Path(os.environ["SystemRoot"]) / "System32"
    identity = subprocess.check_output([str(system/"whoami.exe"), "/user", "/fo", "csv", "/nh"])
    match = re.search(rb',"(S-1-[0-9-]+)"\s*$', identity)
    if not match:
        raise RuntimeError("Could not resolve the current Windows user's SID for this run.")
    rule = "*" + match[1].decode("ascii") + ":(OI)(CI)RX"
    acl = subprocess.run([str(system/"icacls.exe"), str(folder), "/grant", rule],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if acl.returncode:
        raise RuntimeError(f"Could not grant inherited read access on this run's log directory: {folder}")


def window_run_folder(path):
    folder = path.absolute()
    if folder.parent != LOG_ROOT or not re.fullmatch(r"[0-9a-f]{32}", folder.name):
        raise ValueError("Automatic input requires the current project's .log/<run GUID> directory.")
    folder.mkdir(exist_ok=True)
    if folder.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("The window input run directory must not be a reparse point.")
    return folder


@contextmanager
def supervisor_log(folder, *, window_input=True):
    stem = "window-input" if window_input else "playtest"
    if any(p.name != stem + "-owner.lock" for p in folder.iterdir()):
        raise ValueError("The supervisor needs a fresh run directory to correlate the current events.")
    with (folder / (stem + "-supervisor.log")).open("x", encoding="utf-8", buffering=1) as log:
        with redirect_stdout(log), redirect_stderr(log):
            try:
                yield
            except BaseException:
                traceback.print_exc()
                raise


@contextmanager
def keep_display_awake():
    # A sleeping display suspends presentation and invalidates the real-time stress run.
    execution_state = api(kernel, "SetThreadExecutionState", wt.DWORD, wt.DWORD)
    previous = checked(execution_state(0x80000003))  # ES_CONTINUOUS | SYSTEM_REQUIRED | DISPLAY_REQUIRED
    try:
        yield
    finally:
        execution_state(previous)


@contextmanager
def owner_guard(folder, *, window_input=True):
    # Only the originating Playtest.ps1 owns this exact byte lock. Its finally
    # block or process termination releases it even if its PowerShell remains open.
    path = folder / ("window-input-owner.lock" if window_input else "playtest-owner.lock")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size != 1 or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Invalid playtest owner lock file: {path}")
    handle = create_read_handle(str(path), 0x80000000, 3, None, 3, 0x80, None)
    if handle == wt.HANDLE(-1).value:
        raise ct.WinError(ct.get_last_error())
    def check_owner():
        if lock_byte(handle, 0, 0, 1, 0):
            checked(unlock_byte(handle, 0, 0, 1, 0))
            raise RuntimeError("The initiating Playtest.ps1 released its run lock. Playtest cancelled.")
        code = ct.get_last_error()
        if code != 33:  # ERROR_LOCK_VIOLATION is the only proof of continuing ownership.
            raise ct.WinError(code)
    try:
        check_owner()
        yield check_owner
    finally:
        close_handle(handle)


def driver_mode(args, command):
    if args.suite == "camwindow" and args.players == 1:
        mode = "developer" if args.developer else "play"
    elif args.suite in ("inpair", "duoroles") and args.players == 2 and not args.developer:
        mode = args.suite
    else:
        raise ValueError("Automatic input supports one camera-window client or the two input-pair clients.")
    options = [s for arg in command if arg.startswith("--python-args=") for s in arg.split(",")]
    required = {"inpair": "lua_mifa_input_pair@yes", "duoroles": "lua_mifa_role_mouse@yes"}.get(mode, "lua_mifa_camera_window@yes")
    if (args.exe.name.lower() != "game_x64h.exe" or f"lua_mifa_run@{args.log_dir.name}" not in options or
            required not in options or "lua_mifa_native_cards@yes" in options or
            ("lua_mifa_camera@developer" in options) != (mode == "developer")):
        raise ValueError("Automatic input needs the matching Y3 run, camera mode and external input scenario.")
    return mode


def window_worker(mode, path):
    folder = window_run_folder(path)
    script_name, arguments = WINDOW_DRIVERS[mode]
    script = ASSETS / script_name
    with (folder / "window-input-driver.log").open("x", encoding="utf-8", buffering=1) as log:
        with redirect_stdout(log), redirect_stderr(log):
            sys.argv = [str(script), str(folder), *arguments, str(folder / "window_input.json")]
            try:
                print(f"Running {script_name} for {folder.name} ({mode}).", flush=True)
                with owner_guard(folder) as check_owner:
                    import_module(script.stem).main(check_owner)
            except BaseException:
                traceback.print_exc()
                return 1
    return 0


class WindowDriver(TestJob):
    """The fixed Python driver and its descendants die if the supervisor exits."""

    def __init__(self, mode, folder):
        self.folder = folder
        super().__init__(sys.executable,
                         ["-B", "-X", "utf8", str(ASSETS / "run_check.py"), "--window-worker", mode, str(folder)])

    def finished(self):
        # Job accounting can reach zero just before the root handle signals.
        if self.active_process_count or wait_handle(self._process, 0) == WAIT_TIMEOUT:
            return False
        code = wt.DWORD()
        checked(get_process_code(self._process, ct.byref(code)))
        if code.value or not (self.folder / "window_input.json").is_file():
            raise RuntimeError(f"Automatic window input failed (driver exit {code.value}). "
                               f"See {self.folder / 'window-input-driver.log'}")
        return True


def open_evidence(path):
    # Share read, write and delete. Unlike a CRT open, CreateFileW distinguishes
    # an ACL denial (5) from the writer's temporary sharing violation (32).
    handle = create_read_handle(str(path), 0x80000000, 7, None, 3, 0x80, None)
    if handle == wt.HANDLE(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        close_handle(handle)
        raise
    return os.fdopen(fd, "rb")


def wait_for_evidence(path, error, denied_since):
    code = getattr(error, "winerror", None)
    if isinstance(error, FileNotFoundError) or code in (32, 33, 303):
        denied_since.pop(path, None)
        return
    if isinstance(error, PermissionError):
        now = time.monotonic()
        if now - denied_since.setdefault(path, now) >= 4:
            raise PermissionError(f"Access to playtest evidence remains denied: {path}. "
                                  "Check the current Windows user's inherited Read permission on this file.") from error
        return
    raise error


@contextmanager
def one_run(log_root):
    with (log_root / "automated-playtest.lock").open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("Another automated playtest is still running or closing. No new client was started.") from exc
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def captures(args):
    if not args.capture_dir:
        return []
    _, prefix, suffixes = SUITES[args.suite]
    names = suffixes.split()
    if args.suite == "faultsave" and args.inspect_solo_exit:
        names.append("p1_camp")
    elif args.suite in ("wasd", "training"):
        names = [f"p{i}" for i in range(1, args.players + 1)]
    elif args.suite == "inpair":
        names = [f"p{seat}_{stage}" for seat in (1, 2) for stage in
                 ("camp", "axis", "stop_axis", "diagonal", "stop_diagonal", "wall_ns", "wall_ew", "card_open", "card_after")]
    elif args.suite == "idpair":
        names = [f"p{seat}_{stage}" for seat in (1, 2)
                 for stage in ("camp", "before", "cross_out", "after_out", "cross_back", "after_back")]
    elif args.suite == "duoroles":
        from verify_duoroles import STAGES
        names = [f"p{seat}_{stage}" for seat in (1, 2) for stage in STAGES]
    elif args.suite == "shardpair":
        names = [f"p{seat}_{stage}" for seat in (1, 2) for stage in ("ground", "flight1", "flight2", "arrival")]
    elif args.suite == "orbit":
        names = [f"p{seat}_{stage}" for seat in (1, 2) for stage in (
            "expansion_level_17", "expansion_level_18", "idle", "first_turn", "second_turn", "ended")]
    elif args.suite == "wings":
        names = [f"p{seat}_{stage}" for seat in (1, 2) for stage in (
            "expansion_level_19", "expansion_level_21", "idle", "chase", "redirect", "ended")]
    elif args.suite in FIELD_SPELL_STAGES:
        stages = ("expansion_level_22", "expansion_level_23", *FIELD_SPELL_STAGES[args.suite])
        names = [f"p{seat}_{stage}" for seat in (1, 2) for stage in stages]
    elif args.suite == "overlap":
        names = [f"p{seat}_{phase}" for seat in range(1,args.players+1) for phase in ("horde","rescue","boss")]
    elif args.suite == "campair":
        names = [f"p{seat}_{stage}" for seat in (1, 2)
                 for stage in ("camp", "split_ns", "push_ns", "slide_ns", "push_ew", "slide_ew", "retreat_ew", "return")]
    elif args.suite == "field" and args.developer:
        names = "spawn input dev_home full dev_adjust located".split()
        if args.profile:
            names += [f"native_{n}m" for n in (31, 45, 60, 90, 130, 219)]
    elif args.suite == "directions" and args.developer:
        names.append("rotated")
    elif args.suite == "choices" and args.click_card:
        names.remove("waiting")
    paths = [args.capture_dir / f"{prefix}_{args.log_dir.name}_{name}.png" for name in names]
    if args.suite == "growth":
        frames = ["drop"] + [f"f{i:02d}" for i in range(8)]
        paths.extend(args.capture_dir / f"shardsolo_{args.log_dir.name}_{stage}.png" for stage in frames)
    return paths


def finished_png(path, denied_since=None):
    if denied_since is None:
        denied_since = {}
    try:
        with open_evidence(path) as data:
            if data.read(8) != b"\x89PNG\r\n\x1a\n":
                denied_since.pop(path, None)
                return False
            if data.seek(0, 2) < 20:
                denied_since.pop(path, None)
                return False
            data.seek(-12, 2)
            complete = data.read() == b"\x00\x00\x00\x00IEND\xaeB`\x82"
            denied_since.pop(path, None)
            return complete
    except OSError as error:
        wait_for_evidence(path, error, denied_since)
        return False


def complete_lines(path, positions, denied_since):
    try:
        with open_evidence(path) as data:
            offset = positions.get(path, 0)
            if offset <= os.fstat(data.fileno()).st_size:
                data.seek(offset)
            for line in data:
                if not line.endswith(b"\n"):
                    break
                positions[path] = data.tell()
                yield line
            denied_since.pop(path, None)
    except OSError as error:
        wait_for_evidence(path, error, denied_since)


def poll_logs(log_dir, event, positions, results, denied_since, performance=None, fault=None, exit_observer=None, heap=None):
    run = log_dir.name.encode("ascii")
    try:
        paths = list(log_dir.iterdir())
        denied_since.pop(log_dir, None)
    except OSError as error:
        wait_for_evidence(log_dir, error, denied_since)
        return
    for path in paths:
        seat = re.fullmatch(r"lua_player(\d+)_.*\.log", path.name)
        if not seat:
            continue
        client = int(seat.group(1))
        for line in complete_lines(path, positions, denied_since):
            if heap and client == 1:
                heap.marker(line)
            if exit_observer:
                exit_observer.observe(path, client, line)
            if fault:
                fault.observe(path, client, line)
            if performance and b"[MIFA] " in line:
                performance.marker(line)
            if b"[MIFA] " not in line or b"event=" + event + b" " not in line:
                continue
            fields = dict(re.findall(rb"(\w+)=([^\s]+)", line.split(b"[MIFA] ", 1)[1]))
            if fields.get(b"run") != run or fields.get(b"client") != str(client).encode() or fields.get(b"event") != event:
                continue
            if event == b"RESULT" and (fields.get(b"round"), fields.get(b"mode")) != (b"1", b"scripted"):
                continue
            if exit_observer and fields.get(b"failures") == b"0" and fields.get(b"reason") != b"native_room_ended":
                continue  # Explicit exit requires the client process to exit before supervisor teardown.
            if fault and client == 1:
                fault.completion_reason = fields.get(b"reason")
            results[client] = (fields.get(b"failures", b"0") == b"0"
                               and fields.get(b"pass", b"1") == b"1"
                               and fields.get(b"passed") == fields.get(b"sides"))


def supervise(job, args, performance=None, driver=None, exit_observer=None, heap=None):
    expected = set(range(1, args.players + 1))
    fault = None
    if args.suite in FAULT_SUITES:
        from fault_peer import PeerInterruption
        fault = PeerInterruption(job, args)
        expected = {1}
    positions, results, denied_since = {}, {}, {}
    images = captures(args)
    need_field_captures = getattr(args, "full_expeditions", False)
    event = b'TARGET_TRACY_SAVED_END' if getattr(args,'target_tracy',False) else SUITES[args.suite][0].encode()
    timeout = {"campmemory": 9100, "lifetimes": 1150, "movememory": 1250, "soak30": 2400, "resourceprobe": 960, "faultsave": 120, "dropchoice": 240, "dropevent": 240,
               "pace": 780, "naturalparty": 1100, "boss": 1100, "account": 1100, "accountread": 1100, "art": 1100}
    if getattr(args, "natural_heap_window", False):
        timeout["campmemory"] = 1250
    if getattr(args, "party_soak", False):
        timeout["naturalparty"] = 3100
    test_deadline = time.monotonic() + (3800 if getattr(args, "full_expeditions", False) else timeout.get(args.suite, 600))
    image_deadline = None
    exit_deadline = None
    target_trace_finished = None
    if getattr(args,'target_tracy',False):
        test_deadline = min(test_deadline,time.monotonic()+370)
    # The editor's multiplayer launcher can hand off to the actual clients and exit.
    # The two-seat fixture has its own timeout and each participant leaves in-map.
    detached_peers = args.players > 1 and args.suite in MULTIPLAYER_SUITES and isinstance(job, ShellTestProcess)
    while True:
        if args.check_owner:
            args.check_owner()
        if getattr(args,'target_tracy',False):
            marker=args.log_dir/'performance'/'target_tracy_complete.txt'
            if target_trace_finished is None and marker.exists():
                target_trace_finished=time.monotonic()
            if target_trace_finished is not None and time.monotonic()-target_trace_finished>45:
                print('Official target trace closed, waiting four native terminal markers timed out. Closing only the owned job.',flush=True)
                return False
        if heap:
            heap.poll()
        driver_done = driver is None or driver.finished()
        poll_logs(args.log_dir, event, positions, results, denied_since,
                  None if args.suite in PARTY_FRAME_SUITES else performance, fault, exit_observer, heap)
        if args.suite == "naturalparty" and performance:
            for seat, code in performance.process_codes().items():
                if code not in (0, 259):
                    print(f"P{seat} exited with 0x{code:08x}; preserving the unfinished four-client run.", flush=True)
                    return False
        if exit_observer:
            completion = exit_observer.poll()
            if completion:
                if fault:
                    if not fault.stopped:
                        raise RuntimeError("P1 exited before the planned P2 interruption.")
                    fault.completion_reason = completion.encode("ascii")
                results[1] = True
        if fault and not fault.stopped:
            if results:
                print("A client ended before the planned interruption. Both native logs were retained.", flush=True)
                return False
            if len(fault.armed) == 2:
                wait_images = [p for p in images if p.name.endswith("_wait.png")]
                fault.interrupt_when_ready(all(finished_png(p, denied_since) for p in wait_images))
        if expected <= results.keys():
            if not all(results[seat] for seat in expected):
                return False  # A failed scenario may never reach its later screenshots.
            if need_field_captures:
                log, = args.log_dir.glob("lua_player01_*.log")
                with log.open("rb") as stream:
                    for line in stream:
                        if b" event=SOAK30_CAPTURE " not in line:
                            continue
                        match = re.search(rb" label=(r[1-9][0-9]*_(?:early|middle|late)) ", line)
                        if match:
                            images.append(args.capture_dir / f"soak30_{args.log_dir.name}_{match[1].decode('ascii')}.png")
                need_field_captures = False
            ended_before_save = fault and fault.completion_reason in (b"native_room_ended", b"native_end_after_choice_timeout")
            required_images = [p for p in images if p.name.endswith("_wait.png")] if ended_before_save else images
            missing = [p for p in required_images if not finished_png(p, denied_since)]
            if not missing and driver_done and getattr(args, 'target_tracy', False):
                statuses = performance.process_codes()
                if set(map(str, statuses)) != set('1234') or any(code != 0 for code in statuses.values()):
                    time.sleep(0.3)
                    continue
            if not missing and driver_done:
                if fault:
                    args.survivor_recovered = fault.completion_reason == b"native_game_end"
                return True
            if image_deadline is None:
                image_deadline = time.monotonic() + 30
            if time.monotonic() >= image_deadline:
                if not missing:
                    raise RuntimeError("The game finished but the automatic input driver did not exit.")
                raise RuntimeError("Renderer did not finish: " + ", ".join(p.name for p in missing))
        if job.active_process_count == 0 and not detached_peers:
            # The writer/renderer may release its final handles just after process exit.
            if exit_deadline is None:
                exit_deadline = time.monotonic() + 5
            if image_deadline is None and time.monotonic() >= exit_deadline:
                if fault:
                    print("Room exited without a native completion marker; fault outcome is unverified.", flush=True)
                    return False
                raise RuntimeError("The playtest exited before its completion evidence was available.")
        if image_deadline is None and time.monotonic() >= test_deadline:
            if fault:
                print("Recovery timed out. The partial logs are retained for this scenario.", flush=True)
                return False
            if args.suite == "faultsave" and exit_observer.call_ns is not None:
                print("P1 reached the end of the storage scenario and requested an exit. "
                      "No natural process exit was confirmed before cleanup.", flush=True)
                return False
            raise RuntimeError("Timed out waiting for the playtest result. The run logs were retained.")
        if performance and exit_deadline is None:
            performance.sample()
        time.sleep(0.4)


def start_test(args, command):
    try:
        return TestJob(args.exe, command).start()
    except OSError as exc:
        if exc.winerror != 740:
            raise
        if args.auto_window_input or args.suite in SPELL_PAIR_SUITES or args.suite in MONITORED_SUITES:
            raise RuntimeError("This playtest requires its already-elevated supervisor. "
                               "No Y3 client was started. Launch through Playtest.ps1.") from exc
        # No child has been created on ERROR_ELEVATION_REQUIRED. For one client, Windows
        # Shell can start Y3 normally and return a handle to that particular process.
        if args.players > 1 and args.suite not in MULTIPLAYER_SUITES:
            raise RuntimeError(
                "Windows requires elevation to launch the Y3 multiplayer process group. "
                "Run this specific playtest from an elevated PowerShell. No client was started."
            ) from exc
        return ShellTestProcess(args.exe, command).start()


def expedition_inputs():
    entry = LOG_ROOT.parents[1]
    tests = {"mifa_soak_check.lua", "mifa_expedition_check.lua", "mifa_boss_check.lua"}
    inputs = [p for p in (entry / "script").glob("*.lua") if not p.name.endswith("_check.lua") or p.name in tests]
    for name in ("unit", "ability", "projectile", "modifier", "tables", "editor_table"):
        inputs.extend((entry / name).rglob("*.json"))
    inputs.extend(entry / name for name in ("attr.json", "damage.json", "ruledata.json", "gameworld.json"))
    return {p.relative_to(entry).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(inputs)}


def run_client(args, command):
    grant_run_read_access(args.log_dir)
    if args.suite == "storagecare":
        from test_profile_storage import prepare_launch
        prepare_launch(args.storage_plan, args.log_dir, args.storage_mode)
    if args.check_owner:
        args.check_owner()
    input_hashes = expedition_inputs() if getattr(args, "full_expeditions", False) else None
    job = start_test(args, command)
    recording = None
    performance = None
    exit_observer = None
    try:
        print(f"Playtest PID {job.root_pid} (supervised)", flush=True)
        if args.suite in PARTY_FRAME_SUITES:
            from overlap_performance import PartyTrace
            if args.suite == 'naturalparty' and (args.party_soak or args.trace_all_party_menus or args.trace_choice_level17 or
                    any('lua_mifa_choice_stacks@yes' in opt.split(',') for opt in command)):
                observed = [word for opt in command for word in opt.split(',') if word.startswith('lua_mifa_')]
                args.target_tracy=any(v in ('lua_mifa_target_tracy@3','lua_mifa_target_tracy@5','lua_mifa_target_tracy@7') for v in observed)
                if args.target_tracy:
                    assert args.suite=='naturalparty' and args.players==4 and args.trace_all_party_menus and not args.party_soak
                    assert {'lua_mifa_independent_movement@yes','lua_mifa_choice_wait@yes','lua_mifa_expanded_spells@yes'}<=set(observed)
                    assert not any(x.startswith('lua_mifa_camp_card_') or x=='lua_mifa_capture@yes' for x in observed)
                start_receipt = {'source':'successfully started supervised process argv', 'run':args.log_dir.name,
                                 'root_pid': job.root_pid, 'image':args.exe.name, 'gameplay_options':observed}
                (args.log_dir/'supervised_gameplay_launch.json').write_text(
                    json.dumps(start_receipt,ensure_ascii=False,indent=2),encoding='utf-8')
            natural_seconds = 3150 if args.party_soak else 1150
            performance = PartyTrace(args.log_dir, args.players, job,
                                     trace_dxgi=args.trace_seat_present or args.suite in ("naturalparty","choiceprobe"),
                                     expose_windows=args.expose_seat_windows,
                                     capture_seconds=natural_seconds if args.suite == "naturalparty" else 900,
                                     dxgi_seconds=natural_seconds if args.suite == "naturalparty" else 250,
                                     graphics=args.suite=="naturalparty" and any(
                                         "lua_mifa_choice_graphics@yes" in opt.split(",") for opt in command),
                                     choice_cpu_only=args.suite=="naturalparty" and any(
                                         "lua_mifa_choice_audio_exposure@yes" in opt.split(",") for opt in command),
                                     choice_wait=args.suite=="naturalparty" and any(
                                         "lua_mifa_choice_wait@yes" in opt.split(",") for opt in command),
                                     choice_level17=args.trace_choice_level17,
                                     party_soak=args.party_soak,
                                     all_party_menus=args.trace_all_party_menus,
                                     boss_heap=args.party_boss_heap,
                                     ghost_outline_probe=args.suite=="overlap" and any(
                                         "lua_mifa_ghost_outline_probe@yes" in opt.split(",") for opt in command),
                                     choice_stacks=args.suite=="naturalparty" and any(
                                         "lua_mifa_choice_stacks@yes" in opt.split(",") for opt in command))
        elif args.performance:
            from performance_memory import PerformanceTrace
            solo_pose = args.suite == "lifetimes" and any("lua_mifa_freeze_batch@yes" in opt.split(",") for opt in command)
            performance = PerformanceTrace(job.root_pid, args.log_dir / "performance", present=args.suite == "soak30" or solo_pose,
                                           solo_dxgi=solo_pose,
                                           attribution=args.memory_attribution,
                                           max_present_seconds=3850 if getattr(args, "full_expeditions", False) else 2450)
            if args.suite in ("art", "campmemory", "lifetimes", "enemylife", "movememory"):
                from performance_memory import creation_filetime
                identity = {"run": args.log_dir.name, "pid": job.root_pid, "image": args.exe.name,
                            "creation_filetime": creation_filetime(performance.handle),
                            "source": "single supervised client, limited-query handle and Windows memory counters",
                            "suite": args.suite}
                (performance.folder / "target.json").write_text(json.dumps(identity, indent=2), encoding="utf-8")
                listener_probe = args.suite == "lifetimes" and any("lua_mifa_unit_listener_check@yes" in arg for arg in command)
                if args.camp_regions or listener_probe:
                    if args.camp_regions:
                        performance.region_error_file = "camp_region_unavailable.json"
                        engine_options = [part for arg in command if arg.startswith("--python-args=")
                                          for part in arg.partition("=")[2].split(",") if part.startswith("lua_mifa_")]
                        camp_options = {"run": args.log_dir.name, "suite": args.suite, "players": args.players,
                                        "game_camera": not args.developer, "screenshots": bool(args.capture_dir),
                                        "camp_regions": True, "lua_options": sorted(engine_options)}
                        (performance.folder / "camp_options.json").write_text(json.dumps(camp_options, indent=2), encoding="utf-8")
                    try:
                        from camp_region_sidecar import InheritedRegionObserver
                        performance.region_observer = InheritedRegionObserver(job.root_process_handle, identity, performance.folder,
                                                                              camp=args.camp_regions)
                    except Exception as exc:
                        performance.region_unavailable(exc)
            if input_hashes is not None:
                model_path = args.log_dir / "performance" / "expedition-inputs.json"
                model = {"run":args.log_dir.name, "files_sha256":input_hashes, "game":args.exe.name,
                         "game_size_B":args.exe.stat().st_size, "game_mtime_ns":args.exe.stat().st_mtime_ns}
                model_path.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.suite == "art" and args.players == 1 and args.capture_dir:
            from capture_game_media import GameRecording
            recording = GameRecording(job.root_pid, args.log_dir / "media")
        if args.suite == "growth" and args.players == 1 and args.capture_dir:
            from capture_shard_window import ShardWindowRecording
            recording = ShardWindowRecording(job.root_pid, args.log_dir)
        window_job = nullcontext()
        if args.auto_window_input:
            args.check_owner()
            window_job = WindowDriver(args.window_mode, args.log_dir)
        with window_job as driver:
            if driver is not None:
                print(f"Window driver PID {driver.root_pid} (supervised), receipt: window_input.json", flush=True)
                granted = bool(allow_foreground(driver.root_pid))
                print(f"Foreground grant to this driver PID: {granted}", flush=True)
            if args.suite in FAULT_SUITES or args.suite == "faultsave":
                from fault_exit import SessionExitObserver
                exit_observer = SessionExitObserver(job, args)
            heap_context = nullcontext()
            if args.party_boss_heap:
                from party_boss_heap import PartyBossHeap
                heap_context = PartyBossHeap(job, performance, args.exe)
            elif args.natural_heap_window:
                from natural_heap_window import NaturalHeapWindow
                heap_context = NaturalHeapWindow(job, performance, args.exe)
            elif args.trace_solo_heap:
                from solo_heap_trace import BoundHeap
                heap_context = BoundHeap(job, performance, args.exe, compressed=args.compress_solo_heap,
                                         commit_stacks=args.heap_commit_stacks)
            with heap_context as heap:
                passed = supervise(job, args, performance, driver, exit_observer, heap)
            if input_hashes is not None:
                after = expedition_inputs()
                model["changed_during_test"] = sorted(k for k in input_hashes.keys() | after.keys()
                                                      if input_hashes.get(k) != after.get(k))
                model_path.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        try:
            if exit_observer:
                if args.inspect_solo_exit:
                    exit_observer.begin_cleanup()
                else:
                    exit_observer.close()
            if performance:
                if args.suite in PARTY_FRAME_SUITES:
                    performance.stop_capture()
                else:
                    performance.close()
            if args.players > 1 and args.suite in MULTIPLAYER_SUITES and isinstance(job, ShellTestProcess):
                # Both clients flush their local results and request a native exit
                # before this particular editor launcher is closed.
                time.sleep(3)
            if job.active_process_count:
                job.graceful_close()
                deadline = time.monotonic() + 4
                while job.active_process_count and time.monotonic() < deadline:
                    time.sleep(0.2)
        finally:
            try:
                job.close()
                if args.suite in ("storagecare", *SPELL_PAIR_SUITES, "campmemory", "lifetimes", "enemylife", "movememory"):
                    receipt = {"run": args.log_dir.name, "pid": job.root_pid, "remaining": job.active_process_count,
                               "verified_after_supervisor_cleanup": True, "qpc_s": time.perf_counter()}
                    (args.log_dir / "cleanup.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
                if args.inspect_solo_exit and exit_observer:
                    exit_observer.cleanup_complete()
            finally:
                if args.suite in PARTY_FRAME_SUITES and performance:
                    performance.close()
                if args.inspect_solo_exit and exit_observer:
                    exit_observer.close()
                if recording:
                    recording.finish()
    if args.players > 1 and args.suite in MULTIPLAYER_SUITES and isinstance(job, ShellTestProcess):
        print("The multiplayer launcher has exited. Each test client requests its own in-game exit.", flush=True)
    else:
        print("Playtest cleanup verified: 0 processes in this run.", flush=True)
    if args.suite == "overlap" and passed:
        from overlap_performance import analyze
        analyze(args.log_dir, args.log_dir / "performance")
    if args.party_soak and passed:
        from party_soak_performance import verify
        verify(args.log_dir)
    elif args.suite == "naturalparty" and passed and getattr(args,'target_tracy',False):
        from verify_target_tracy import check as check_early
        check_early(args.log_dir)
    elif args.suite == "naturalparty" and passed:
        from natural_party_performance import analyze
        analyze(args.log_dir, args.log_dir / "performance", require_clean_exits=True)
    standalone_saved = args.suite == "faultsave" and exit_observer is not None and exit_observer.call_ns is not None
    if standalone_saved or (passed and getattr(args, "survivor_recovered", False)):
        # Snapshot only this profile while this client's persisted account is still current.
        from verify_restart_ten import account_fields, write_json
        profile = account_fields(args.log_dir.name, ASSETS.parent / "archive" / "archive_storage.json")
        write_json(args.log_dir / "fault-profile.json", profile)
    return passed


def run_save_pair(args, command):
    writer = args.log_dir
    reader = writer.with_name(uuid4().hex)
    token = uuid4().hex
    marker = f",lua_mifa_run@{writer.name},"
    if sum(item.count(marker) for item in command) != 1:
        raise ValueError("Missing unique run ID for the two-client save check")
    print(f"Save check: writer={writer.name} reader={reader.name} token={token}", flush=True)
    for phase, folder in (("write", writer), ("read", reader)):
        if phase == "read":
            folder.mkdir()
        params = f",lua_mifa_run@{folder.name},lua_mifa_save@{phase},lua_mifa_save_token@{token},"
        phase_args = argparse.Namespace(**vars(args))
        phase_args.log_dir = folder
        if not run_client(phase_args, [item.replace(marker, params) for item in command]):
            return False
    return True


def run_round_pair(args, command):
    if not run_client(args, command):
        return False
    writer = args.log_dir.name
    reader = args.log_dir.with_name(uuid4().hex)
    reader.mkdir()
    marker = f",lua_mifa_run@{writer},"
    if sum(item.count(marker) for item in command) != 1 or sum(item.count(",lua_mifa_round@yes") for item in command) != 1:
        raise ValueError("Missing training round identifiers")
    read_command = [item.replace(marker, f",lua_mifa_run@{reader.name},")
                    .replace(",lua_mifa_round@yes", f",lua_mifa_round_reader@{writer}")
                    .replace(",lua_mifa_capture@yes", "") for item in command]
    read_args = argparse.Namespace(**vars(args))
    read_args.suite, read_args.log_dir, read_args.capture_dir = "roundread", reader, None
    print(f"Round receipts: writer={writer} reader={reader.name}", flush=True)
    return run_client(read_args, read_command)


def run_fault_pair(args, command):
    # A client that disconnected at the first event cannot rejoin the second scenario.
    # Both scenarios therefore use fresh clients, isolated runs and separate account profiles.
    second = args.log_dir.with_name(uuid4().hex)
    second.mkdir()
    print(f"Recovery test: dropchoice={args.log_dir.name} dropevent={second.name}", flush=True)
    first_passed = run_client(args, command)
    args.check_owner()
    next_args = argparse.Namespace(**vars(args))
    next_args.suite, next_args.log_dir = "dropevent", second
    replacements = {f"lua_mifa_run@{args.log_dir.name}": f"lua_mifa_run@{second.name}",
                    f"lua_mifa_meta_profile@T{args.log_dir.name}": f"lua_mifa_meta_profile@T{second.name}",
                    "lua_mifa_meta@dropchoice": "lua_mifa_meta@dropevent"}
    next_command = list(command)
    for old, new in replacements.items():
        if sum(arg.count(old) for arg in next_command) != 1:
            raise ValueError("The previous run has no unique test scenario identifier.")
        next_command = [arg.replace(old, new) for arg in next_command]
    second_passed = run_client(next_args, next_command)
    if getattr(args, "survivor_recovered", False) or getattr(next_args, "survivor_recovered", False):
        return first_passed and second_passed
    # A room may close or resume through the normal choice timeout with P2 still
    # reported online. Test persistence separately when neither survivor saved.
    args.check_owner()
    fallback = args.log_dir.with_name(uuid4().hex)
    fallback.mkdir()
    solo_args = argparse.Namespace(**vars(args))
    solo_args.suite, solo_args.players, solo_args.log_dir = "faultsave", 1, fallback
    old_seats = "subtype@editor_multi_game,role_ids@1#2"
    if sum(arg.count(old_seats) for arg in command) != 1:
        raise ValueError("The fault test does not have its expected two-seat engine command.")
    solo_command = [arg.replace(old_seats, "subtype@editor_game")
                    .replace(args.log_dir.name, fallback.name)
                    .replace("lua_mifa_meta@dropchoice", "lua_mifa_meta@faultsave") for arg in command]
    print(f"Independent save retry: faultsave={fallback.name}", flush=True)
    save_passed = run_client(solo_args, solo_command)
    return first_passed and second_passed and save_passed


def run_resource_then_exit(args, command):
    resource_passed = run_client(args, command)
    args.check_owner()
    next_run = args.log_dir.with_name(uuid4().hex)
    next_run.mkdir()
    later = argparse.Namespace(**vars(args))
    later.log_dir, later.suite = next_run, "faultsave"
    later.memory_attribution = later.performance = later.follow_solo_exit = False
    later.inspect_solo_exit = True
    replacements = {f"lua_mifa_run@{args.log_dir.name}": f"lua_mifa_run@{next_run.name}",
                    f"lua_mifa_meta_profile@T{args.log_dir.name}": f"lua_mifa_meta_profile@T{next_run.name}",
                    "lua_mifa_meta@resourceprobe": "lua_mifa_meta@faultsave",
                    "lua_mifa_memory_diag@yes": "lua_mifa_exit_probe@yes"}
    next_command = list(command)
    for old, new in replacements.items():
        if sum(arg.count(old) for arg in next_command) != 1:
            raise ValueError("Expected a unique identifier for the isolated resource test before the solo exit retest.")
        next_command = [arg.replace(old, new) for arg in next_command]
    print(f"Independent solo exit retest: faultsave={next_run.name}", flush=True)
    exit_passed = run_client(later, next_command)
    return resource_passed and exit_passed


def run_account_pair(args, command):
    if not run_client(args, command):
        return False
    writer = args.log_dir.name
    reader = args.log_dir.with_name(uuid4().hex)
    reader.mkdir()
    marker = f",lua_mifa_run@{writer},"
    if sum(item.count(marker) for item in command) != 1:
        raise ValueError("Missing first expedition run ID")
    read_args = argparse.Namespace(**vars(args))
    read_args.suite, read_args.log_dir = "accountread", reader
    print(f"Growth account: first={writer} second={reader.name} profile=T{writer}", flush=True)
    return run_client(read_args, [item.replace(marker, f",lua_mifa_run@{reader.name},")
                                  .replace(",lua_mifa_meta@first,", ",lua_mifa_meta@second,") for item in command])


def main():
    if sys.argv[1:2] == ["--window-worker"]:
        if len(sys.argv) != 4 or sys.argv[2] not in WINDOW_DRIVERS:
            raise ValueError("Invalid internal window driver invocation.")
        return window_worker(sys.argv[2], Path(sys.argv[3]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--log-dir", required=True, type=Path)
    parser.add_argument("--suite", required=True, choices=SUITES)
    parser.add_argument("--storage-plan", type=Path)
    parser.add_argument("--players", required=True, type=int, choices=range(1, 5))
    parser.add_argument("--capture-dir", type=Path)
    parser.add_argument("--developer", action="store_true")
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--click-card", action="store_true")
    parser.add_argument("--performance", action="store_true")
    parser.add_argument("--trace-seat-present", action="store_true")
    parser.add_argument("--trace-choice-level17", action="store_true")
    parser.add_argument("--trace-all-party-menus", action="store_true")
    parser.add_argument("--party-soak", action="store_true")
    parser.add_argument("--party-boss-heap", action="store_true")
    parser.add_argument("--trace-solo-heap", action="store_true")
    parser.add_argument("--compress-solo-heap", action="store_true")
    parser.add_argument("--heap-commit-stacks", action="store_true")
    parser.add_argument("--natural-heap-window", action="store_true")
    parser.add_argument("--expose-seat-windows", action="store_true")
    parser.add_argument("--memory-attribution", action="store_true")
    parser.add_argument("--camp-regions", action="store_true")
    parser.add_argument("--full-expeditions", action="store_true")
    parser.add_argument("--inspect-solo-exit", action="store_true")
    parser.add_argument("--follow-solo-exit", action="store_true")
    parser.add_argument("--auto-window-input", action="store_true")
    parser.add_argument("engine_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.suite in SPELL_PAIR_SUITES and args.players != 2:
        parser.error("Spell pair validation requires two clients.")
    if args.suite == "overlap" and (not args.performance or args.players not in (2,4) or args.developer):
        parser.error("Overlap requires two or four real seats, the normal game camera and performance sampling")
    if args.suite in ("naturalparty","choiceprobe") and (not args.performance or args.players != 4 or args.developer or
                                        args.capture_dir or args.trace_seat_present or args.expose_seat_windows):
        parser.error("Natural expedition requires four seats, normal camera and public frame sampling only")
    command = args.engine_args[1:] if args.engine_args[:1] == ["--"] else args.engine_args
    if args.party_boss_heap and not args.party_soak:
        parser.error("--party-boss-heap requires a supervised four-seat soak")
    if args.trace_all_party_menus:
        options = {word for arg in command if arg.startswith("--python-args=") for word in arg.partition("=")[2].split(",")}
        required = {"lua_mifa_expanded_spells@yes","lua_mifa_independent_movement@yes","lua_mifa_choice_wait@yes"}
        if args.suite != "naturalparty" or args.party_soak or args.trace_choice_level17 or not required <= options:
            parser.error("--trace-all-party-menus requires a single ordinary four-seat expanded expedition")
    if args.party_soak:
        options = {item for arg in command if arg.startswith("--python-args=") for item in arg.partition("=")[2].split(",")}
        required = {"lua_mifa_party_soak@yes", "lua_mifa_expanded_spells@yes",
                    "lua_mifa_independent_movement@yes", "lua_mifa_choice_wait@yes"}
        if args.suite != "naturalparty" or args.trace_choice_level17 or not required <= options:
            parser.error("--party-soak requires the four-seat natural expedition and all-seat diagnostics")
    if args.trace_choice_level17:
        flags = {item for arg in command if arg.startswith("--python-args=") for item in arg.split(",")}
        if args.suite != "naturalparty" or not {"lua_mifa_independent_movement@yes", "lua_mifa_choice_wait@yes"} <= flags:
            parser.error("--trace-choice-level17 requires the monitored four-seat wait study")
    if args.natural_heap_window:
        options = {item for arg in command if arg.startswith("--python-args=") for item in arg.partition("=")[2].split(",")}
        if (args.suite != "campmemory" or args.players != 1 or args.developer or args.capture_dir or
                not args.performance or args.trace_solo_heap or
                args.exe.name.lower() != "game_x64h.exe" or not
                {"lua_mifa_natural_heap_window@yes","lua_mifa_camp_memory@yes","lua_mifa_comparison_seed@150628",
                 "subtype@editor_game","lua_mifa_meta@soak30",f"lua_mifa_run@{args.log_dir.name}",
                 f"lua_mifa_meta_profile@T{args.log_dir.name}"} <= options):
            parser.error("--natural-heap-window requires the single-round, seeded, single-player camp comparison")
    if args.compress_solo_heap and not args.trace_solo_heap:
        parser.error("--compress-solo-heap requires --trace-solo-heap")
    if args.heap_commit_stacks and not args.compress_solo_heap:
        parser.error("--heap-commit-stacks requires the compressed owned single-client trace")
    if args.trace_solo_heap:
        options = {item for arg in command if arg.startswith("--python-args=") for item in arg.split(",")}
        if args.heap_commit_stacks and "lua_mifa_vision_heap_probe@yes" not in options:
            parser.error("--heap-commit-stacks requires the vision heap comparison")
        if (args.suite != "resourceprobe" or args.players != 1 or args.capture_dir or
                not args.memory_attribution or not args.performance or "lua_mifa_unit_model_probe@yes" not in options):
            parser.error("--trace-solo-heap requires the owned single-client unit model probe")
    if args.memory_attribution and args.suite not in ("soak30", "resourceprobe"):
        parser.error("--memory-attribution requires a solo memory test")
    if args.camp_regions and (args.suite != "campmemory" or args.players != 1 or not args.performance):
        parser.error("--camp-regions requires the single-client campmemory suite with performance sampling")
    if args.full_expeditions and (args.suite != "soak30" or not args.capture_dir or not args.memory_attribution):
        parser.error("--full-expeditions requires the memory-instrumented soak30 with screenshots")
    if args.suite == "resourceprobe" and not (args.memory_attribution and args.performance):
        parser.error("resourceprobe requires --performance --memory-attribution")
    if args.follow_solo_exit and (args.suite != "resourceprobe" or args.capture_dir is None):
        parser.error("--follow-solo-exit requires the resource test and a screenshot folder")
    if args.inspect_solo_exit and (args.suite != "faultsave" or args.capture_dir is None):
        parser.error("--inspect-solo-exit requires the solo faultsave suite with screenshots")
    placed_probe = (args.suite == "lifetimes" and any("lua_mifa_placed_attack@" in arg for arg in command))
    if (args.storage_plan is not None) != (args.suite == "storagecare"):
        parser.error("--storage-plan is required exclusively for P1 archival maintenance")
    if args.suite == "storagecare":
        options = {p for a in command if a.startswith("--python-args=") for p in a.split(",")}
        modes = [p.partition("@")[2] for p in options if p.startswith("lua_mifa_storage_care@")]
        if (args.players != 1 or args.exe.name.lower() != "game_x64h.exe" or len(modes)!=1
                or modes[0] not in ("backup","reclaim","verify","restore") or args.capture_dir or args.performance
                or not {"subtype@editor_game","lua_mifa_meta@storagecare",f"lua_mifa_run@{args.log_dir.name}"} <= options):
            parser.error("Expected a single real editor test account and an archived maintenance stage")
        args.storage_mode = modes[0]
    monitored = args.natural_heap_window or args.auto_window_input or placed_probe or args.suite in (*SPELL_PAIR_SUITES,"storagecare") or args.suite in MONITORED_SUITES
    if monitored:
        args.log_dir = window_run_folder(args.log_dir)
    with supervisor_log(args.log_dir, window_input=args.auto_window_input) if monitored else nullcontext():
        if args.auto_window_input:
            args.window_mode = driver_mode(args, command)
            print(f"Starting automatic window input: {args.window_mode}, run {args.log_dir.name}", flush=True)
        if args.suite in PARTY_FRAME_SUITES:
            opts = {value for arg in command if arg.startswith("--python-args=") for value in arg.split(",")}
            required = {"subtype@editor_multi_game", "role_ids@" + "#".join(str(i) for i in range(1, args.players + 1)),
                        f"lua_mifa_run@{args.log_dir.name}", f"lua_mifa_boss@{args.players}"}
            if args.suite == "overlap":
                required.update({"lua_mifa_perf@yes", "lua_mifa_overlap@yes"})
            else:
                required.add("lua_mifa_natural_party@yes")
            if args.suite=="choiceprobe":
                required.add("lua_mifa_choice_visibility@yes")
            if args.exe.name.lower() != "game_x64h.exe" or not required.issubset(opts):
                raise ValueError("Party frame sampling requires this run's matching Y3 renderer and seats.")
        elif args.suite in SPELL_PAIR_SUITES:
            options = {value for arg in command if arg.startswith("--python-args=") for value in arg.split(",")}
            required = {"subtype@editor_multi_game", "role_ids@1#2", f"lua_mifa_run@{args.log_dir.name}"}
            required.update({"lua_mifa_cardinal@2"} if args.suite == "cardinal" else
                            {"lua_mifa_pace@2", "lua_mifa_pace_profile@tuned",
                             "lua_mifa_duo_roles@yes" if args.suite == "duoroles" else f"lua_mifa_{args.suite}@yes",
                             "lua_mifa_expanded_spells@yes"})
            if args.suite == "duoroles" and ("lua_mifa_role_mouse@yes" in options) != args.auto_window_input:
                raise ValueError("The selected role input mode must match its window supervisor.")
            if args.exe.name.lower() != "game_x64h.exe" or args.players != 2 or args.developer or not required.issubset(options):
                raise ValueError("Spell pair validation requires the selected content, current run and both Y3 clients.")
        elif placed_probe:
            options = {part for arg in command if arg.startswith("--python-args=") for part in arg.split(",")}
            modes = {p for p in options if p.startswith("lua_mifa_placed_attack@")}
            if (args.exe.name.lower() != "game_x64h.exe" or args.players != 1 or not args.performance
                    or f"lua_mifa_run@{args.log_dir.name}" not in options or "lua_mifa_unit_lifetimes@yes" not in options
                    or "lua_mifa_meta@resourceprobe" not in options or f"lua_mifa_meta_profile@T{args.log_dir.name}" not in options
                    or modes not in ({"lua_mifa_placed_attack@normal"}, {"lua_mifa_placed_attack@disabled"})):
                raise ValueError("The placed-unit comparison requires its own supervised single-client room.")
        elif args.suite in MONITORED_SUITES:
            expected_players = 2 if args.suite in FAULT_SUITES else 1
            opts = [o for arg in command if arg.startswith("--python-args=") for o in arg.split(",")]
            expected_options = {f"lua_mifa_run@{args.log_dir.name}", f"lua_mifa_meta@{args.suite}",
                                f"lua_mifa_meta_profile@T{args.log_dir.name}"}
            if args.suite == "movememory":
                expected_options = {f"lua_mifa_run@{args.log_dir.name}", "lua_mifa_meta@resourceprobe", f"lua_mifa_meta_profile@T{args.log_dir.name}", "lua_mifa_move_memory@yes"}
            if args.memory_attribution:
                expected_options.add("lua_mifa_memory_diag@yes")
            if args.full_expeditions:
                expected_options.add("lua_mifa_full_expeditions@yes")
            if args.inspect_solo_exit:
                expected_options.add("lua_mifa_exit_probe@yes")
            if (args.exe.name.lower() != "game_x64h.exe" or args.players != expected_players or args.developer or
                    not expected_options.issubset(opts) or (args.suite == "soak30" and not args.performance)):
                raise ValueError("The monitored test needs its matching run, isolated profile and Y3 test client count.")
        guard = owner_guard(args.log_dir, window_input=args.auto_window_input) if monitored else nullcontext()
        awake = keep_display_awake() if args.suite in ("soak30", "resourceprobe", "campmemory", "naturalparty", "choiceprobe", "lifetimes", "movememory") else nullcontext()
        with one_run(args.log_dir.parent), guard as args.check_owner, awake:
            run = {"save": run_save_pair, "round": run_round_pair, "account": run_account_pair,
                   "dropchoice": run_fault_pair}.get(args.suite, run_client)
            if args.follow_solo_exit:
                run = run_resource_then_exit
            passed = run(args, command)
            if passed and args.suite == "duoroles":
                from verify_duoroles import verify
                evidence = verify(args.log_dir, args.players, args.auto_window_input)
                (args.log_dir / "duoroles_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "cardinal":
                from verify_cardinal import verify
                evidence = verify(args.log_dir, args.players)
                (args.log_dir / "cardinal_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "piercing":
                from verify_piercing import verify
                evidence = verify(args.log_dir, args.players)
                (args.log_dir / "piercing_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "lampfield":
                from verify_lampfield import verify
                evidence = verify(args.log_dir, args.players)
                (args.log_dir / "lampfield_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "beamaura":
                from verify_beamaura import verify
                evidence = verify(args.log_dir, args.players)
                (args.log_dir / "beamaura_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "orbit":
                from verify_orbit import verify
                evidence = verify(args.log_dir, args.players)
                (args.log_dir / "orbit_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "wings":
                from verify_wings import verify
                evidence = verify(args.log_dir, args.players)
                (args.log_dir / "wings_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in FIELD_SPELL_STAGES:
                from importlib import import_module
                evidence = import_module(f"verify_{args.suite}").verify(args.log_dir, args.players)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "forkbeam":
                from verify_forkbeam import verify
                evidence = verify(args.log_dir, args.players)
                (args.log_dir / "forkbeam_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "seeking":
                from verify_seeking import verify
                evidence = verify(args.log_dir, args.players)
                (args.log_dir / "seeking_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "beam":
                from verify_beam import verify
                evidence = verify(args.log_dir, args.players)
                (args.log_dir / "beam_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "stepmark":
                from verify_stepmark import verify
                evidence = verify(args.log_dir, args.players)
                (args.log_dir / "stepmark_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        if monitored:
            print(f"Supervised playtest {'passed' if passed else 'failed'}.", flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, TimeoutError) as exc:
        sys.exit(f"Playtest: {exc}")

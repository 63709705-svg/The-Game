"""Supervise one automated Y3 playtest until its logs and renderer outputs are complete."""
import argparse
from contextlib import closing, contextmanager, nullcontext, redirect_stderr, redirect_stdout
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
    "ordinaryentry": ("READY", "arena", ""),
    "storagecare": ("STORAGECARE_END", "storagecare", ""),
    "round": ("ROUND_END", "round", "prepare failure defeat battle win"),
    "seal": ("SEAL_CHECK_END", "seal", "active timeout"),
    "boss": ("BOSS_TEST_END", "boss", ""),
    "frostcourt": ("FROST_END", "frost", ""),
    "art": ("ART_TEST_END", "art", ""),
    "mobload": ("MOBLOAD_END", "mobload", ""),
    "overlap": ("OVERLAP_END", "overlap", ""),
    "naturalparty": ("NATURAL_END", "naturalparty", ""),
    "choiceprobe": ("CHOICE_VIS_END", "choiceprobe", ""),
    "campair": ("CAMPAIR_END", "campair", ""),
    "inpair": ("INPAIR_END", "inpair", ""),
    "guidewrite": ("FIRSTGUIDE_END", "firstguide", "p1_before p2_before p1_after p2_after"),
    "guideread": ("FIRSTGUIDE_END", "firstguide", "p1_reopened p2_reopened"),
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
    "lateack": ("LATEACK_END", "lateack", "p1_timeout p2_timeout p1_saved p2_saved"),
    "peerrejoin": ("REJOIN_END", "rejoin", ""),
    "pace": ("PACE_END", "pace", ""),
    "sealrelease": ("SEALRELEASE_END", "sealrelease", ""),
    "nightspores": ("NIGHTSPORES_END", "nightspores", ""),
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
    "spellattributes": ("ATTRIBUTE_END", "attribute", ""),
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
    "slotgates": ("SLOT_GATE_END", "slotgates", ""),
    "imprint": ("IMPRINT_END", "imprint", "award"),
    "roundpeer": ("ROUND_PAIR_END", "roundpair", "p1win p2win"),
    "roundread": ("ROUND_READ_END", "roundread", ""),
    "save": ("SAVE_END", "save", ""),
    "rightsarchive": ("RIGHTS_ARCHIVE_END", "rightsarchive", ""),
    "capacityarchive": ("CAPACITY_ARCHIVE_END", "capacityarchive", ""),
    "receiptarchive": ("RECEIPT_ARCHIVE_END", "receiptarchive", ""),
    "rescue": ("RESCUE_END", "rescue", "progress revived"),
    "coop": ("COOP_END", "coop", "ghost defeat"),
    "choices": ("CARD_END", "choice", "three applied waiting"),
    "choicereplay": ("CARD_REPLAY_END", "choice", "sync06_open sync06_reopen"),
    "commonupgrades": ("COMMON_END", "common", "UG_001 UG_002 UG_003 UG_004 UG_005 UG_009 UG_010 UG_011 UG_012 UG_013"),
    "commonparty": ("COMMONPARTY_END", "commonparty", ""),
    "reroll": ("REROLL_END", "reroll", "p1_before p2_before p1_after p2_after"),
    "banish": ("BANISH_END", "banish", "p1_removed p2_removed p1_event p2_event p1_restarted p2_restarted"),
    "pin": ("PIN_END", "pin", "p1_locked p2_locked p1_twice p2_twice p1_released p2_released"),
    "relicchest": ("RELICCHEST_END", "relicchest", "p1_spawn p2_spawn p1_reward p2_reward p1_damaged p2_damaged"),
    "chestrewards": ("CHESTREWARDS_END", "chestrewards", "p1_open p2_open p1_after_banish p2_after_banish p1_next p2_next"),
    "scrollpair": ("SCROLLPAIR_END", "scrollpair", "p1_parent p2_parent p1_bonus p2_bonus p1_extra p2_extra"),
    "scrollempty": ("SCROLLEMPTY_END", "scrollempty", "p1_parent p2_parent p1_bonus p2_bonus p1_fresh p2_fresh p1_empty_parent p2_empty_parent p1_empty_bonus p2_empty_bonus"),
    "stridesolo": ("STRIDESOLO_END", "stridesolo", "p1_natural p1_scroll p1_extra"),
    "stridepair": ("STRIDEPAIR_END", "stridepair", "p1_item p2_item p1_boost p2_boost p1_restored p2_restored"),
    "shardhealsolo": ("SHARDHEALSOLO_END", "shardhealsolo", "p1_item p1_hit p1_cap p1_full"),
    "shardhealpair": ("SHARDHEALPAIR_END", "shardhealpair", "p1_item p2_item p1_tie p2_tie p1_nearer p2_nearer"),
    "omensolo": ("OMENSOLO_END", "omensolo", "p1_item p1_positive_luck p1_four p1_five p1_six p1_ten"),
    "omenpair": ("OMENPAIR_END", "omenpair", "p1_item p2_item p1_positive_luck p2_positive_luck p1_four p2_four p1_five p2_five p1_redraw p2_redraw p1_six p2_six p1_ten p2_ten"),
    "armorsolo": ("ARMORSOLO_END", "armorsolo", "p1_item p1_one p1_high p1_fallen"),
    "companionpair": ("COMPANIONPAIR_END", "companionpair", "p1_item p2_item p1_near p2_near p1_far p2_far"),
    "stillsolo": ("STILLSOLO_END", "stillsolo", "p1_item p1_full p1_empty p1_short_stop"),
    "backsolo": ("BACKSOLO_END", "backsolo", "p1_item p1_low p1_restored"),
    "crithealsolo": ("CRITHEALSOLO_END", "crithealsolo", "p1_item p1_hit p1_final"),
    "crithealpair": ("CRITHEALPAIR_END", "crithealpair", "p1_item p2_item p1_hit p2_hit p1_final p2_final"),
    **{suite: (suite.upper()+"_END", suite, " ".join(f"p{seat}_{stage}" for stage in ("fixed","fallback","empty") for seat in range(1,count+1)))
       for suite,count in (("eventpinsolo",1),("eventpinpair",2),("eventpintrio",3))},
    "chestpinsolo": ("CHESTPINSOLO_END", "chestpinsolo", "p1_fixed p1_extra p1_release"),
    "refinesolo": ("REFINESOLO_END", "refinesolo", "p1_hand p1_damage p1_final"),
    "chestpinpair": ("CHESTPINPAIR_END", "chestpinpair", "p1_fixed p2_fixed p1_extra p2_extra p1_release p2_release"),
    "refinepair": ("REFINEPAIR_END", "refinepair", "p1_hand p2_hand p1_damage p2_damage p1_final p2_final"),
    "chestpintrio": ("CHESTPINTRIO_END", "chestpintrio", "p1_fixed p2_fixed p3_fixed p1_extra p2_extra p3_extra p1_release p2_release p3_release"),
    "refinetrio": ("REFINETRIO_END", "refinetrio", "p1_hand p2_hand p3_hand p1_damage p2_damage p3_damage p1_final p2_final p3_final"),
    "growthrelicsolo": ("GROWTHRELICSOLO_END", "growthrelicsolo", "p1_echo p1_peril p1_final"),
    "growthrelicpair": ("GROWTHRELICPAIR_END", "growthrelicpair", "p1_echo p2_echo p1_peril p2_peril p1_final p2_final"),
    "growthrelictrio": ("GROWTHRELICTRIO_END", "growthrelictrio", "p1_echo p2_echo p3_echo p1_peril p2_peril p3_peril p1_final p2_final p3_final"),
    "battlerelicsolo": ("BATTLERELICSOLO_END", "battlerelicsolo", "p1_shock p1_aid p1_final"),
    "battlerelicpair": ("BATTLERELICPAIR_END", "battlerelicpair", "p1_shock p2_shock p1_aid p2_aid p1_final p2_final"),
    "battlerelictrio": ("BATTLERELICTRIO_END", "battlerelictrio", "p1_shock p2_shock p3_shock p1_aid p2_aid p3_aid p1_final p2_final p3_final"),
    "potionsolo": ("POTIONSOLO_END", "potionsolo", "p1_field p1_effects p1_final"),
    "potionpair": ("POTIONPAIR_END", "potionpair", "p1_field p2_field p1_effects p2_effects p1_final p2_final"),
    "potiontrio": ("POTIONTRIO_END", "potiontrio", "p1_field p2_field p3_field p1_effects p2_effects p3_effects p1_final p2_final p3_final"),
    "luckstoresolo": ("LUCKSTORESOLO_END", "luckstoresolo", "p1_item p1_stack p1_final"),
    "luckstorepair": ("LUCKSTOREPAIR_END", "luckstorepair", "p1_item p2_item p1_stack p2_stack p1_final p2_final"),
    "riskstridesolo": ("RISKSTRIDESOLO_END", "riskstridesolo", "p1_item p1_walk p1_final"),
    "riskstridepair": ("RISKSTRIDEPAIR_END", "riskstridepair", "p1_item p2_item p1_walk p2_walk p1_final p2_final"),
    "stillcastsolo": ("STILLCASTSOLO_END", "stillcastsolo", "p1_item p1_cast p1_final"),
    "stillcastpair": ("STILLCASTPAIR_END", "stillcastpair", "p1_item p2_item p1_cast p2_cast p1_final p2_final"),
    "attunerelicsolo": ("ATTUNERELICSOLO_END", "attunerelicsolo", "p1_item p1_burn p1_final"),
    "attunerelicpair": ("ATTUNERELICPAIR_END", "attunerelicpair", "p1_item p2_item p1_burn p2_burn p1_final p2_final"),
    "backpair": ("BACKPAIR_END", "backpair", "p1_item p2_item p1_low p2_low p1_restored p2_restored"),
    "stillpair": ("STILLPAIR_END", "stillpair", "p1_item p2_item p1_both p2_both p1_stride_only p2_stride_only p1_baseline p2_baseline"),
    "companiontrio": ("COMPANIONTRIO_END", "companiontrio", "p1_item p2_item p3_item p1_stack p2_stack p3_stack p1_departed p2_departed"),
    "armorpair": ("ARMORPAIR_END", "armorpair", "p1_item p2_item p1_lamp p2_lamp p1_zero_again p2_zero_again"),
    "growth": ("GROWTH_END", "growth", "drop progress level reset opening"),
    "shardpair": ("SHARDPAIR_END", "shardpair", ""),
    "combat": ("COMBAT_END", "combat", "chase moving_cast kite_rock spawn_points opening"),
    "spitter": ("SPITTER_END", "spitter", "stand_warning stand_flight dodge_before dodge_warning dodge_flight diagonal_warning diagonal_flight opening"),
    "directions": ("DIRECTION_END", "direction", "default"),
    "field": ("FIELD_END", "field", "spawn locked walk rock bypass return moving_cast north south east west props"),
    "localsettings": ("LOCAL_SETTINGS_END", "localsettings", ""),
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
SPELL_PAIR_SUITES = {"spellattributes", "sealrelease", "nightspores", "slotgates", "duoroles", "cardinal", "piercing", "lampfield", "stepmark", "beam", "seeking", "forkbeam", "beamaura", "orbit", "wings", *FIELD_SPELL_STAGES}
CHEST_SUITES={"relicchest","chestrewards","scrollpair","scrollempty","stridesolo","stridepair","shardhealsolo","shardhealpair","armorsolo","armorpair","omensolo","omenpair","companionpair","companiontrio","stillsolo","stillpair","backsolo","backpair","crithealsolo","crithealpair","attunerelicsolo","attunerelicpair","stillcastsolo","stillcastpair","riskstridesolo","riskstridepair","luckstoresolo","luckstorepair","potionsolo","potionpair","potiontrio","battlerelicsolo","battlerelicpair","battlerelictrio","growthrelicsolo","growthrelicpair","growthrelictrio","refinesolo","refinepair","refinetrio","chestpinsolo","chestpinpair","chestpintrio","eventpinsolo","eventpinpair","eventpintrio"}
MULTIPLAYER_SUITES = {"roundpeer", "shardpair", "imprint", "build", "elements", *SPELL_PAIR_SUITES, "pace", "boss", "frostcourt", "art", "mobload", *PARTY_FRAME_SUITES, "campair", "idpair", "inpair", "guidewrite", "guideread", "commonparty", "reroll", "banish", "pin", *CHEST_SUITES}
FAULT_SUITES = {"dropchoice", "dropevent"}
MONITORED_SUITES = {"reroll", "banish", "pin", *CHEST_SUITES, "movememory", "soak30", "resourceprobe", "faultsave", "lateack", *PARTY_FRAME_SUITES, *FAULT_SUITES}

ASSETS = Path(__file__).resolve().parent
LOG_ROOT = ASSETS.parent / "maps" / "EntryMap" / "script" / ".log"
WINDOW_DRIVERS = {"play": ("drive_camera_window.py", ["play"]),
                  "developer": ("drive_camera_window.py", ["developer"]),
                  "inpair": ("click_input_pair.py", []),
                  "guidewrite": ("click_first_move.py", []),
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
    elif args.suite in ("inpair", "duoroles", "guidewrite") and args.players == 2 and not args.developer:
        mode = args.suite
    else:
        raise ValueError("Automatic input supports one camera-window client or the two input-pair clients.")
    options = [s for arg in command if arg.startswith("--python-args=") for s in arg.split(",")]
    required = {"inpair": "lua_mifa_input_pair@yes", "duoroles": "lua_mifa_role_mouse@yes",
                "guidewrite": "lua_mifa_first_guide@write"}.get(mode, "lua_mifa_camera_window@yes")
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
    if args.suite == "frostcourt":
        names = [f"p{seat}_{stage}" for seat in range(1,args.players+1) for stage in
                 ("camp","field","boss","tongue","whirl","result","back")]
    if args.suite == "faultsave" and args.inspect_solo_exit:
        names.append("p1_camp")
    elif args.suite in ("wasd", "training"):
        names = [f"p{i}" for i in range(1, args.players + 1)]
    elif args.suite == "inpair":
        names = [f"p{seat}_{stage}" for seat in (1, 2) for stage in
                 ("camp", "axis", "stop_axis", "diagonal", "stop_diagonal", "wall_ns", "wall_ew", "card_open", "card_after")]
    elif args.suite == "build" and args.players == 2:
        names.extend(f"p{seat}_orb_{stage}" for seat in (1, 2) for stage in ("hit", "lost", "expired"))
    elif args.suite == "idpair":
        names = [f"p{seat}_{stage}" for seat in (1, 2)
                 for stage in ("camp", "before", "cross_out", "after_out", "cross_back", "after_back")]
    elif args.suite == "duoroles":
        from verify_duoroles import STAGES
        names = [f"p{seat}_{stage}" for seat in (1, 2) for stage in STAGES]
    elif args.suite == "spellattributes":
        names = [f"p{seat}_{spell}" for seat in (1, 2) for spell in ("SP_007", "SP_011", "SP_010")]
    elif args.suite == "slotgates":
        levels = (13, 20, 22) if args.expanded_slot_gates else (13, 20)
        names = [f"p{seat}_{stage}{level}" for seat in (1, 2) for level in levels for stage in ("offer", "hud")]
    elif args.suite == "sealrelease":
        names = [f"p{seat}_{stage}" for seat in (1, 2) for stage in ("release", "reward")]
    elif args.suite == "nightspores":
        names = [f"p{seat}_{stage}" for seat in (1, 2) for stage in ("open", "last", "awards", "timeout", "restart")]
    elif args.suite == "shardpair":
        names = [f"p{seat}_{stage}" for seat in (1, 2) for stage in ("ground", "flight1", "flight2", "arrival")]
    elif args.suite == "commonparty":
        names = [f"p{seat}_L{level}" for seat in range(1,args.players+1) for level in (2,8,12)]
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


def poll_logs(log_dir, event, positions, results, denied_since, performance=None, fault=None, exit_observer=None, heap=None, companion_exit=None, expected_access=None):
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
            if expected_access and b"[MIFA_ACCESS] entry=" in line:
                access = re.search(rb"\[MIFA_ACCESS\] entry=(\w+) reason=(\w+)",line)
                if not access or access[1] != expected_access:
                    reason = access[2].decode("ascii") if access else "unreadable"
                    raise RuntimeError(f"P{client} opened without the requested launch permission ({reason}).")
            if heap and client == 1:
                heap.marker(line)
            if exit_observer:
                exit_observer.observe(path, client, line)
            if companion_exit:
                companion_exit.observe(path, client, line)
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


def supervise(job, args, performance=None, driver=None, exit_observer=None, heap=None, companion_exit=None):
    expected = set(range(1, args.players + 1))
    if args.suite == "companiontrio":
        expected = {1, 2}  # P3 voluntarily exits mid-test; both surviving logs must finish.
    fault = None
    if args.suite in FAULT_SUITES:
        from fault_peer import PeerInterruption
        fault = getattr(args,"peer_probe",None) or PeerInterruption(job, args)
        expected = {1}
    positions, results, denied_since = {}, {}, {}
    images = captures(args)
    need_field_captures = getattr(args, "full_expeditions", False)
    event = SUITES[args.suite][0].encode()
    timeout = {"campmemory": 9100, "lifetimes": 1150, "movememory": 1250, "soak30": 2400, "resourceprobe": 960, "faultsave": 120, "dropchoice": 240, "dropevent": 240, "lateack": 240, "ordinaryentry": 90,
               "peerrejoin": 150, "pace": 780, "naturalparty": 1100, "boss": 1100, "frostcourt": 1200, "account": 1100, "accountread": 1100, "art": 1100}
    if getattr(args, "natural_heap_window", False):
        timeout["campmemory"] = 1250
    if getattr(args, "party_soak", False):
        timeout["naturalparty"] = 3100
    test_deadline = time.monotonic() + (3800 if getattr(args, "full_expeditions", False) else timeout.get(args.suite, 600))
    image_deadline = None
    exit_deadline = None
    p3_deadline = None
    # The editor's multiplayer launcher can hand off to the actual clients and exit.
    # The two-seat fixture has its own timeout and each participant leaves in-map.
    detached_peers = args.players > 1 and args.suite in MULTIPLAYER_SUITES and isinstance(job, ShellTestProcess)
    while True:
        if args.check_owner:
            args.check_owner()
        if getattr(args,"peer_probe",None):
            args.peer_probe.poll()
        if heap:
            heap.poll()
        driver_done = driver is None or driver.finished()
        poll_logs(args.log_dir, event, positions, results, denied_since,
                  None if args.suite in PARTY_FRAME_SUITES else performance, fault, exit_observer, heap, companion_exit,
                  b"ordinary" if args.suite=="ordinaryentry" else b"test")
        p3_exited = companion_exit is None or companion_exit.poll()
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
                print("A client ended before the planned interruption. Available native logs were retained.", flush=True)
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
            if not p3_exited:
                if p3_deadline is None:
                    p3_deadline = time.monotonic() + 90
                if time.monotonic() >= p3_deadline:
                    raise RuntimeError("Survivors finished but the original P3 renderer has no pre-cleanup exit receipt.")
            if not missing and driver_done:
                if p3_exited:
                    if fault:
                        args.survivor_recovered = fault.completion_reason == b"native_game_end"
                    return True
                image_deadline = None
            else:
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
        if args.auto_window_input or args.suite == "frostcourt" or args.suite in SPELL_PAIR_SUITES or args.suite in MONITORED_SUITES:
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
    if args.suite == "ordinaryentry":
        passed = run_map_client(args, command)
        if not passed:
            return False
        log, = args.log_dir.glob("lua_player01_*.log")
        records = log.read_text(encoding="utf8")
        if ("[MIFA_ACCESS] entry=ordinary reason=no_test_request" not in records or
                not re.search(r"\[MIFA\] client=1 round=1 mode=manual tick=0 event=READY players=1 .*? roster=1 ", records)):
            raise RuntimeError("Expected the ordinary entry and the single-player manual starting camp")
        return True
    from editor_launch_access import room_access
    with room_access(args.log_dir, args.players, command) as launch:
        return run_map_client(args, launch)


def run_map_client(args, command):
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
        if args.peer_loss and args.suite in FAULT_SUITES:
            from room_peer_probe import RoomPeerProbe
            args.peer_probe = RoomPeerProbe(job,args)
        print(f"Playtest PID {job.root_pid} (supervised)", flush=True)
        if args.suite in PARTY_FRAME_SUITES:
            from overlap_performance import PartyTrace
            if args.suite == 'naturalparty' and (args.party_soak or args.trace_all_party_menus or args.trace_choice_level17 or
                    any('lua_mifa_choice_stacks@yes' in opt.split(',') for opt in command)):
                observed = [word for opt in command for word in opt.split(',')
                            if word.startswith('lua_mifa_') and not word.startswith('lua_mifa_access@')]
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
                                          for part in arg.partition("=")[2].split(",")
                                          if part.startswith("lua_mifa_") and not part.startswith("lua_mifa_access@")]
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
            companion_context = nullcontext()
            if args.suite == "companiontrio":
                from companion_exit import CompanionExitObserver
                companion_context = closing(CompanionExitObserver(job, args))
            with heap_context as heap, companion_context as companion_exit:
                passed = supervise(job, args, performance, driver, exit_observer, heap, companion_exit)
            if passed and args.suite in ("guidewrite", "guideread", "rightsarchive", "capacityarchive", "receiptarchive","lateack","peerrejoin"):
                # Both owners request a natural exit two seconds after their final check.
                # Let the engine flush its archive before supervisor cleanup and the new room.
                deadline = time.monotonic() + 10
                while job.active_process_count and time.monotonic() < deadline:
                    if args.check_owner:
                        args.check_owner()
                    time.sleep(.2)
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
            if getattr(args,"peer_probe",None):
                args.peer_probe.finish()
                args.peer_probe = None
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
                if args.peer_loss or args.suite in ("ordinaryentry", "peerrejoin", "frostcourt", "reroll", "banish", "pin", *CHEST_SUITES, "rightsarchive", "capacityarchive", "receiptarchive", "storagecare", *SPELL_PAIR_SUITES, "campmemory", "lifetimes", "enemylife", "movememory"):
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
    phases = [("write", writer), ("read", reader)]
    if args.suite in ("capacityarchive", "receiptarchive"):
        reopen = writer.with_name(uuid4().hex)
        phases.append(("reopen", reopen))
        print(f"Capacity recovery cold reopen={reopen.name}", flush=True)
    if args.suite == "receiptarchive":
        phases.insert(1, ("interrupt", writer.with_name(uuid4().hex)))
    for phase, folder in phases:
        if phase != "write":
            folder.mkdir()
        params = f",lua_mifa_run@{folder.name},lua_mifa_save@{phase},lua_mifa_save_token@{token},"
        if args.suite == "capacityarchive":
            params += "lua_mifa_rights_archive@capacity,"
        elif args.suite == "receiptarchive":
            params += "lua_mifa_rights_archive@receipts,"
        elif args.suite == "rightsarchive":
            params += "lua_mifa_rights_archive@yes,"
        phase_args = argparse.Namespace(**vars(args))
        phase_args.log_dir = folder
        if not run_client(phase_args, [item.replace(marker, params) for item in command]):
            return False
        if args.suite == "receiptarchive":
            from verify_receipt_archive import snapshot
            snapshot(folder, token)
    if args.suite == "receiptarchive":
        from verify_receipt_archive import verify
        report = verify(dict(phases), token)
        (writer / "receiptarchive_results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    elif args.suite in ("rightsarchive","capacityarchive"):
        if args.suite == "capacityarchive":
            from verify_capacity_archive import verify
            report = verify(writer, reader, token, reopen)
        else:
            from verify_rights_archive import verify
            report = verify(writer, reader, token)
        (writer / f"{args.suite}_results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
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


def run_fault_room(room,command):
    if not room.peer_loss:
        return run_client(room,command)
    from verify_peer_loss import snapshot_accounts, verify
    archive=ASSETS.parent / "archive/archive_storage.json"
    if getattr(room, "peer_rejoin_writer", None):
        writer = room.peer_rejoin_writer
        if not re.fullmatch(r"[0-9a-f]{32}", writer) or room.peer_loss != "transport":
            raise ValueError("Invalid private recovery writer")
        source_room = argparse.Namespace(**vars(room))
        source_room.log_dir = room.log_dir.with_name(writer)
        report = verify(room.suite, source_room.log_dir)
        if not report["survivor_camp_verified"] or "2" not in report["settlement"].get("recipients", []):
            raise ValueError("The original survivor or returning owner's entitlement is unverified")
        previous = json.loads((source_room.log_dir / "peer-rejoin-results.json").read_bytes())
        if previous["writer"] != writer or previous["suite"] != room.suite or previous["passed"]:
            raise ValueError("Choose the unfinished cold-login series for this scenario")
        # The new supervisor owns its own lock. Only use the writer's isolated
        # account namespace in the freshly issued reader room tickets.
        original_command = [arg.replace(room.log_dir.name, writer) for arg in command]
        return run_peer_rejoins(source_room, original_command, report, archive, previous)
    snapshot_accounts(archive,room.log_dir,"before")
    try:
        completed=run_client(room,command)
    finally:
        snapshot_accounts(archive,room.log_dir,"after")
    if not completed:
        return False
    if room.suite=="lateack":
        from verify_late_save_ack import verify as verify_late_ack
        report=verify_late_ack(room.log_dir, retry=room.peer_loss=="lateackretry", require_presence=True)
        (room.log_dir/"lateack-results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        print(f"Owner confirmation verified={report['owner_confirmation_verified']}, both ledgers verified={report['passed']}",flush=True)
        return report["passed"]
    report=verify(room.suite,room.log_dir)
    (room.log_dir/"peer-loss-results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    if (room.peer_loss=="transport" and report.get("survivor_camp_verified")
            and "2" in report["settlement"].get("recipients", [])
            and report["settlement"]["seats"]["2"]["settlements"] == 0):
        return run_peer_rejoins(room,command,report,archive)
    passed=report["passed"] if room.peer_loss=="transport" else report["voluntary_departure_verified"]
    print(f"Peer loss mode={room.peer_loss} criterion_met={passed}; evidence: {room.log_dir}",flush=True)
    return passed


def run_peer_rejoins(room,command,source,archive,previous=None):
    from verify_peer_loss import snapshot_accounts
    from verify_peer_rejoin import inspect_reader
    writer=room.log_dir.name
    total=100 if room.suite=="dropevent" else 40
    result={"writer":writer,"suite":room.suite,"intervention":source["intervention"]["outcome"],
            "rooms":[],"passed":False}
    output=room.log_dir/"peer-rejoin-results.json"
    previous_rooms = {entry["epoch"]: entry for entry in (previous or {}).get("rooms", [])}
    result["launch_failures"] = list((previous or {}).get("launch_failures", []))
    for epoch in ("recovery","repeat"):
        prior = previous_rooms.get(epoch)
        if prior:
            prior_dir = room.log_dir.with_name(prior["room"])
            if prior["passed"]:
                inspect_reader(prior_dir, writer, total, epoch, returning_owner_only=not prior.get("both_owner_logs", True))
                result["rooms"].append(prior)
                continue
            clean = json.loads((prior_dir / "cleanup.json").read_bytes())
            before = json.loads((prior_dir / "peer-accounts-before.json").read_bytes())
            after = json.loads((prior_dir / "peer-accounts-after.json").read_bytes())
            if clean["remaining"] or not clean["verified_after_supervisor_cleanup"]:
                raise ValueError("The unfinished cold room retained a process")
            claimant_logs = list(prior_dir.glob("lua_player02_*.log"))
            claimant_receipt = any(b"event=REJOIN_OWNER " in path.read_bytes() for path in claimant_logs)
            if claimant_receipt and not list(prior_dir.glob("lua_player01_*.log")):
                # The claimant can finish its own read even when the witness's
                # client log is missing. Preserve that scope in the report.
                retained = inspect_reader(prior_dir, writer, total, epoch, returning_owner_only=True)
                result["rooms"].append({**prior, **retained})
                if epoch == "repeat":
                    result["passed"] = True
                    result["both_owner_logs_in_every_reader"] = False
                    output.write_text(json.dumps(result, indent=2), encoding="utf8")
                continue
            if before["seats"] != after["seats"]:
                raise ValueError("The unfinished cold room changed storage without a verifiable returning-owner receipt")
            result["launch_failures"].append({"epoch":epoch, "room":prior_dir.name})
        reader=room.log_dir.with_name(uuid4().hex)
        reader.mkdir()
        current={"epoch":epoch,"room":reader.name,"passed":False}
        result["rooms"].append(current)
        output.write_text(json.dumps(result,indent=2),encoding="utf8")
        replacements={f"lua_mifa_run@{writer},":f"lua_mifa_run@{reader.name},",
                      f"lua_mifa_meta@{room.suite},":"lua_mifa_meta@second,",
                      "lua_mifa_peer_loss@transport":f"lua_mifa_peer_rejoin@{writer},lua_mifa_peer_total@{total}"}
        args=argparse.Namespace(**vars(room))
        args.suite,args.log_dir,args.capture_dir,args.peer_loss="peerrejoin",reader,None,None
        new_command=list(command)
        for old,new in replacements.items():
            if sum(arg.count(old) for arg in new_command)!=1:
                raise ValueError(f"Missing unique cold-room option: {old}")
            new_command=[arg.replace(old,new) for arg in new_command]
        new_command=[arg.replace(",lua_mifa_capture@yes","") for arg in new_command]
        snapshot_accounts(archive,reader,"before",profile_run=writer)
        try:
            print(f"Starting both owners in a fresh {epoch} room {reader.name} for {writer}",flush=True)
            completed=run_client(args,new_command)
        finally:
            snapshot_accounts(archive,reader,"after",profile_run=writer)
        if not completed:
            return False
        current.update(inspect_reader(reader,writer,total,epoch))
        finished=epoch=="repeat" and current["passed"]
        result["passed"]=finished
        result["both_owner_logs_in_every_reader"] = finished and all(
            entry.get("both_owner_logs", True) for entry in result["rooms"])
        output.write_text(json.dumps(result,indent=2),encoding="utf8")
        if not current["passed"]:
            return False
    return result["passed"]


def run_fault_pair(args, command):
    if args.single_peer_scenario:
        return run_fault_room(args,command)
    # A client that disconnected at the first event cannot rejoin the second scenario.
    second = args.log_dir.with_name(uuid4().hex)
    second.mkdir()
    print(f"Recovery test: dropchoice={args.log_dir.name} dropevent={second.name}", flush=True)
    first_passed = run_fault_room(args, command)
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
    second_passed = run_fault_room(next_args, next_command)
    if args.peer_loss or getattr(args, "survivor_recovered", False) or getattr(next_args, "survivor_recovered", False):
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


def run_first_move_pair(args, command):
    from verify_first_move import verify
    writer = args.log_dir
    options = {v for a in command if a.startswith("--python-args=") for v in a.split(",")}
    profile = f"T{writer.name}"
    required = {"subtype@editor_multi_game", "role_ids@1#2", "lua_mifa_boss@2", "lua_mifa_input_pair@yes",
                f"lua_mifa_run@{writer.name}", "lua_mifa_first_guide@write", f"lua_mifa_guide_profile@{profile}"}
    if not args.auto_window_input or not required <= options:
        raise ValueError("The two-room guide check requires a fresh native test profile and a real P1 right click")
    if not run_client(args, command):
        return False
    args.check_owner()
    reader = writer.with_name(uuid4().hex)
    reader.mkdir()
    read_args = argparse.Namespace(**vars(args))
    read_args.suite, read_args.log_dir, read_args.auto_window_input = "guideread", reader, False
    read_command = [a.replace(f"lua_mifa_run@{writer.name},", f"lua_mifa_run@{reader.name},")
                    .replace("lua_mifa_first_guide@write,", "lua_mifa_first_guide@read,") for a in command]
    print(f"Reopening two native seats: writer={writer.name} reader={reader.name} profile={profile}", flush=True)
    report_path = writer / "first_move_guide_results.json"
    report = dict(writer=writer.name, reader=reader.name, profile=profile, passed=False)
    try:
        if not run_client(read_args, read_command):
            return False
        report.update(verify(writer, reader), passed=True)
    finally:
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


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
    parser.add_argument("--peer-loss", choices=("transport","native","lateack","lateackretry"))
    parser.add_argument("--peer-rejoin-writer")
    parser.add_argument("--single-peer-scenario",action="store_true")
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
    monitored = args.natural_heap_window or args.auto_window_input or placed_probe or args.suite in (*SPELL_PAIR_SUITES,"storagecare","ordinaryentry","frostcourt") or args.suite in MONITORED_SUITES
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
            if args.suite == "slotgates":
                args.expanded_slot_gates = "lua_mifa_expanded_spells@yes" in options
            required = {"subtype@editor_multi_game", "role_ids@1#2", f"lua_mifa_run@{args.log_dir.name}"}
            if args.suite == "cardinal":
                required.add("lua_mifa_cardinal@2")
            else:
                required.update({"lua_mifa_pace@2", "lua_mifa_pace_profile@tuned",
                                 "lua_mifa_duo_roles@yes" if args.suite == "duoroles" else f"lua_mifa_{args.suite}@yes"})
                if args.suite != "slotgates":
                    required.add("lua_mifa_expanded_spells@yes")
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
        elif args.suite in ("reroll", "banish", "pin", *CHEST_SUITES):
            opts = {o for arg in command if arg.startswith("--python-args=") for o in arg.split(",")}
            mode = ("lua_mifa_reroll@yes" if args.suite=="reroll" else f"lua_mifa_card_action@{args.suite}"
                    if args.suite in ("banish","pin") else f"lua_mifa_chest_check@{args.suite}")
            players = 1 if args.suite in ("stridesolo", "shardhealsolo", "armorsolo", "omensolo", "stillsolo", "backsolo", "crithealsolo", "attunerelicsolo", "stillcastsolo", "riskstridesolo", "luckstoresolo", "potionsolo","battlerelicsolo","growthrelicsolo","refinesolo","chestpinsolo","eventpinsolo") else 3 if args.suite in ("companiontrio","potiontrio","battlerelictrio","growthrelictrio","refinetrio","chestpintrio","eventpintrio") else 2
            required = {f"lua_mifa_run@{args.log_dir.name}", f"lua_mifa_pace@{players}", "lua_mifa_common_upgrades@yes",
                        mode, "lua_mifa_pace_profile@tuned"}
            required.update({"subtype@editor_game"} if players == 1 else {"subtype@editor_multi_game", "role_ids@"+"#".join(str(i) for i in range(1,players+1))})
            if args.exe.name.lower() != "game_x64h.exe" or args.players != players or args.developer or not required <= opts:
                raise ValueError(f"Expected the isolated {players}-seat card or chest expedition")
        elif args.suite in MONITORED_SUITES:
            expected_players = 2 if args.suite in FAULT_SUITES or args.suite=="lateack" else 1
            opts = [o for arg in command if arg.startswith("--python-args=") for o in arg.split(",")]
            meta="dropchoice" if args.suite=="lateack" else args.suite
            expected_options = {f"lua_mifa_run@{args.log_dir.name}", f"lua_mifa_meta@{meta}",
                                f"lua_mifa_meta_profile@T{args.log_dir.name}"}
            if args.suite == "movememory":
                expected_options = {f"lua_mifa_run@{args.log_dir.name}", "lua_mifa_meta@resourceprobe", f"lua_mifa_meta_profile@T{args.log_dir.name}", "lua_mifa_move_memory@yes"}
            if args.memory_attribution:
                expected_options.add("lua_mifa_memory_diag@yes")
            if args.full_expeditions:
                expected_options.add("lua_mifa_full_expeditions@yes")
            if args.inspect_solo_exit:
                expected_options.add("lua_mifa_exit_probe@yes")
            if args.peer_loss:
                expected_options.add(f"lua_mifa_peer_loss@{args.peer_loss}")
            if (args.exe.name.lower() != "game_x64h.exe" or args.players != expected_players or args.developer or
                    not expected_options.issubset(opts) or (args.suite == "soak30" and not args.performance)):
                raise ValueError("The monitored test needs its matching run, isolated profile and Y3 test client count.")
        guard = owner_guard(args.log_dir, window_input=args.auto_window_input) if monitored else nullcontext()
        awake = keep_display_awake() if args.peer_loss or args.suite in ("soak30", "resourceprobe", "campmemory", "naturalparty", "choiceprobe", "lifetimes", "movememory") else nullcontext()
        with one_run(args.log_dir.parent), guard as args.check_owner, awake:
            run = {"save": run_save_pair, "rightsarchive": run_save_pair, "capacityarchive": run_save_pair, "receiptarchive": run_save_pair, "round": run_round_pair, "account": run_account_pair, "guidewrite": run_first_move_pair,
                   "dropchoice": run_fault_pair,"dropevent": run_fault_room,"lateack": run_fault_room}.get(args.suite, run_client)
            if args.follow_solo_exit:
                run = run_resource_then_exit
            passed = run(args, command)
            movement_probe = any("lua_mifa_move_recovery@yes" in a.split(",") for a in command)
            if args.suite == "inpair" and args.auto_window_input and movement_probe:
                from verify_input_pair import measured, verify
                report = measured(verify, args.log_dir, args.log_dir / "window_input.json", args.capture_dir, True)
                (args.log_dir / "move_recovery_results.json").write_text(
                    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                passed = passed and report["status"] == "通过"
            if passed and args.suite == "commonupgrades":
                from verify_common_upgrades import verify
                report = verify(args.log_dir)
                (args.log_dir / "common_upgrades.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "commonparty":
                from verify_common_party import inspect_room
                report = inspect_room(args.log_dir, args.players)
                (args.log_dir / "common_party.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "reroll":
                from verify_reroll import verify
                report = verify(args.log_dir)
                (args.log_dir / "reroll_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("banish", "pin"):
                from verify_card_actions import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("relicchest", "chestrewards"):
                from verify_relic_chests import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("scrollpair", "scrollempty"):
                from verify_renewal_scroll import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("stridesolo", "stridepair"):
                from verify_stride import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("shardhealsolo", "shardhealpair"):
                from verify_shard_heal import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("eventpinsolo","eventpinpair","eventpintrio"):
                from verify_event_pin import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("chestpinsolo","chestpinpair","chestpintrio"):
                from verify_chest_pin_rights import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("refinesolo","refinepair","refinetrio"):
                from verify_common_refine import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("growthrelicsolo","growthrelicpair","growthrelictrio"):
                from verify_growth_relics import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("battlerelicsolo","battlerelicpair","battlerelictrio"):
                from verify_battle_relics import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("potionsolo", "potionpair", "potiontrio"):
                from verify_potions import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("luckstoresolo", "luckstorepair"):
                from verify_luck_store import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("riskstridesolo", "riskstridepair"):
                from verify_risk_stride import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("stillcastsolo", "stillcastpair"):
                from verify_still_cast import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("attunerelicsolo", "attunerelicpair"):
                from verify_attune_relic import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("crithealsolo", "crithealpair"):
                from verify_crit_heal import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("backsolo", "backpair"):
                from verify_backwater import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("stillsolo", "stillpair"):
                from verify_still import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("companionpair", "companiontrio"):
                from verify_companion import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("omensolo", "omenpair"):
                from verify_omen import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite in ("armorsolo", "armorpair"):
                from verify_armor_edge import verify
                report = verify(args.log_dir, args.suite)
                (args.log_dir / f"{args.suite}_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "duoroles":
                from verify_duoroles import verify
                evidence = verify(args.log_dir, args.players, args.auto_window_input)
                (args.log_dir / "duoroles_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "slotgates":
                from verify_slot_gates import verify
                evidence = verify(args.log_dir, require_readback=bool(args.capture_dir), require_extended_route=True)
                (args.log_dir / "slot_gates_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "cardinal":
                from verify_cardinal import verify
                evidence = verify(args.log_dir, args.players)
                (args.log_dir / "cardinal_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "piercing":
                from verify_piercing import verify
                evidence = verify(args.log_dir, args.players)
                (args.log_dir / "piercing_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "spellattributes":
                from verify_spell_attributes import verify
                evidence = verify(args.log_dir)
                (args.log_dir / "spell_attributes_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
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
            if passed and args.suite == "sealrelease":
                from verify_sealrelease import verify
                evidence = verify(args.log_dir, args.players)
                (args.log_dir / "sealrelease_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
            if passed and args.suite == "nightspores":
                from verify_nightspores import verify
                evidence = verify(args.log_dir)
                (args.log_dir / "nightspores_results.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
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

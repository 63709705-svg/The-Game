"""From an elevated shell, pre-arm DXGI for the next standard single-player performance run."""
import argparse
import ctypes
import json
from pathlib import Path
import subprocess
import sys
import time

from collect_present import process_name
from performance_memory import close_handle, creation_filetime, open_process, PROCESS_QUERY_LIMITED_INFORMATION


def next_solo(root, deadline):
    root.mkdir(exist_ok=True)
    before = {p.name for p in root.iterdir() if p.is_dir()}
    print("Armed for the next -CheckPerformance -Solo room.", flush=True)
    while time.monotonic() < deadline:
        for room in root.iterdir():
            if len(room.name) != 32 or room.name in before:
                continue
            target = room / "performance" / "target.json"
            if not target.is_file():
                continue
            try:
                identity = json.loads(target.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if identity.get("suite") == "art" and identity["run"] == room.name:
                return room, identity
        time.sleep(.15)
    raise TimeoutError("No new supervised solo performance room appeared")


def record(room, identity):
    pid = identity["pid"]
    handle = open_process(PROCESS_QUERY_LIMITED_INFORMATION | 0x100000, False, pid)
    if not handle:
        raise ctypes.WinError()
    try:
        if creation_filetime(handle) != identity["creation_filetime"] or (process_name(pid) or "").lower() != "game_x64h.exe":
            raise RuntimeError("The renderer no longer matches its supervised handle")
        frames = room / "performance" / "frames"
        frames.mkdir(exist_ok=False)
        with (frames / "collector.log").open("x", encoding="utf-8") as log:
            proc = subprocess.Popen([sys.executable, "-B", str(Path(__file__).with_name("frame_dxgi.py")), str(room),
                                     "--single-lifecycle", "--seconds", "1150"], stdout=log, stderr=subprocess.STDOUT,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                wait = ctypes.windll.kernel32.WaitForSingleObject
                wait.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
                while proc.poll() is None:
                    status = wait(handle, 200)
                    if status == 0:  # The exact process held since binding exited.
                        break
                    if status != 0x102:
                        raise ctypes.WinError()
            finally:
                (frames / "stop_present").touch()
                proc.wait(timeout=20)
            if proc.returncode:
                raise RuntimeError(f"DXGI capture failed; see {log.name}")
        print(room.name, pid, frames, flush=True)
    finally:
        close_handle(handle)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wait", type=int, default=300, help="Seconds to wait for a new supervised room")
    args = parser.parse_args()
    if not ctypes.windll.shell32.IsUserAnAdmin():
        raise SystemExit("Run this capture from an elevated PowerShell.")
    log_root = Path(__file__).resolve().parents[1] / "maps" / "EntryMap" / "script" / ".log"
    record(*next_solo(log_root, time.monotonic() + args.wait))

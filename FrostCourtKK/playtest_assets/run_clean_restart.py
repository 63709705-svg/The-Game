"""Run the ten-restart check in a blank Y3 save, retaining its receipts in the caller's log tree."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from prepare_capacity_project import prepare
from run_check import one_run
from verify_restart_ten import verify, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shell", required=True)
    parser.add_argument("--game-dir", type=Path, required=True)
    parser.add_argument("--capture", action="store_true")
    parser.add_argument("--game-camera", action="store_true")
    args = parser.parse_args()
    original = Path(__file__).resolve().parents[1]
    logs = original / "maps/EntryMap/script/.log"
    logs.mkdir(parents=True, exist_ok=True)
    with one_run(logs), tempfile.TemporaryDirectory(prefix="MifaRestart-") as tmp:
        project = prepare(empty=True, parent=Path(tmp), restart_only=True)
        command = [args.shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(project/"Playtest.ps1"),
                   "-CheckRestartTen", "-Solo", "-GameDir", str(args.game_dir)]
        if args.capture:
            command.append("-Capture")
        if args.game_camera:
            command.append("-GameCamera")
        status = subprocess.run(command).returncode
        run_dirs = [d for d in (project/"maps/EntryMap/script/.log").glob("*")
                    if d.is_dir() and re.fullmatch("[0-9a-f]{32}", d.name)]
        if len(run_dirs) != 1:
            raise RuntimeError(f"Expected one isolated run, found {len(run_dirs)} (exit {status})")
        dest = logs / run_dirs[0].name
        shutil.copytree(run_dirs[0], dest)
        print(f"Restart receipts: {dest}", flush=True)
        if status:
            return status
        log, = dest.glob("lua_player01_*.log")
        captures = args.game_dir/"LocalData/MifaArenaCaptures" if args.capture else None
        result, profile = verify(log, storage=project/"archive/archive_storage.json", captures=captures)
        write_json(dest/"restart-profile.json", profile)
        write_json(dest/"restart-result.json", result)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

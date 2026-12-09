"""Open this project with the same native Windows launcher used by the desktop shortcut."""
import argparse
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_stone_rail import powershell


def open_editor(game_dir=None):
    options = ["-GameDir", game_dir] if game_dir else []
    powershell(Path(__file__).resolve().parents[1] / "Playtest.ps1", "-OpenEditor", "-WaitForEditor", *options)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-dir", type=Path)
    try:
        open_editor(parser.parse_args().game_dir)
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)

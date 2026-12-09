"""Compatibility entry for the native Windows project resource initializer."""
import argparse
import os
from pathlib import Path
import subprocess


def powershell(script, *arguments):
    binary = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    subprocess.run([str(binary), "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-File", str(script), *map(str, arguments)], check=True)


def install(game_dir):
    powershell(Path(__file__).with_name("initialize_resources.ps1"), "-GameDir", game_dir)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-dir", type=Path, required=True)
    try:
        install(parser.parse_args().game_dir)
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)

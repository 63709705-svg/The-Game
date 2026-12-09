"""Send one right-click to the first seat's verified ground target in the isolated guide writer."""
import argparse
from pathlib import Path
import time

from click_input_pair import click, native, save, set_dpi
from drive_camera_window import source_window
from verify_input_pair import rows_of


def main(check_owner):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    run = args.folder.name
    deadline = time.monotonic() + 150
    action = dict(seat=1, button="right", success=False)
    result = dict(run=run, method="win32_sendinput", clicks=[action])
    with args.receipt.open("x", encoding="utf-8") as stream:
        stream.write("{}")
    try:
        set_dpi(-4)
        while time.monotonic() < deadline:
            check_owner()
            paths = list(args.folder.glob("lua_player01_*.log"))
            if len(paths) == 1:
                rows = native(paths[0], 1, run)
                ready = rows_of(rows, "GUIDE_READY", seat=1)
                if len(ready) == 1 and rows_of(rows, "GUIDE_OPEN", phase="write", profile="T"+run):
                    break
            time.sleep(.2)
        else:
            raise TimeoutError("No native P1 ground-click target in the writer room")
        def pointer(rows):
            return rows_of(rows, "GUIDE_POINTER", seat=1, stage="ground", ground=1)
        def pending(rows):
            return not rows_of(rows, "GUIDE_POINTER") and not rows_of(rows, "FIRSTGUIDE_END")
        click(paths[0], 1, ready[0], action, check_owner, pending=pending, accepted=pointer,
              button="right", window=source_window(paths[0]))
    except (OSError, ValueError, RuntimeError) as error:
        result["error"] = str(error)
        raise
    finally:
        save(args.receipt, result)

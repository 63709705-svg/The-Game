"""Click the indicated camp role on each verified foreground client in three successive rounds."""
import argparse
from pathlib import Path
import re
import time

from click_input_pair import click, native, save, set_dpi


def prompt(folder, seat, round_id, check_owner):
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        check_owner()
        paths = list(folder.glob(f"lua_player{seat:02d}_*.log"))
        if len(paths) == 1:
            rows = native(paths[0], seat, folder.name)
            requests = [r for r in rows if r["event"] == "DUOROLE_PROMPT" and r["round"] == str(round_id)
                        and r["player"] == str(seat) and r["method"] == "os_mouse"]
            if len(requests) == 1:
                return paths[0], requests[0]
            if any(r["event"] == "DUOROLE_END" for r in rows):
                raise RuntimeError("Room ended before the expected role prompt")
        time.sleep(.2)
    raise TimeoutError(f"No camp role prompt for round {round_id} P{seat}")


def drive(folder, seat, round_id, ready, path, attempt, check_owner):
    def accepted(rows):
        return [dict(r, option=r["role"], batch=round_id) for r in rows if r["event"] == "ROLE_SELECT"
                and r["round"] == str(round_id) and r["player"] == str(seat) and r["role"] == ready["option"]
                and r["accepted"] == "1" and r["line"] > ready["line"]]

    def pending(rows):
        return not accepted(rows) and not any(r["line"] > ready["line"] and
            (r["event"] in ("DUOROLE_END", "DUOROLE_ERROR") or r["round"] != str(round_id)
             or r["event"] == "TRAINING_PHASE") for r in rows)

    click(path, seat, ready, attempt, check_owner, pending=pending, accepted=accepted)


def main(check_owner=lambda: None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    if args.run.parent.name != ".log" or not re.fullmatch(r"[0-9a-f]{32}", args.run.name):
        parser.error("Supply one active native room")
    with args.receipt.open("x", encoding="utf-8") as fh:
        fh.write("{}\n")
    result = {"run": args.run.name, "method": "win32_sendinput", "clicks": []}
    try:
        set_dpi(-4)
        for round_id in range(1, 4):
            for seat in (1, 2):
                path, ready = prompt(args.run, seat, round_id, check_owner)
                attempt = dict(seat=seat, round=round_id, role=ready["option"], success=False)
                result["clicks"].append(attempt)
                drive(args.run, seat, round_id, ready, path, attempt, check_owner)
                save(args.receipt, result)
    except Exception as exc:
        result["error"] = str(exc)
        raise
    finally:
        save(args.receipt, result)


if __name__ == "__main__":
    main()

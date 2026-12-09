"""Apply T02-C3 camera inputs to the active single-client game window and match its Y3 observations."""
import argparse
import ctypes as ct
from ctypes import wintypes as wt
from datetime import datetime, timezone
from pathlib import Path
import re
import time

from click_input_pair import (MouseInput, activate_target, cursor_pos, hit_window, move_cursor, native,
                             root_window, same_window, save, to_screen)
from multiplayer_present import holders
from performance_memory import (WINDOW_CALLBACK, enum_windows, foreground_window, get_rect,
                                is_minimized, is_visible, set_dpi, window_pid)
from verify_input_pair import rows_of
from y3_test_job import api, checked, user


VK = {"I": 0x49, "E": 0x45, "F": 0x46, "END": 0x23, "HOME": 0x24}
ACTIONS = ("I", "E", "F", "WHEEL_UP", "WHEEL_DOWN", "END", "HOME")


class KeyInput(ct.Structure):
    _fields_ = [("vk", wt.WORD), ("scan", wt.WORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("extraInfo", ct.c_size_t)]


class InputData(ct.Union):
    _fields_ = [("mouse", MouseInput), ("key", KeyInput)]


class Packet(ct.Structure):
    _fields_ = [("type", wt.DWORD), ("data", InputData)]


# Keep the mouse driver's ctypes signature independent when both run in one process.
send_input = api(ct.WinDLL("user32", use_last_error=True), "SendInput", wt.UINT, wt.UINT, ct.POINTER(Packet), ct.c_int)
map_key = api(user, "MapVirtualKeyW", wt.UINT, wt.UINT, wt.UINT)
window_text = api(user, "GetWindowTextW", ct.c_int, wt.HWND, wt.LPWSTR, ct.c_int)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def source_window(path):
    owners = [h for h in holders(path) if (h["image"] or "").lower() == "game_x64h.exe"]
    if len(owners) != 1:
        raise RuntimeError(f"Could not identify a unique renderer holding {path.name}: {owners}")
    pid = owners[0]["pid"]
    candidates = []

    @WINDOW_CALLBACK
    def visit(hwnd, _):
        owner, rect = wt.DWORD(), wt.RECT()
        window_pid(hwnd, ct.byref(owner))
        if owner.value == pid and is_visible(hwnd) and not is_minimized(hwnd) and get_rect(hwnd, ct.byref(rect)):
            if rect.right >= 640 and rect.bottom >= 360:
                title = ct.create_unicode_buffer(512)
                window_text(hwnd, title, len(title))
                candidates.append((rect.right*rect.bottom, hwnd, title.value))
        return True

    checked(enum_windows(visit, 0))
    candidates.sort(reverse=True)
    if not candidates or len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
        raise RuntimeError(f"Could not identify a unique game window for PID {pid}: {candidates}")
    _, hwnd, title = candidates[0]
    return dict(hwnd=hwnd, pid=pid, title=title, process_start_filetime=owners[0]["process_start_filetime"])


def screen_target(hwnd):
    rect, actual = wt.RECT(), wt.POINT()
    checked(get_rect(hwnd, ct.byref(rect)))
    x, y = rect.right//2, rect.bottom//2
    center = wt.POINT(x, y)
    checked(to_screen(hwnd, ct.byref(center)))
    if not move_cursor(center.x, center.y):
        raise RuntimeError(f"SetCursorPos failed for the foreground game at ({center.x}, {center.y}), "
                           f"WinError {ct.get_last_error()}")
    checked(cursor_pos(ct.byref(actual)))
    hit = root_window(hit_window(actual), 2)
    front = foreground_window()
    if front != hwnd or hit != hwnd or (actual.x, actual.y) != (center.x, center.y):
        raise RuntimeError(f"Foreground/cursor miss: expected {hwnd}, foreground {front}, hit {hit}")
    return dict(window_id=hwnd, foreground=front, hit_root=hit, client_size=[rect.right, rect.bottom],
                client_xy=[x, y], screen_xy=[actual.x, actual.y])


def send(packet, receipt, edge):
    ct.set_last_error(0)
    accepted = send_input(1, ct.byref(packet), ct.sizeof(packet))
    code = ct.get_last_error()
    receipt["os_events"].append(dict(edge=edge, timestamp=stamp(), accepted=accepted, winerror=code))
    if not accepted:
        raise RuntimeError(f"SendInput rejected {receipt['key']} {edge} (WinError {code})")


def send_action(key, receipt):
    if key.startswith("WHEEL_"):
        delta = 120 if key == "WHEEL_UP" else -120
        receipt["wheel_delta"] = delta
        send(Packet(0, InputData(mouse=MouseInput(mouseData=delta, dwFlags=0x0800))), receipt, "wheel")
        return
    scan = map_key(VK[key], 0)
    if not scan:
        raise RuntimeError(f"Missing Windows scan code for {key}")
    flags = 0x0008 | (0x0001 if key in ("END", "HOME") else 0)  # Scan code, extended navigation keys.
    receipt.update(virtual_key=VK[key], scan=scan)
    send(Packet(1, InputData(key=KeyInput(scan=scan, flags=flags))), receipt, "down")
    try:
        time.sleep(.1)
    finally:
        send(Packet(1, InputData(key=KeyInput(scan=scan, flags=flags | 0x0002))), receipt, "up")


def wait_open(folder, mode):
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        logs = list(folder.glob("lua_player01_*.log"))
        if len(logs) == 1:
            rows = native(logs[0], 1, folder.name)
            opened = rows_of(rows, "FIELD_INPUT_WINDOW", camera=mode, protocol="T02-C3",
                             actions=",".join(ACTIONS))
            base = rows_of(rows, "FIELD_CAMERA", view="before_input")
            if len(opened) == len(base) == 1:
                return logs[0], opened[0], base[0]
        time.sleep(.2)
    raise TimeoutError(f"Missing {mode} input window and baseline in {folder.name}")


def confirm(path, run, key, previous_line, receipt):
    deadline = time.monotonic() + 12
    event = "FIELD_WINDOW_MOUSE" if key.startswith("WHEEL_") else "FIELD_WINDOW_KEY"
    view = "after_" + key.lower()
    while time.monotonic() < deadline:
        rows = native(path, 1, run)
        inputs = [r for r in rows_of(rows, event, key=key) if r["line"] > previous_line]
        after = rows_of(rows, "FIELD_CAMERA", view=view)
        if len(inputs) == 1 and len(after) == 1 and inputs[0]["line"] < after[0]["line"]:
            receipt.update(native_input=inputs[0], after_camera=after[0],
                           capture=f"field_{run}_{view}.png", confirmed_at=stamp())
            return after[0]
        if rows_of(rows, "FIELD_WINDOW_END"):
            break
        time.sleep(.15)
    raise RuntimeError(f"Missing unique Y3 {key} input and {view} camera observation")


def drive(run, mode, output, check_owner=lambda: None):
    result = dict(run=run.name, mode=mode, method="win32_foreground_sendinput", actions=[])
    save(output, result)
    try:
        set_dpi(-4)
        path, window, baseline = wait_open(run, mode)
        info = source_window(path)
        hwnd = info["hwnd"]
        result.update(window=info, native_log=path.name, window_open=window, baseline=baseline,
                      baseline_capture=f"field_{run.name}_before_input.png")
        result["focus"] = {}
        if not activate_target(info, result["focus"], check_owner, restore=True):
            raise RuntimeError("Windows did not activate the identified camera test window")
        previous = baseline
        for key in ACTIONS:
            receipt = dict(key=key, before_camera_line=previous["line"], os_events=[])
            result["actions"].append(receipt)
            if foreground_window() != hwnd:
                raise RuntimeError(f"The game window lost foreground before {key}")
            check_owner()
            receipt.update(screen_target(hwnd))
            rows = native(path, 1, run.name)
            if rows_of(rows, "FIELD_WINDOW_END"):
                raise RuntimeError("The native input window ended before all actions")
            receipt["before_log_line"] = max(row["line"] for row in rows)
            check_owner()
            actual = wt.POINT()
            checked(cursor_pos(ct.byref(actual)))
            if (not same_window(info) or foreground_window() != hwnd or root_window(hit_window(actual), 2) != hwnd
                    or [actual.x, actual.y] != receipt["screen_xy"]):
                raise RuntimeError(f"Y3 is no longer the foreground input target for {key}")
            send_action(key, receipt)
            previous = confirm(path, run.name, key, receipt["before_log_line"], receipt)
            save(output, result)
            print(f"{mode} {key} confirmed, line {previous['line']}", flush=True)
        result["complete"] = True
    except (OSError, ValueError, RuntimeError) as error:
        result.update(complete=False, error=str(error))
        raise
    finally:
        save(output, result)


def main(check_owner=lambda: None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Active .log/<run GUID> folder")
    parser.add_argument("mode", choices=("play", "developer"))
    parser.add_argument("receipt", type=Path, help="New JSON path")
    args = parser.parse_args()
    if args.run.parent.name != ".log" or not re.fullmatch(r"[0-9a-f]{32}", args.run.name):
        parser.error("Supply one active .log/<run GUID> folder")
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    with args.receipt.open("x", encoding="utf-8") as file:
        file.write("{}\n")
    drive(args.run, args.mode, args.receipt, check_owner)


if __name__ == "__main__":
    main()

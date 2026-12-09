"""Click the first upgrade card once per foreground Y3 client and record OS/native receipts."""
import argparse
from contextlib import contextmanager, nullcontext
import ctypes as ct
from ctypes import wintypes as wt
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time

from capture_camera_windows import game_windows
from multiplayer_present import holders
from performance_memory import foreground_window, get_rect, is_minimized, set_dpi, window_pid
from run_check import open_evidence
from verify_input_pair import FIELDS, rows_of
from y3_test_job import api, checked, user


class MouseInput(ct.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("extraInfo", ct.c_size_t)]


class Input(ct.Structure):
    # MOUSEINPUT is the largest member of Windows' INPUT union.
    _fields_ = [("type", wt.DWORD), ("mouse", MouseInput)]


activate = api(user, "SetForegroundWindow", wt.BOOL, wt.HWND)
root_window = api(user, "GetAncestor", wt.HWND, wt.HWND, wt.UINT)
hit_window = api(user, "WindowFromPoint", wt.HWND, wt.POINT)
to_screen = api(user, "ClientToScreen", wt.BOOL, wt.HWND, ct.POINTER(wt.POINT))
move_cursor = api(user, "SetCursorPos", wt.BOOL, ct.c_int, ct.c_int)
cursor_pos = api(user, "GetCursorPos", wt.BOOL, ct.POINTER(wt.POINT))
send_mouse = api(user, "SendInput", wt.UINT, wt.UINT, ct.POINTER(Input), ct.c_int)
get_style = api(user, "GetWindowLongPtrW", ct.c_ssize_t, wt.HWND, ct.c_int)
place_window = api(user, "SetWindowPos", wt.BOOL, wt.HWND, wt.HWND, ct.c_int, ct.c_int,
                   ct.c_int, ct.c_int, wt.UINT)
show_window = api(user, "ShowWindowAsync", wt.BOOL, wt.HWND, ct.c_int)
get_title = api(user, "GetWindowTextW", ct.c_int, wt.HWND, wt.LPWSTR, ct.c_int)


def same_window(info):
    pid, title = wt.DWORD(), ct.create_unicode_buffer(512)
    window_pid(info["hwnd"], ct.byref(pid))
    get_title(info["hwnd"], title, len(title))
    return pid.value == info["pid"] and title.value == info["title"]


def activate_target(info, record, check_owner, restore=False):
    hwnd = info["hwnd"]
    check_owner()
    if not same_window(info):
        raise RuntimeError("The target's title or process no longer matches the game's native log")
    record["initial_foreground"] = foreground_window()
    if foreground_window() != hwnd:
        record["set_foreground_returned"] = bool(activate(hwnd))
        time.sleep(.25)
    if foreground_window() != hwnd and restore:
        # A fullscreen renderer may have no nonclient caption. Restore only the
        # identified game window, without sending input to the current foreground.
        check_owner()
        checked(show_window(hwnd, 7))  # SW_SHOWMINNOACTIVE
        deadline = time.monotonic() + 1.5
        while not is_minimized(hwnd) and time.monotonic() < deadline:
            time.sleep(.03)
        if not same_window(info):
            raise RuntimeError("The game window changed before it could be restored")
        checked(show_window(hwnd, 9))  # SW_RESTORE
        deadline = time.monotonic() + 1.5
        while is_minimized(hwnd) and time.monotonic() < deadline:
            time.sleep(.03)
        record["restore_attempted"] = True
        if foreground_window() != hwnd:
            activate(hwnd)
            time.sleep(.25)
    record["after_activation"] = foreground_window()
    return record["after_activation"] == hwnd


@contextmanager
def expose_card_window(info, record, check_owner):
    # Temporarily expose a verified, possibly borderless game surface. The only
    # subsequent click is the actual first card, never a general activation click.
    hwnd = info["hwnd"]
    check_owner()
    if not same_window(info):
        raise RuntimeError("Y3 window identity changed before exposure")
    was_topmost = bool(get_style(hwnd, -20) & 0x0008)
    record.update(temporary_exposure=True, originally_topmost=was_topmost)
    flags = 0x0013  # SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE
    try:
        checked(place_window(hwnd, -1, 0, 0, 0, 0, flags))  # HWND_TOPMOST
        time.sleep(.15)
        yield
    finally:
        if not was_topmost and same_window(info):
            checked(place_window(hwnd, -2, 0, 0, 0, 0, flags))  # HWND_NOTOPMOST


def save(path, value):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def native(path, seat, run):
    rows = []
    with open_evidence(path) as stream:
        for index, raw in enumerate(stream, 1):
            if b"[MIFA] " not in raw or not raw.endswith(b"\n"):
                continue
            line = raw.split(b"[MIFA] ", 1)[1].decode("utf-8", "replace")
            row = dict(FIELDS.findall(line), line=index)
            if row.get("run") != run or row.get("client") != str(seat):
                raise RuntimeError(f"P{seat} log contains another run or seat")
            rows.append(row)
    return rows


def wait_for_card(folder, seat, deadline, *, allow_key=False):
    while time.monotonic() < deadline:
        logs = list(folder.glob(f"lua_player{seat:02d}_*.log"))
        if len(logs) == 1:
            path = logs[0]
            rows = native(path, seat, folder.name)
            if allow_key:
                key = rows_of(rows, "INPAIR_KEY_READY", seat=seat, key="W")
                if len(key) == 1:
                    return path, key[0]
            ready = rows_of(rows, "INPAIR_CARD_READY", seat=seat, index=1)
            if len(ready) == 1 and rows_of(rows, "INPAIR_BEGIN", cards="external_mouse"):
                return path, ready[0]
        time.sleep(0.35)
    raise TimeoutError(f"P{seat} did not reach the external mouse card prompt")


def hold_for_timeout(path, seat, prompt, receipt, check_owner):
    from drive_camera_window import InputData, KeyInput, Packet, map_key, send, source_window

    window = source_window(path)
    hwnd = window["hwnd"]
    def pending():
        rows = native(path, seat, path.parent.name)
        if rows_of(rows, "INPAIR_END") or rows_of(rows, "INPAIR_ERROR"):
            raise RuntimeError(f"P{seat} movement probe ended during a key operation")
        return rows
    def verify_foreground():
        check_owner()
        if not same_window(window) or foreground_window() != hwnd:
            raise RuntimeError(f"P{seat} movement window lost the foreground")

    receipt.update(seat=seat, key="W", pid=window["pid"], window_id=hwnd, title=window["title"],
                   ready_line=prompt["line"], os_events=[], focus={})
    if not activate_target(window, receipt["focus"], check_owner, restore=True):
        # Activate via a verified terrain pixel only during the movement prompt.
        with expose_card_window(window, receipt["focus"], check_owner):
            rect, point, actual = wt.RECT(), wt.POINT(), wt.POINT()
            checked(get_rect(hwnd, ct.byref(rect)))
            point.x, point.y = rect.right//2, rect.bottom//2
            checked(to_screen(hwnd, ct.byref(point)))
            checked(move_cursor(point.x, point.y))
            time.sleep(.12)
            checked(cursor_pos(ct.byref(actual)))
            check_owner()
            if (not same_window(window) or root_window(hit_window(actual), 2) != hwnd or
                    (actual.x, actual.y) != (point.x, point.y) or
                    rows_of(pending(), "INPAIR_KEY_RELEASE", seat=seat)):
                raise RuntimeError(f"P{seat} movement surface no longer ready")
            checked(send_mouse(1, ct.byref(Input(0, MouseInput(dwFlags=0x0002))), ct.sizeof(Input)))
            try:
                time.sleep(.12)
            finally:
                checked(send_mouse(1, ct.byref(Input(0, MouseInput(dwFlags=0x0004))), ct.sizeof(Input)))
            receipt["focus"]["activation_pixel"] = [point.x, point.y]
            time.sleep(.16)
    verify_foreground()
    if rows_of(pending(), "INPAIR_KEY_RELEASE", seat=seat):
        raise RuntimeError(f"P{seat} W-down prompt expired")
    scan = map_key(ord("W"), 0)
    if not scan:
        raise RuntimeError("Windows returned no scan code for W")
    receipt["down_foreground"] = foreground_window()
    send(Packet(1, InputData(key=KeyInput(scan=scan, flags=0x0008))), receipt, "down")
    try:
        deadline = time.monotonic()+30
        while time.monotonic()<deadline:
            verify_foreground()
            release = rows_of(pending(), "INPAIR_KEY_RELEASE", seat=seat, key="W")
            if len(release)==1:
                receipt["release_line"] = release[0]["line"]
                break
            time.sleep(.12)
        else:
            raise TimeoutError(f"P{seat} W-up prompt missing after movement fault")
    finally:
        receipt["up_foreground"] = foreground_window()
        send(Packet(1, InputData(key=KeyInput(scan=scan, flags=0x000A))), receipt, "up")


def click(path, seat, ready, attempt, check_owner, *, pending=None, accepted=None, button="left", window=None):
    window = window or game_windows().get(seat)
    if not window:
        raise RuntimeError(f"P{seat} has no visible game window")
    hwnd = window["hwnd"]
    owners = [item for item in holders(path) if (item["image"] or "").lower() == "game_x64h.exe"]
    if len(owners) != 1 or owners[0]["pid"] != window["pid"]:
        raise RuntimeError(f"P{seat} window and native log have different owners")
    attempt.update(window_id=hwnd, pid=window["pid"], title=window["title"])
    focus = attempt["focus"] = {}
    active = activate_target(window, focus, check_owner, restore=True)
    exposure = nullcontext() if active else expose_card_window(window, focus, check_owner)
    with exposure:
        click_card(path, seat, ready, attempt, check_owner, window, pending, accepted, button)


def click_card(path, seat, ready, attempt, check_owner, window, pending=None, accepted=None, button="left"):
    down, up = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010)}[button]
    hwnd = window["hwnd"]
    rect = wt.RECT()
    checked(get_rect(hwnd, ct.byref(rect)))
    width, height = rect.right, rect.bottom
    if width < 320 or height < 180:
        raise RuntimeError(f"P{seat} client rectangle unavailable")
    # The ready event supplies virtual screen pixels measured from the top left.
    # Account for a centred 16:9 game surface in a non-16:9 client area.
    vw, vh = float(ready["width"]), float(ready["height"])
    scale = min(width/vw, height/vh)
    x = round((width - vw*scale)/2 + float(ready["x"])*scale)
    y = round((height - vh*scale)/2 + float(ready["y"])*scale)
    point = wt.POINT(x, y)
    checked(to_screen(hwnd, ct.byref(point)))
    attempt.update(x=x, y=y, client_size=[width, height], screen_xy=[point.x, point.y])
    check_owner()
    ct.set_last_error(0)
    if not move_cursor(point.x, point.y):
        code = ct.get_last_error()
        detail = f"WinError {code}: {ct.FormatError(code).strip()}" if code else "Windows supplied no error code"
        raise RuntimeError(f"P{seat} SetCursorPos could not place the cursor on its foreground card at "
                           f"({point.x}, {point.y}); {detail}")
    time.sleep(.2)
    actual = wt.POINT()
    checked(cursor_pos(ct.byref(actual)))
    target = root_window(hit_window(actual), 2)
    attempt.update(cursor_xy=[actual.x, actual.y], hit_root=target)
    if target != hwnd or (actual.x, actual.y) != (point.x, point.y):
        raise RuntimeError(f"P{seat} card pixel is not exposed at the cursor")
    run = path.parent.name
    rows = native(path, seat, run)
    stages = rows_of(rows, "INPAIR_STAGE")
    if pending is not None:
        if not pending(rows):
            raise RuntimeError(f"P{seat} native input target is no longer pending")
    elif (not stages or stages[-1]["name"] != "card_open" or rows_of(rows, "INPAIR_END") or
            rows_of(rows, "CHOICE_INPUT_SENT", source=seat) or
            rows_of(rows, "CHOICE_INPUT_SYNC", source=seat, batch=ready["batch"], accepted=1)):
        raise RuntimeError(f"P{seat} first card is no longer pending")
    check_owner()
    checked(cursor_pos(ct.byref(actual)))
    if (not same_window(window) or (actual.x, actual.y) != (point.x, point.y)
            or root_window(hit_window(actual), 2) != hwnd):
        raise RuntimeError(f"P{seat} is no longer under the cursor before click")
    attempt["focus"]["before_card_click"] = foreground_window()
    attempt["timestamp"] = datetime.now(timezone.utc).isoformat()
    def send(flag):
        event = Input(0, MouseInput(dwFlags=flag))
        ct.set_last_error(0)
        accepted = send_mouse(1, ct.byref(event), ct.sizeof(Input))
        return {"accepted": accepted, "winerror": ct.get_last_error()}
    attempt["down"] = send(down)
    if not attempt["down"]["accepted"]:
        raise RuntimeError(f"P{seat} SendInput rejected {button}-down; Windows can reject lower-integrity input without setting an error")
    try:
        time.sleep(.12)  # Keep the button down across the game's native input poll.
    finally:
        attempt["up"] = send(up)
    attempt["success"] = bool(attempt["up"]["accepted"])
    if not attempt["success"]:
        raise RuntimeError(f"P{seat} SendInput rejected {button}-up")
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        rows = native(path, seat, run)
        receipts = accepted(rows) if accepted else rows_of(rows, "CHOICE_INPUT_SENT", source=seat, origin="ui", option=ready["option"])
        if len(receipts) == 1:
            sent = receipts[0]
            attempt["foreground"] = foreground_window()
            attempt["focus"]["after_card_click"] = attempt["foreground"]
            if attempt["foreground"] != hwnd:
                raise RuntimeError(f"P{seat} card UI replied but Windows did not confirm its foreground window")
            receipt = dict(before_count=0, after_count=1, line=sent["line"])
            receipt.update({key: sent[key] for key in ("option", "batch", "ground", "world_x", "world_y") if key in sent})
            attempt["native_receipt"] = receipt
            return
        time.sleep(.2)
    raise RuntimeError(f"P{seat} sent a Windows click without a corresponding native UI receipt")


def main(check_owner=lambda: None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Active maps/EntryMap/script/.log/<run GUID> folder")
    parser.add_argument("receipt", type=Path, help="New path for the per-seat Windows click receipt")
    args = parser.parse_args()
    if args.run.parent.name != ".log" or not re.fullmatch(r"[0-9a-f]{32}", args.run.name):
        parser.error("Supply one active .log/<run GUID> folder")
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    with args.receipt.open("x", encoding="utf-8") as receipt:
        receipt.write("{}\n")
    result = dict(run=args.run.name, method="win32_sendinput", clicks=[])
    try:
        set_dpi(-4)
        deadline = time.monotonic() + 180
        path, prompt = wait_for_card(args.run,1,deadline,allow_key=True)
        if prompt.get("event") == "INPAIR_KEY_READY":
            result["movement_keys"] = []
            for seat in (1,2):
                if seat == 2:
                    path, prompt = wait_for_card(args.run,seat,deadline,allow_key=True)
                if prompt.get("event") != "INPAIR_KEY_READY":
                    raise RuntimeError(f"P{seat} hardware W prompt missing")
                action = {}
                result["movement_keys"].append(action)
                hold_for_timeout(path,seat,prompt,action,check_owner)
                save(args.receipt,result)
                print(f"P{seat} foreground W released after native prompt",flush=True)
        for seat in (1, 2):
            path, ready = wait_for_card(args.run, seat, deadline)
            attempt = dict(seat=seat, slot=1, button="left", success=False)
            result["clicks"].append(attempt)
            click(path, seat, ready, attempt, check_owner)
            save(args.receipt, result)
            print(f"P{seat} first card confirmed by local Y3 UI", flush=True)
    except (OSError, ValueError, RuntimeError) as error:
        result["error"] = str(error)
        raise
    finally:
        save(args.receipt, result)


if __name__ == "__main__":
    main()

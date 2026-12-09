"""Observe only the single editor_game renderer already bound to its native player log."""
import ctypes as ct
from ctypes import wintypes as wt
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

from PIL import Image, ImageGrab, ImageStat
from performance_memory import (WINDOW_CALLBACK, enum_windows, foreground_window, get_rect,
                                is_minimized, is_visible, window_pid)
from y3_test_job import WM_CLOSE, api, post_message, user


get_class = api(user, "GetClassNameW", ct.c_int, wt.HWND, wt.LPWSTR, ct.c_int)
get_text = api(user, "GetWindowTextW", ct.c_int, wt.HWND, wt.LPWSTR, ct.c_int)
get_owner = api(user, "GetWindow", wt.HWND, wt.HWND, wt.UINT)
enum_children = api(user, "EnumChildWindows", wt.BOOL, wt.HWND, WINDOW_CALLBACK, wt.LPARAM)
control_id = api(user, "GetDlgCtrlID", ct.c_int, wt.HWND)
is_enabled = api(user, "IsWindowEnabled", wt.BOOL, wt.HWND)
is_window = api(user, "IsWindow", wt.BOOL, wt.HWND)
send_timeout = api(user, "SendMessageTimeoutW", wt.LPARAM, wt.HWND, wt.UINT, wt.WPARAM,
                   wt.LPARAM, wt.UINT, wt.UINT, ct.POINTER(ct.c_size_t))


def pid_of(hwnd):
    pid = wt.DWORD()
    window_pid(hwnd, ct.byref(pid))
    return pid.value


def describe(hwnd):
    title, cls, rect = ct.create_unicode_buffer(512), ct.create_unicode_buffer(128), wt.RECT()
    get_class(hwnd, cls, len(cls))
    get_text(hwnd, title, len(title))
    get_rect(hwnd, ct.byref(rect))
    return {"hwnd": int(hwnd), "pid": pid_of(hwnd), "class": cls.value, "title": title.value,
            "owner": get_owner(hwnd, 4) or 0, "size": [rect.right, rect.bottom],
            "visible": bool(is_visible(hwnd)), "minimized": bool(is_minimized(hwnd)),
            "enabled": bool(is_enabled(hwnd)), "foreground": foreground_window() == hwnd}


def windows_for(pid):
    found = []
    @WINDOW_CALLBACK
    def visit(hwnd, _):
        if pid_of(hwnd) == pid and is_visible(hwnd):
            found.append(describe(hwnd))
        return True
    enum_windows(visit, 0)
    return found


def children_of(dialog, pid):
    found = []
    @WINDOW_CALLBACK
    def visit(hwnd, _):
        if pid_of(hwnd) == pid and is_visible(hwnd):
            item = describe(hwnd)
            if item["class"].lower() in ("button", "static"):
                # GetWindowText does not retrieve control text across processes.
                label, result = ct.create_unicode_buffer(512), ct.c_size_t()
                if send_timeout(hwnd, 0x000D, len(label), ct.addressof(label), 2, 150, ct.byref(result)):
                    item["title"] = label.value
                item["id"] = control_id(hwnd)
                found.append(item)
        return True
    enum_children(dialog, visit, 0)
    return found


def exit_confirmation(dialog):
    controls = dialog["controls"]
    # The editor_game close dialog captured in T15-05 has this exact question and Yes/No pair.
    if dialog["title"] == "Y3" and [c["title"].strip() for c in controls
            if c["class"].lower()=="static" and c["title"].strip()] == ["确定退出？"]:
        buttons = [c for c in controls if c["class"].lower()=="button" and c["enabled"]]
        if len(buttons)==2 and {(c["id"],c["title"]) for c in buttons} == {(6,"是(&Y)"),(7,"否(&N)")}:
            return next(c for c in buttons if c["id"]==6)
    content = ' '.join([dialog["title"], *(c["title"] for c in dialog["controls"])]).lower()
    if not any(s in content for s in ("退出游戏","离开游戏","结束游戏","关闭游戏","退出当前游戏","退出试玩",
                                      "结束试玩","结束本次测试","退出本次测试","退出本局","结束本局",
                                      "quit game","exit game","exit the game","quit the game","leave the game")):
        return None
    labels = {"是","确定","确认","退出","确定退出","确认退出","退出游戏","离开游戏","yes","ok","exit","quit"}
    buttons = [c for c in dialog["controls"] if c["class"].lower() == "button" and c["enabled"]
               and c["id"] in (1, 6) and c["title"].lower().replace("&","").split("(")[0].strip() in labels]
    return buttons[0] if len(buttons) == 1 else None


class SoloExitWindow:
    def __init__(self, folder, pid, creation_filetime, log_file, *, suite="faultsave", seat=1):
        self.folder = Path(folder)/"exit-window"
        self.folder.mkdir()
        self.pid = pid
        self.main = None
        self.samples = []
        self.actions = []
        self.attempted = set()
        self.next_sample = 0
        self.proof = {"run": self.folder.parent.name, "suite": suite, "seat": seat, "pid": pid,
                      "creation_filetime": creation_filetime, "log_file": log_file,
                      "samples": self.samples, "actions": self.actions}
        self.save()

    def save(self):
        path = self.folder/"timeline.json"
        tmp = self.folder/"timeline.tmp"
        tmp.write_text(json.dumps(self.proof, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    def capture(self, item, name):
        if pid_of(item["hwnd"]) != self.pid or not is_visible(item["hwnd"]) or is_minimized(item["hwnd"]):
            return
        # Composited game pixels use Windows.Graphics.Capture. A native dialog uses PrintWindow.
        # Each attempt runs separately so a hung renderer cannot hold the supervisor.
        path = self.folder/(name+".png")
        methods = ("WGC", "PrintWindow") if item["title"] == "Y3" else ("PrintWindow",)
        for method in methods:
            try:
                command = [sys.executable,"-B",__file__,str(self.pid),str(item["hwnd"]),str(path),method]
                captured = subprocess.run(command,capture_output=True,timeout=2,check=True,
                                          creationflags=subprocess.CREATE_NO_WINDOW)
                item.update(json.loads(captured.stdout))
                item["image"] = path.name
                item["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                return
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                stderr = getattr(exc,"stderr",None)
                why = stderr.decode("utf-8",errors="replace").strip()[-1200:] if stderr else str(exc)
                item.setdefault("capture_errors", {})[method] = why

    def snapshot(self, label):
        windows = windows_for(self.pid)
        if self.main is None:
            candidates = [w for w in windows if w["title"] == "Y3" and w["owner"] == 0
                          and w["size"][0] >= 640 and w["size"][1] >= 360]
            if len(candidates) == 1:
                self.main = candidates[0]["hwnd"], candidates[0]["class"]
                self.proof["game_hwnd"],self.proof["game_class"] = self.main
        main = next((w for w in windows if self.main == (w["hwnd"],w["class"]) and w["title"]=="Y3"),None)
        dialogs = [w for w in windows if main and w["class"]=="#32770" and w["owner"]==main["hwnd"]]
        if main:
            self.capture(main, label+"-game")
        for i,dialog in enumerate(dialogs):
            dialog["controls"] = children_of(dialog["hwnd"], self.pid)
            self.capture(dialog, f"{label}-dialog{i+1}")
        anchor = None
        if self.main:
            handle, window_class = self.main
            anchor = {"hwnd":handle, "own_window_exists":False, "visible":False}
            if is_window(handle) and pid_of(handle)==self.pid:
                current = describe(handle)
                if current["class"]==window_class:
                    anchor.update(own_window_exists=True,visible=current["visible"],title=current["title"])
        self.samples.append({"label":label, "qpc_s":time.perf_counter(), "game_window":anchor, "windows":windows})
        self.save()
        return main, dialogs

    def inspect(self, call_qpc, still_owned):
        marks = (0,3,12,25,45,75)
        if self.next_sample >= len(marks) or time.perf_counter()-call_qpc < marks[self.next_sample]:
            return
        elapsed = marks[self.next_sample]
        self.next_sample += 1
        main, dialogs = self.snapshot(f"after-{elapsed:02d}")
        if not main or not still_owned():
            return
        if not self.actions or self.actions[-1]["action"] == "WM_CLOSE":
            for dialog in dialogs:
                button = exit_confirmation(dialog)
                if elapsed >= 3 and button and "BM_CLICK" not in self.attempted:
                    # Re-read ownership and dialog relationship immediately before requesting a click.
                    if (pid_of(button["hwnd"]) == self.pid and pid_of(dialog["hwnd"]) == self.pid
                            and get_owner(dialog["hwnd"],4) == main["hwnd"] and is_enabled(button["hwnd"])
                            and any(c["hwnd"]==button["hwnd"] and c["title"]==button["title"]
                                    for c in children_of(dialog["hwnd"], self.pid)) and still_owned()):
                        self.send("BM_CLICK", button["hwnd"], 0x00F5, dialog["hwnd"], button["title"])
                    return
        if elapsed >= 25 and not dialogs and "WM_CLOSE" not in self.attempted:
            current = describe(main["hwnd"])
            if (pid_of(main["hwnd"])==self.pid and self.main==(current["hwnd"],current["class"])
                    and current["title"]=="Y3" and current["visible"] and current["enabled"] and still_owned()):
                self.send("WM_CLOSE", main["hwnd"], WM_CLOSE, main["hwnd"], "Y3")

    def send(self, action, hwnd, message, parent, title):
        self.attempted.add(action)
        stamp = time.perf_counter()
        posted = bool(post_message(hwnd, message, 0, 0))
        self.actions.append({"action": action, "qpc_s": stamp, "hwnd": hwnd, "parent": parent,
                             "title": title, "posted": posted})
        self.save()

    def method(self):
        delivered = [a["action"] for a in self.actions if a["posted"]]
        if "WM_CLOSE" in delivered:
            return "verified_window_close_before_cleanup"
        if "BM_CLICK" in delivered:
            return "confirmed_native_dialog_before_cleanup"
        return "native_exit_observed_before_cleanup"


if __name__ == "__main__":
    pid, hwnd = int(sys.argv[1]), int(sys.argv[2])
    if pid_of(hwnd) != pid or not is_visible(hwnd) or is_minimized(hwnd):
        sys.exit(2)
    method = sys.argv[4]
    def save_picture(picture, qpc=None):
        if pid_of(hwnd) != pid:
            sys.exit(3)
        picture.save(sys.argv[3])
        print(json.dumps({"source":method, "rms_contrast":round(ImageStat.Stat(picture.convert("L")).stddev[0],2),
                          "frame_qpc_100ns":qpc}),flush=True)
    if method=="WGC":
        import importlib.util
        import sysconfig
        binding = Path(sysconfig.get_path("purelib"))/"windows_capture"/"windows_capture.pyd"
        spec = importlib.util.spec_from_file_location("windows_capture",binding)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        def frame_received(frame,size,width,height,stop,ticks):
            if width>0 and height>0 and ticks>0 and frame.bytes_per_row*height==size:
                with Image.frombytes("RGB",(width,height),frame.buffer_view(),"raw","BGRX",frame.bytes_per_row,1) as image:
                    save_picture(image,ticks)
                stop[0] = True
        capture = module.NativeWindowsCapture(frame_received,lambda:None,False,False,None,50,None,None,None,hwnd)
        capture.start()
    elif method=="PrintWindow":
        with ImageGrab.grab(window=hwnd) as image:
            save_picture(image)

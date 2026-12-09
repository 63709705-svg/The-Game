"""Run the native solo edge test and collect the first volley from only its own Windows game HWND."""
import argparse
from collections import deque
import ctypes as ct
from ctypes import wintypes as wt
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import sysconfig
import time

import numpy as np


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.path.insert(0, str(PROJECT / "playtest_assets"))
from multiplayer_present import holders
from solo_exit_window import windows_for, pid_of


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def log_window(logs, old, process):
    deadline = time.perf_counter()+120
    while time.perf_counter() < deadline and process.poll() is None:
        for run in logs.iterdir():
            if run.name in old or not re.fullmatch("[0-9a-f]{32}", run.name):
                continue
            for log in run.glob("lua_player01_*.log"):
                owners = [x for x in holders(log) if (x["image"] or "").lower() == "game_x64h.exe"]
                if len(owners) != 1:
                    continue
                owner = owners[0]
                wins = [w for w in windows_for(owner["pid"]) if w["owner"] == 0 and w["title"] == "Y3"
                        and not w["minimized"] and w["size"][0] >= 640 and w["size"][1] >= 360]
                if len(wins) == 1:
                    return log, owner, wins[0]["hwnd"]
        time.sleep(.12)
    raise RuntimeError("No unique new P1 log/game window before the launcher exited or timed out")


def client_crop(hwnd, w, h):
    user = ct.windll.user32
    window = wt.HWND(hwnd)
    rc, origin = wt.RECT(), wt.POINT()
    assert user.GetClientRect(window, ct.byref(rc)) and user.ClientToScreen(window, ct.byref(origin))
    cw, ch = rc.right, rc.bottom
    if (cw, ch) == (w, h):
        return 0, 0, cw, ch
    frame = wt.RECT()
    bounds = ct.windll.dwmapi.DwmGetWindowAttribute(window, 9, ct.byref(frame), ct.sizeof(frame))
    candidates = []
    if bounds == 0:
        candidates.append((frame.left, frame.top, frame.right, frame.bottom))
    assert user.GetWindowRect(window, ct.byref(frame))
    candidates.append((frame.left, frame.top, frame.right, frame.bottom))
    for l,t,r,b in candidates:
        if (r-l, b-t) == (w,h):
            x,y = origin.x-l, origin.y-t
            if 0 <= x <= w-cw and 0 <= y <= h-ch:
                return x,y,cw,ch
    raise RuntimeError(f"Unregistered WGC frame {w,h}, client {cw,ch}, window bounds {candidates}")


def capture(log, owner, hwnd, dest):
    binding = Path(sysconfig.get_path("purelib"))/"windows_capture"/"windows_capture.pyd"
    native = load_module("windows_capture", binding)
    recent, marks = deque(), {}
    deadline = time.perf_counter()+110
    diagnostics = dict(callbacks=0, stale=0, geometry_changes=0)
    marker = re.compile(rb"event=BOSS_EDGE_CAPTURE label=(barrage|barrage_held) counter_ns=(\d+)")
    offset, last_source, native_size, crop = 0, 0, None, None
    errors = []

    def receive(frame, size, w, h, stop, ticks):
        nonlocal offset, last_source, native_size, crop
        try:
            now = time.perf_counter()
            diagnostics["callbacks"] += 1
            if now > deadline or pid_of(hwnd) != owner["pid"]:
                stop[0] = True
                return
            with log.open("rb") as src:
                src.seek(offset)
                data = src.read()
                complete = data.rfind(b"\n")+1
                offset += complete
                for m in marker.finditer(data[:complete]):
                    marks[m[1].decode()] = int(m[2])/1e9
            if ticks <= last_source:
                diagnostics["stale"] += 1
                return
            if min(w,h) < 320 or size != frame.bytes_per_row*h:
                return
            if native_size != (w,h):
                crop = client_crop(hwnd,w,h)
                native_size = (w,h)
                diagnostics["geometry_changes"] += 1
            x,y,cw,ch = crop
            rows = np.rint(np.linspace(.64,.84,13)*ch).astype(int)
            arr = np.frombuffer(frame.buffer_view(), dtype=np.uint8).reshape(h, frame.bytes_per_row)
            bgra = arr[:, :w*4].reshape(h,w,4)
            strips = np.ascontiguousarray(bgra[y+rows, x:x+cw, 2::-1])
            recent.append((ticks, now, cw, ch, strips))
            last_source = ticks
            threshold = marks.get("barrage", ticks/1e7-3)-.45
            while recent and recent[0][0]/1e7 < threshold:
                recent.popleft()
            if "barrage" in marks and ticks/1e7 > marks["barrage"]+.52:
                stop[0] = True
        except Exception as exc:
            errors.append(str(exc))
            stop[0] = True

    stream = native.NativeWindowsCapture(receive, lambda: None, False, None, None, None, None, None, None, hwnd)
    stream.start()
    if errors or "barrage" not in marks or not recent:
        raise RuntimeError(f"Incomplete WGC capture. Errors {errors}, markers {marks}, callbacks {diagnostics}")
    mark = marks["barrage"]
    raw = [r for r in recent if -.35 <= r[0]/1e7-mark <= .5]
    if len(raw) < 2 or not raw[0][0]/1e7 < mark < raw[-1][0]/1e7:
        raise RuntimeError(f"WGC clock did not bracket the native warning: {mark}, {len(raw)} source frames")
    assert len({(r[2],r[3]) for r in raw}) == 1
    cw,ch = raw[0][2:4]
    rows = np.rint(np.linspace(.64,.84,13)*ch).astype(int)
    np.savez_compressed(dest/"逐帧原像素.npz", strips=np.stack([r[4] for r in raw]), rows=rows,
                        qpc=np.array([r[0] for r in raw], dtype=np.int64))
    details = dict(run=log.parent.name, owner=owner, hwnd=hwnd, native_size=native_size,
                   client_crop=crop, marks=marks, bindings=diagnostics,
                   frame_callback_qpc_s=[r[1] for r in raw], source="Windows.Graphics.Capture SystemRelativeTime, 100 ns")
    (dest/"窗口与时钟.json").write_text(json.dumps(details,ensure_ascii=False,indent=2), encoding="utf-8")


def analyze(dest):
    measure = load_module("fan", HERE/"复核原生九线.py")
    info = json.loads((dest/"窗口与时钟.json").read_text(encoding="utf-8"))
    log = dest/"P1.log"
    _,_,w,h = info["client_crop"]
    initial = measure.geometry_from_log(log,"barrage",h,w)[0]
    held = measure.geometry_from_log(log,"barrage_held",h,w)[0]
    with np.load(dest/"逐帧原像素.npz") as raw:
        rows = raw["rows"]
        base = rows[:, None]*initial[:,0]+initial[:,1]
        end = rows[:, None]*held[:,0]+held[:,1]
        positions = np.rint([base+(end-base)*f for f in np.linspace(0,1,21)]).astype(int)
        frames = []
        src = raw["qpc"]/1e7
        for i,(pixels,qpc) in enumerate(zip(raw["strips"], src)):
            mask = np.max(abs(pixels.astype(int)-[255,158,44]), axis=2) <= 24
            hits = np.zeros(positions.shape, dtype=bool)
            for dx in range(-4,5):
                hits |= mask[np.arange(len(rows))[None,:,None], np.clip(positions+dx,0,w-1)]
            counts = hits.sum(axis=1)
            best = int(np.argmax(counts.sum(axis=1)))
            counts = counts[best]
            lines = np.nonzero(counts >= 10)[0]+1
            frames.append(dict(qpc_100ns=int(raw["qpc"][i]), relative_ms=round(1000*(qpc-info["marks"]["barrage"]),3),
                               delta_ms=round(1000*(qpc-src[i-1]),3) if i else None,
                               pose_fraction=best/20, line_rows=counts.tolist(), visible_lines=lines.tolist()))
    first = next((i for i,f in enumerate(frames) if f["visible_lines"]),None)
    blank_before = any(not f["visible_lines"] for f in frames[:first]) if first is not None else False
    sizes = [f["delta_ms"] for f in frames[1:]]
    summary = dict(run=info["run"], criterion="orange within four native pixels at 10/13 separate ground rows", 
                   first_with_lines=frames[first] if first is not None else None, blank_observed_before=blank_before,
                   first_by_line_ms=[next((f["relative_ms"] for f in frames if n in f["visible_lines"]), None) for n in range(1,10)],
                   frame_gaps_ms=dict(median=round(float(np.median(sizes)),3), max=max(sizes)),
                   frames=frames)
    (dest/"首见顺序.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2), encoding="utf-8")
    print("First visible WGC sample:", summary["first_with_lines"], "gaps",summary["frame_gaps_ms"])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output", type=Path)
    ap.add_argument("--project", type=Path, default=PROJECT)
    ap.add_argument("--analyze", action="store_true")
    args = ap.parse_args()
    out = args.output.resolve()
    if args.analyze:
        analyze(out)
        return
    proj = args.project.resolve()
    logs = proj/"maps"/"EntryMap"/"script"/".log"
    logs.mkdir(exist_ok=True)
    out.mkdir(parents=True, exist_ok=False)
    before = {p.name for p in logs.iterdir()}
    ct.windll.user32.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
    cmd = ["powershell","-NoProfile","-ExecutionPolicy","Bypass","-File",str(proj/"Playtest.ps1"),
           "-Solo","-CheckBoss","-BossEdges","-GameCamera","-Capture"]
    process = subprocess.Popen(cmd, cwd=proj, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        log, owner, hwnd = log_window(logs,before,process)
        print("Bound",log.parent.name,owner["pid"],hwnd,flush=True)
        capture(log,owner,hwnd,out)
    finally:
        result = process.wait()
    shutil.copy2(log,out/"P1.log")
    analyze(out)
    if result:
        raise SystemExit(result)


if __name__ == "__main__":
    main()

"""Record only the supervised solo Y3 game HWND during the normal-speed shard pickup."""
from collections import deque
import ctypes
from io import BytesIO
import importlib.util
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys
import sysconfig
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from PIL import Image
from solo_exit_window import pid_of, windows_for


class ShardWindowRecording:
    def __init__(self, pid, run):
        self.folder = run / "shard-window"
        self.folder.mkdir()
        command = [sys.executable, "-B", str(Path(__file__).resolve()), str(pid), str(self.folder)]
        with (self.folder / "worker.log").open("wb") as log:
            self.process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                            creationflags=subprocess.CREATE_NO_WINDOW)

    def finish(self):
        if self.process.poll() is None:
            (self.folder / "stop").touch()
        try:
            result = self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=5)
            result = 1
        if result or not (self.folder / "frames.json").is_file():
            print("Solo window capture unavailable; see", self.folder / "worker.log", flush=True)


def capture(pid, folder):
    binding = Path(sysconfig.get_path("purelib")) / "windows_capture" / "windows_capture.pyd"
    spec = importlib.util.spec_from_file_location("windows_capture", binding)
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    for _ in range(320):
        windows = [w for w in windows_for(pid) if w["title"] == "Y3" and w["owner"] == 0
                   and w["size"][0] >= 640 and w["size"][1] >= 360 and not w["minimized"]]
        if len(windows) == 1:
            break
        if (folder / "stop").exists():
            raise RuntimeError("Y3 exited before its renderer was bound")
        time.sleep(.15)
    else:
        raise RuntimeError("No unique renderer for the supervised Y3 PID")
    hwnd = windows[0]["hwnd"]
    print(f"Bound Y3 PID={pid} HWND={hwnd}", flush=True)
    frames = deque()
    marker = re.compile(rb"event=SHARDSOLO_LIVE stage=(drop|arrival) id=(\S+) counter_ns=(\d+)")
    marks = {}
    last_tick = next_poll = 0
    log = None
    offset = 0
    deltas = []
    counts = {"callback":0,"clock_outside_3s":0,"bad_stride":0,"accepted":0}

    def received(frame, size, width, height, stop, ticks):
        nonlocal last_tick, next_poll, log, offset
        counts["callback"] += 1
        if pid_of(hwnd) != pid or (folder / "stop").exists():
            stop[0] = True
            return
        now = time.perf_counter()
        if now >= next_poll:
            next_poll = now + .16
            if log is None:
                log = next(folder.parent.glob("lua_player01_*.log"), None)
            if log is not None:
                with log.open("rb") as f:
                    f.seek(offset)
                    chunk = f.read()
                end = chunk.rfind(b"\n")+1
                offset += end
                for m in marker.finditer(chunk[:end]):
                    marks[m[1].decode()] = (m[2].decode(), int(m[3])/1e9)
        if ticks <= last_tick or ticks-last_tick < 120000 or width < 320 or height < 180:
            return
        delta=now-ticks/1e7
        deltas.append(delta)
        if abs(delta)>=3:
            counts["clock_outside_3s"]+=1
            return
        if size != frame.bytes_per_row*height:
            counts["bad_stride"]+=1
            return
        counts["accepted"]+=1
        last_tick = ticks
        with Image.frombytes("RGB",(width,height),frame.buffer_view(),"raw","BGRX",frame.bytes_per_row,1) as image:
            image.thumbnail((1280,720), Image.Resampling.BILINEAR)
            data = BytesIO()
            image.save(data, "JPEG", quality=92)
        frames.append((ticks,now,data.getvalue()))
        first_to_keep=marks["drop"][1]-.5 if "drop" in marks else ticks/1e7-13
        while frames and frames[0][0]/1e7 < first_to_keep:
            frames.popleft()
        if "arrival" in marks and ticks/1e7 >= marks["arrival"][1]+.55:
            stop[0] = True

    # WGC may omit its optional MinimumUpdateInterval property on Windows 10.
    # Use compositor delivery and throttle using actual frame timestamps above.
    stream = native.NativeWindowsCapture(received, lambda: None, False, None, None, None, None, None, None, hwnd)
    stream.start()
    debug={"counts":counts,"clock_offsets_ms":[round(1000*d,3) for d in deltas],
           "source_first_s":frames[0][0]/1e7 if frames else None,"source_last_s":frames[-1][0]/1e7 if frames else None,
           "median_clock_offset_ms":round(1000*statistics.median(deltas),3) if deltas else None,"markers":marks}
    (folder/"capture-diagnostics.json").write_text(json.dumps(debug,indent=2),encoding="utf-8")
    if set(marks) != {"drop","arrival"} or marks["drop"][0] != marks["arrival"][0]:
        raise RuntimeError(f"Window recording did not span one complete real-time shard: {marks}")
    rows = []
    first,last = marks["drop"][1]-.25, marks["arrival"][1]+.50
    for ticks,callback,pixels in frames:
        if first <= ticks/1e7 <= last:
            name = f"wgc_{ticks}.jpg"
            (folder/name).write_bytes(pixels)
            rows.append({"file":name,"qpc_100ns":ticks,"callback_qpc_s":callback})
    if not rows or rows[0]["qpc_100ns"]/1e7 > first+.15 or rows[-1]["qpc_100ns"]/1e7 < last-.15:
        raise RuntimeError(f"Window capture incomplete: {len(rows)} frames in {first}..{last}")
    index = {"run":folder.parent.name,"pid":pid,"hwnd":hwnd,"window_title":"Y3","time_scale":1,
             "source":"Windows.Graphics.Capture HWND SystemRelativeTime (QPC 100 ns)",
             "shard":marks["drop"][0],"drop_qpc":marks["drop"][1],"arrival_qpc":marks["arrival"][1],"frames":rows}
    (folder/"frames.json").write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"Captured {len(rows)} original game window frames",flush=True)


if __name__ == "__main__":
    capture(int(sys.argv[1]),Path(sys.argv[2]))

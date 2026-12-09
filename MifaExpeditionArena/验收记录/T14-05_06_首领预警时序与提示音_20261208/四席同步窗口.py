"""Observe a single seat's native Y3 window in an already-running four-client room."""
import argparse
from collections import deque
import ctypes
import importlib.util
import json
from pathlib import Path
import re
import sysconfig
import time

import numpy as np


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def bind(helper, logs, seat):
    limit = time.perf_counter() + 100
    while time.perf_counter() < limit:
        for log in logs.glob(f"lua_player{seat:02}_*.log"):
            owners = [p for p in helper.holders(log) if (p["image"] or "").lower() == "game_x64h.exe"]
            if len(owners) != 1:
                continue
            pid = owners[0]["pid"]
            wins = [w for w in helper.windows_for(pid) if not w["owner"] and not w["minimized"]
                    and w["size"][0] >= 640 and w["size"][1] >= 360]
            if len(wins) == 1:
                return log, pid, wins[0]["hwnd"]
        time.sleep(.15)
    raise RuntimeError(f"No unique window bound to the P{seat} log")


def observe(helper, log, pid, hwnd, seat):
    binding = Path(sysconfig.get_path("purelib")) / "windows_capture" / "windows_capture.pyd"
    native = module("windows_capture", binding)
    frames, marks = deque(), {}
    until = time.perf_counter() + 300
    size, crop, offset = None, None, 0
    errors = []
    clock = re.compile(fr"event=ART_FAN_LAYERS label=(\w+) viewer={seat} [^\r\n]*?time_ns=(\d+)".encode())

    def receive(frame, length, width, height, stop, ticks):
        nonlocal size, crop, offset
        try:
            if time.perf_counter() > until or helper.pid_of(hwnd) != pid:
                stop[0] = True
                return
            with log.open("rb") as source:
                source.seek(offset)
                chunk = source.read()
            count = chunk.rfind(b"\n") + 1
            offset += count
            for match in clock.finditer(chunk[:count]):
                marks[match[1].decode()] = int(match[2]) / 1e9
            release = re.search(rb"event=ART_PRESENT_REFERENCE color=off qpc_ns=(\d+)",chunk[:count])
            if release:
                marks["released"] = int(release[1]) / 1e9
            if min(width, height) < 320 or length != frame.bytes_per_row * height:
                return
            if size != (width, height):
                size = width, height
                crop = helper.client_crop(hwnd, width, height)
                frames.clear()
            if frames and ticks <= frames[-1][0]:
                return
            x, y, w, h = crop
            rows = np.rint(np.linspace(.64, .84, 13) * h).astype(int)
            pixels = np.frombuffer(frame.buffer_view(), dtype=np.uint8).reshape(height, frame.bytes_per_row)
            bgra = pixels[:, :4 * width].reshape(height, width, 4)
            frames.append((ticks, np.ascontiguousarray(bgra[y + rows, x:x + w, 2::-1])))
            cutoff = marks.get("danger_mix", ticks / 1e7 - 4) - .9
            while frames and frames[0][0] / 1e7 < cutoff:
                frames.popleft()
            if "released" in marks and ticks / 1e7 > marks["released"]+.2:
                stop[0] = True
        except Exception as exc:
            errors.append(str(exc))
            stop[0] = True

    native.NativeWindowsCapture(receive, lambda: None, False, None, None, None, None, None, None, hwnd).start()
    if errors or "danger_mix" not in marks or len(frames) < 2:
        raise RuntimeError(f"Incomplete samples: {errors}, {len(frames)} frames, markers {marks}")
    return frames, crop, marks


def positions(log, width, height, rows):
    labels = {"danger_mix": [], "fan1_t2": [], "fan1_t5": [], "fan1_t12": []}
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if "event=ART_FAN_PIXELS " not in line:
            continue
        fields = dict(re.findall(r"(\w+)=([^\s]+)", line))
        if fields["label"] not in labels:
            continue
        for segment in fields["points"].split("|"):
            x1, y1, x2, y2 = map(float, segment.split(","))
            x1, x2 = np.array([x1, x2]) * width / int(fields["width"])
            y1, y2 = height - np.array([y1, y2]) * height / int(fields["height"])
            labels[fields["label"]].append(x1 + (rows-y1) * (x2-x1) / (y2-y1))
    poses = [np.array(lines).T for lines in labels.values() if len(lines) == 9]
    if not poses:
        raise ValueError("Missing three-lane world projection")
    samples = [poses[0]]
    for a, b in zip(poses, poses[1:]):
        samples.extend(a + t*(b-a) for t in np.linspace(.1, 1, 10))
    return np.rint(samples).astype(int)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_log_dir", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seat", type=int, choices=(1, 2, 3, 4), default=1)
    args = parser.parse_args()
    old = Path(__file__).resolve().parent.parent / "T14-05_06_首领弹路复测_20261208"
    helper = module("window_helpers", old / "首拍窗口复核.py")
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    log, pid, hwnd = bind(helper, args.run_log_dir, args.seat)
    frames, crop, marks = observe(helper, log, pid, hwnd, args.seat)
    _, _, width, height = crop
    rows = np.rint(np.linspace(.64, .84, 13) * height).astype(int)
    xs = positions(log, width, height, rows)
    summaries = []
    for tick, pixels in frames:
        mask = np.max(abs(pixels.astype(int) - [255, 158, 44]), axis=2) <= 24
        hits = np.zeros(xs.shape, dtype=bool)
        for dx in range(-4, 5):
            hits |= mask[np.arange(len(rows))[None, :, None], np.clip(xs+dx, 0, width-1)]
        counts = hits.sum(axis=1)
        best = counts[np.argmax(counts.sum(axis=1))]
        summaries.append(dict(ms=round(1000 * (tick / 1e7 - marks["danger_mix"]), 3),
                              rows=best.tolist(), lines=int(np.count_nonzero(best >= 10))))
    args.output.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(args.output / "窗口石地原像素.npz", rows=rows, ticks=[f[0] for f in frames],
                        strips=np.stack([f[1] for f in frames]))
    info = dict(run=log.parent.name, seat=args.seat, pid=pid, hwnd=hwnd, crop=crop, marks=marks,
                rule="Within four pixels on ten of thirteen sampled ground rows", frames=summaries)
    (args.output / "窗口首见.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print("First visible:", next((f for f in summaries if f["lines"]), None))


if __name__ == "__main__":
    main()

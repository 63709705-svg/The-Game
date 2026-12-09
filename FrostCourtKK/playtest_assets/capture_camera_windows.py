"""Capture the two Y3 client HWNDs without activation and select paired source-timed stage frames."""

import argparse
import ctypes as ct
from ctypes import wintypes as wt
import hashlib
import importlib.util
import os
import sys
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from PIL import Image, ImageDraw, ImageFont, ImageStat
from collect_present import process_name
from multiplayer_present import holders, window_state
from performance_memory import enum_windows, is_visible, WINDOW_CALLBACK, window_pid


USER = ct.WinDLL("user32")
USER.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ct.c_int]
STAGES = ["split_ns", "push_ns", "push_ew", "retreat_ew"]


def game_windows():
    windows = {}
    @WINDOW_CALLBACK
    def visit(hwnd, _):
        if not is_visible(hwnd):
            return True
        title = ct.create_unicode_buffer(512)
        USER.GetWindowTextW(hwnd, title, len(title))
        match = re.search(r"【玩家([12])】的游戏窗", title.value)
        if match:
            seat = int(match[1])
            owner = wt.DWORD()
            window_pid(hwnd, ct.byref(owner))
            if (process_name(owner.value) or "").lower() == "game_x64h.exe":
                windows[seat] = {"hwnd": int(hwnd), "pid": owner.value, "title": title.value}
        return True
    enum_windows(visit, 0)
    return windows


def native_worker(folder, seat, hwnd, binding):
    # The published native wrapper retains the WGC SystemRelativeTime for each mapped surface.
    USER.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
    spec = importlib.util.spec_from_file_location("windows_capture", binding)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    last = 0
    with (folder / f"P{seat}_frames.jsonl").open("w", encoding="utf-8") as log:
        def received(frame, size, width, height, stop, ticks):
            nonlocal last
            received_s = time.perf_counter()
            if ticks <= last or ticks - last < 2_000_000:
                return
            last = ticks
            if width < 64 or height < 64:
                return
            stride = int(frame.bytes_per_row)
            if stride * height != size:
                raise RuntimeError("Unexpected native row pitch")
            image = Image.frombytes("RGB", (width, height), frame.buffer_view(), "raw", "BGRX", stride, 1)
            dest = folder / f"P{seat}_{ticks}.png"
            tmp = dest.with_suffix(".writing")
            image.save(tmp, format="PNG", compress_level=1)
            os.replace(tmp, dest)
            log.write(json.dumps({"qpc_s": ticks / 1e7, "native_ticks": ticks, "callback_qpc_s": received_s,
                                  "size": [width,height], "file": dest.name}) + "\n")
            log.flush()
        native = module.NativeWindowsCapture(received, lambda: None, False, False, None, 150, None, None, None, hwnd)
        native.start()


def start_window(folder, seat, info, binding):
    cmd = [sys.executable, "-u", __file__, "--native-worker", str(folder), str(seat), str(info["hwnd"]), str(binding)]
    with (folder / f"P{seat}_capture.log").open("wb") as err:
        return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=err, stderr=err,
                                creationflags=subprocess.CREATE_NO_WINDOW)


def matching_run(logs, after):
    for run in sorted(logs.iterdir(), key=lambda r: r.stat().st_mtime, reverse=True):
        if not run.is_dir() or run.stat().st_ctime < after - 5:
            continue
        first = next(run.glob("lua_player01_*.log"), None)
        if first:
            with first.open("rb") as f:
                f.seek(max(0, first.stat().st_size - 120000))
                if b"event=CAMPAIR_" in f.read():
                    return run


def telemetry(log, expected_run, seat):
    samples, captures = {}, {}
    with log.open(encoding="utf-8-sig", errors="replace") as src:
        for line in src:
            if "event=CAMPAIR_SAMPLE " not in line and "event=CAMPAIR_CAPTURE " not in line:
                continue
            row = dict(re.findall(r"(\w+)=([^\s]+)", line))
            if row["run"] != expected_run or int(row["client"]) != seat:
                raise ValueError("Game event run or seat does not match its log.")
            row["qpc_s"] = int(row["counter_ns"]) / 1e9
            table = samples if row["event"] == "CAMPAIR_SAMPLE" else captures
            table.setdefault(row["stage"], []).append(row)
    return samples, captures


def frame_inventory(folder, seat, start, end):
    rows = [json.loads(line) for line in (folder / f"P{seat}_frames.jsonl").read_text().splitlines()]
    good = [(r["qpc_s"], folder/r["file"]) for r in rows
            if start - 2 <= r["qpc_s"] <= end + 2 and abs(r["qpc_s"] - r["callback_qpc_s"]) < 3]
    if not good:
        raise RuntimeError(f"P{seat} returned no native WGC time stamps on the host clock: {rows[:1]}")
    return good


def select(run, mapping, folder, out, begin, finish):
    entries = []
    for seat, info in sorted(mapping.items()):
        samples, captures = telemetry(run / info["log"], run.name, seat)
        frames = frame_inventory(folder, seat, begin, finish)
        for stage in STAGES:
            events = samples[stage]
            target = (captures.get(stage) or [events[round(.72 * (len(events)-1))]])[0]["qpc_s"]
            start, end = events[0]["qpc_s"], events[-1]["qpc_s"]
            possible = [(abs(t - target), t, f) for t, f in frames if start <= t <= end]
            if not possible:
                raise ValueError(f"No P{seat} frame within {stage}.")
            delta, qpc, file = min(possible)
            event = min(events, key=lambda row: abs(row["qpc_s"] - qpc))
            with Image.open(file) as im:
                im.load()
                width, height = im.size
                preview = im.resize((128, 72)).convert("RGB")
                sd = ImageStat.Stat(preview).stddev
                colors = len(preview.getcolors(preview.width * preview.height))
                if width < 640 or height < 360 or max(sd) < 8 or colors < 70:
                    raise ValueError(f"P{seat} {stage}: nearly blank image, {im.size}, {sd}, {colors}")
            filename = f"{stage}_P{seat}.png"
            shutil.copy2(file, out / filename)
            entries.append({"seat": seat, "stage": stage, "filename": filename, "width": width, "height": height,
                            "window_frame_qpc_s": qpc, "target_qpc_s": target, "target_error_ms": round(delta*1000, 2),
                            "sample_error_ms": round(abs(qpc-event['qpc_s'])*1000, 2), "nearest_native_sample": event,
                            "thumbnail_rgb_stddev": [round(x, 2) for x in sd], "thumbnail_colors": colors,
                            "sha256": hashlib.sha256(file.read_bytes()).hexdigest()})
    for stage in STAGES:
        pair = [r for r in entries if r["stage"] == stage]
        if pair[0]["sha256"] == pair[1]["sha256"]:
            raise ValueError(f"Both HWNDs produced the same {stage} image.")
    export = {"run": run.name, "capture": "Windows.Graphics.Capture item created for the verified HWND",
              "timebase": "Direct WGC SystemRelativeTime in 100 ns QPC ticks, checked against Python QPC at the native mapped-frame callback",
              "mapping": mapping, "frames": entries}
    (out / "窗口取证索引.json").write_text(json.dumps(export, ensure_ascii=False, indent=2), encoding="utf-8")
    return export


def overview(out, dest):
    sheet = Image.new("RGB", (1456, 920), "#182326")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 25)
    panels = [("push_ns_P1.png", "P1 北侧抵墙"), ("push_ns_P2.png", "P2 南侧抵墙"),
              ("push_ew_P1.png", "P1 东侧抵墙"), ("push_ew_P2.png", "P2 西侧抵墙")]
    for index, (path, text) in enumerate(panels):
        x = 16 + (index % 2) * 720
        y = 16 + (index // 2) * 452
        draw.text((x + 4, y), text, font=font, fill="#f0f5f2")
        with Image.open(out / path) as img:
            img.thumbnail((704, 396), Image.Resampling.LANCZOS)
            sheet.paste(img, (x + (704 - img.width) // 2, y + 40 + (396 - img.height) // 2))
    sheet.save(dest, format="JPEG", quality=89, progressive=True, optimize=True)


def collect(logs, out, timeout, binding):
    begin, wall = time.perf_counter(), time.time()
    deadline = begin + timeout
    out.mkdir(parents=True, exist_ok=True)
    if (out / "窗口取证索引.json").exists():
        raise FileExistsError("Use a new output directory for each run.")
    keep = tempfile.TemporaryDirectory(prefix="y3_camera_windows_", delete=False)
    with keep as temp:
        folder = Path(temp)
        mapping, procs, run = {}, {}, None
        print(f"ARMED: waiting for seat-titled game windows; temporary frame store {folder}", flush=True)
        try:
            while time.perf_counter() < deadline:
                windows = game_windows()
                for seat, info in windows.items():
                    if seat not in mapping:
                        mapping[seat] = info
                        procs[seat] = start_window(folder, seat, info, binding)
                        print("Capturing", seat, info["pid"], info["hwnd"], flush=True)
                if mapping and run is None:
                    run = matching_run(logs, wall)
                if run is not None:
                    for seat, info in mapping.items():
                        if "log" in info:
                            continue
                        log = next(run.glob(f"lua_player{seat:02d}_*.log"), None)
                        if log:
                            owners = [o for o in holders(log) if (o["image"] or "").lower() == "game_x64h.exe"]
                            if len(owners) == 1 and owners[0]["pid"] == info["pid"]:
                                info.update(log=log.name, process_start_filetime=owners[0]["process_start_filetime"],
                                            initial_window_state=window_state(info["pid"]))
                    if len(mapping) == 2 and all("log" in x for x in mapping.values()):
                        if not windows:
                            break
                        last = run / mapping[1]["log"]
                        with last.open("rb") as f:
                            f.seek(max(0, last.stat().st_size - 90000))
                            if b"event=CAMPAIR_END " in f.read():
                                time.sleep(.5)
                                break
                for seat, proc in procs.items():
                    if proc.poll() is not None and seat in windows:
                        tail = (folder / f"P{seat}_capture.log").read_text(errors="replace")[-1400:]
                        raise RuntimeError(f"WGC exited while window active: {seat} {tail}")
                time.sleep(.16)
        finally:
            for proc in procs.values():
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=5)
            for seat in procs:
                source = folder / f"P{seat}_capture.log"
                shutil.copy2(source, out / source.name)
                trace = folder / f"P{seat}_frames.jsonl"
                if trace.is_file():
                    shutil.copy2(trace, out / trace.name)
        if run is None or len(mapping) != 2 or any("log" not in x for x in mapping.values()):
            raise RuntimeError(f"Seat log/handle mapping unavailable: {run} {mapping}")
        result = select(run, mapping, folder, out, begin, time.perf_counter())
        print(f"{run.name}: {len(result['frames'])} retained full-size frames.", flush=True)
    keep.cleanup()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--overview"]:
        overview(Path(sys.argv[2]), Path(sys.argv[3]))
        raise SystemExit(0)
    if sys.argv[1:2] == ["--native-worker"]:
        native_worker(Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), Path(sys.argv[5]))
        raise SystemExit(0)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--binding", type=Path, required=True, help="Path to windows-capture 2.0.1 native Windows wheel extension")
    args = parser.parse_args()
    collect(args.logs, args.output, args.timeout, args.binding)

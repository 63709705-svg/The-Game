"""Collect per-Present events through the installed NVIDIA public FrameView SDK.

The vendor's public pipe example (case 6) captures for ten seconds. Start a new
reader every seven seconds, then deduplicate on process, swap chain and QPC.
The output retains the original SDK interval even if an event was missed; the
analysis compares it with successive QPC timestamps to measure actual coverage.
Create an empty stop_present file in the output directory to finish early and
allow the current readers to flush their last samples.
"""

import argparse
import csv
import ctypes
from ctypes import wintypes
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import time


SDK = Path("C:/Program Files/NVIDIA Corporation/FrameViewSDK/SDK/FvSDKTestClient_Public.exe")
FIELDS = ["ProcessId", "SwapChainAddress", "QpcTime", "MsBetweenPresents",
          "MsBetweenDisplayChange", "MsPCLatency"]
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel.OpenProcess.restype = wintypes.HANDLE
kernel.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel.CloseHandle.argtypes = [wintypes.HANDLE]


def process_name(pid):
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    try:
        path = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(path))
        if kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            return Path(path.value).name
    finally:
        kernel.CloseHandle(handle)


def qpc_anchor():
    ticks, freq = ctypes.c_int64(), ctypes.c_int64()
    kernel.QueryPerformanceFrequency(ctypes.byref(freq))
    before = time.time_ns()
    kernel.QueryPerformanceCounter(ctypes.byref(ticks))
    after = time.time_ns()
    return dict(qpc=ticks.value, frequency_hz=freq.value, unix_ns=(before+after)//2,
                wall_clock_bracket_ns=after-before)


def frame_identity(row):
    """A truncated SDK stream can still contain complete frames before or after a partial row."""
    if any(row.get(field) is None for field in ('ProcessId', 'SwapChainAddress', 'QpcTime', 'MsBetweenPresents')):
        return None
    try:
        pid, qpc = int(row['ProcessId']), int(row['QpcTime'])
        chain = int(row['SwapChainAddress'], 16)
        interval = float(row['MsBetweenPresents'])
    except (ValueError, TypeError):
        return None
    if pid <= 0 or qpc <= 0 or chain <= 0 or not math.isfinite(interval) or interval < 0:
        return None
    return pid, qpc


def record(args):
    args.output.mkdir(parents=True, exist_ok=True)
    raw = args.output / "present.csv"
    starts = args.output / "frame_capture.json"
    if raw.exists() or starts.exists():
        raise SystemExit("Choose a new output directory for each capture.")
    capture = {"provider": str(SDK), "source": "NVIDIA FrameView SDK public per-frame pipe",
               "target": args.name, "pid_filter": args.pid, "excluded": args.exclude_pid, "clock_start": qpc_anchor(),
               "chunks": []}
    if args.seat_map:
        capture["seat_map"] = args.seat_map.name
    def save_status():
        staged = starts.with_suffix(".tmp")
        staged.write_text(json.dumps(capture, indent=2), encoding="utf-8")
        # A simultaneous Windows CSV monitor may briefly hold the JSON without delete sharing.
        for attempt in range(20):
            try:
                os.replace(staged, starts)
                return
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(.025)

    save_status()
    end = time.monotonic()+args.seconds
    next_window = 0.0
    active = []
    seen = set()
    known = {}
    selected = set()
    latest_qpc = 0
    with tempfile.TemporaryDirectory(prefix="y3_frameview_") as temporary, raw.open(
        "x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(FIELDS)
        stream.flush()
        try:
            while time.monotonic() < end or active:
                now = time.monotonic()
                stopping = now >= end or (args.output / "stop_present").exists()
                if args.stop_failed_provider_with_dxgi and not seen and len(capture['chunks']) >= 2:
                    recent=capture['chunks'][-2:]
                    if all((c['exit_code'] & 0xffffffff)==0xc0000409 and not c['rows'] for c in recent):
                        armed=args.output/'seat-present-armed.json'
                        if armed.is_file() and args.seat_map and args.seat_map.is_file():
                            receipt=json.loads(armed.read_text(encoding='utf-8'))
                            mapping=json.loads(args.seat_map.read_text(encoding='utf-8'))
                            expected={owner['pid'] for owner in mapping['seats'].values()}
                            if len(expected)==4 and receipt['run']==mapping['run'] and set(receipt['pids'])==expected:
                                capture['stopped_failed_provider']='two consecutive 0xc0000409 readers with no frames; independent four-seat DXGI trace armed'
                                stopping=True
                if stopping and not active:
                    break
                if not stopping and now >= next_window:
                    folder = Path(tempfile.mkdtemp(dir=temporary))
                    reader_qpc=time.perf_counter()
                    proc = subprocess.Popen([str(SDK), "--test_case", "6"], cwd=folder,
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                            creationflags=subprocess.CREATE_NO_WINDOW)
                    active.append((proc, folder, now,reader_qpc))
                    next_window = now+7
                for probe in active.copy():
                    proc, folder, started,reader_qpc = probe
                    if proc.poll() is None:
                        if now-started > 35:
                            proc.kill()
                        continue
                    files = list(folder.glob("FvSDKPerFrameStream*.csv"))
                    chunk = {"exit_code":proc.returncode, "rows":0, "unique":0, "overlap":0, "malformed_rows":0,
                             "reader_start_monotonic_s":started, "reader_finished_observed_monotonic_s":now,
                             "reader_start_qpc_s":reader_qpc, "reader_finished_observed_qpc_s":time.perf_counter()}
                    seat_bind_qpc = None
                    if args.seat_map:
                        seats = json.loads(args.seat_map.read_text(encoding="utf-8"))["seats"] if args.seat_map.is_file() else {}
                        hz = capture["clock_start"]["frequency_hz"]
                        seat_bind_qpc = {v["pid"]: round(v["bound_qpc_s"] * hz) for v in seats.values()}
                    for path in files:
                        with path.open(encoding="utf-8-sig",newline="") as source:
                            for row in csv.DictReader(source):
                                key_fields = frame_identity(row)
                                if key_fields is None:
                                    chunk['malformed_rows'] += 1
                                    continue
                                pid, qpc = key_fields
                                if pid in args.exclude_pid or (args.pid and pid != args.pid):
                                    continue
                                if seat_bind_qpc is not None:
                                    # The supervisor holds the original process handle from seat binding through flush.
                                    if pid not in seat_bind_qpc or qpc < seat_bind_qpc[pid]:
                                        continue
                                elif not args.pid:
                                    if pid not in known:
                                        known[pid] = process_name(pid)
                                    if (known[pid] or "").lower() != args.name.lower():
                                        continue
                                selected.add(pid)
                                key = (pid,row["SwapChainAddress"],qpc)
                                chunk["rows"] += 1
                                if key in seen:
                                    chunk["overlap"] += 1
                                    continue
                                seen.add(key)
                                latest_qpc = max(latest_qpc, qpc)
                                writer.writerow([row.get(field) for field in FIELDS])
                                chunk["unique"] += 1
                        path.unlink()
                    stream.flush()
                    capture["chunks"].append(chunk)
                    capture["sampled_pids"] = sorted(selected)
                    capture["unique_events"] = len(seen)
                    capture["last_event_qpc"] = latest_qpc
                    save_status()
                    active.remove(probe)
                time.sleep(0.1)
        finally:
            for proc, _, _, _ in active:
                proc.kill()
                proc.wait()
            capture["clock_end"] = qpc_anchor()
            save_status()
    print(f"{len(seen)} unique Present events from {sorted(selected)}.",flush=True)
    if not seen:
        raise SystemExit(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--name",default="Game_x64h.exe")
    parser.add_argument("--pid",type=int)
    parser.add_argument("--seat-map",type=Path,help="Accept only renderers bound to this run's native seat logs.")
    parser.add_argument('--stop-failed-provider-with-dxgi',action='store_true',
                        help='Stop empty SDK readers that repeatedly crash once the independent four-seat DXGI trace is armed.')
    parser.add_argument("--exclude-pid",type=int,action="append", default=[],
                        help="Ignore an earlier test client when pre-arming the next run.")
    parser.add_argument("--seconds",type=float,default=780)
    record(parser.parse_args())

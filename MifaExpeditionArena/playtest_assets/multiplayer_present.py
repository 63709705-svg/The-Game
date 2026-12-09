"""Map each open Y3 player log to its owning renderer and analyze its native QPC load windows."""

import argparse
from collections import Counter, defaultdict
import csv
import ctypes as ct
from ctypes import wintypes as wt
import json
from pathlib import Path
import re
import time

from collect_present import process_name
from summarize_present import summarize
from performance_memory import enum_windows, foreground_window, get_rect, is_minimized, is_visible
from performance_memory import set_dpi, WINDOW_CALLBACK, window_pid


class UniqueProcess(ct.Structure):
    _fields_ = [("pid", wt.DWORD), ("created", wt.FILETIME)]


class ProcessInfo(ct.Structure):
    _fields_ = [("process", UniqueProcess), ("app", wt.WCHAR * 256), ("service", wt.WCHAR * 64),
                ("type", ct.c_int), ("status", wt.ULONG), ("terminal_session", wt.DWORD),
                ("restartable", wt.BOOL)]


rm = ct.WinDLL("rstrtmgr")
rm.RmStartSession.argtypes = [ct.POINTER(wt.DWORD), wt.DWORD, wt.LPWSTR]
rm.RmRegisterResources.argtypes = [wt.DWORD, wt.UINT, ct.POINTER(wt.LPCWSTR), wt.UINT,
                                   ct.POINTER(UniqueProcess), wt.UINT, ct.POINTER(wt.LPCWSTR)]
rm.RmGetList.argtypes = [wt.DWORD, ct.POINTER(wt.UINT), ct.POINTER(wt.UINT),
                         ct.POINTER(ProcessInfo), ct.POINTER(wt.DWORD)]
rm.RmEndSession.argtypes = [wt.DWORD]


def checked(error):
    if error != 0:
        raise ct.WinError(error)


def holders(path):
    session = wt.DWORD()
    key = ct.create_unicode_buffer(33)
    checked(rm.RmStartSession(ct.byref(session), 0, key))
    try:
        paths = (wt.LPCWSTR * 1)(str(path.resolve()))
        checked(rm.RmRegisterResources(session, 1, paths, 0, None, 0, None))
        needed, count, reason = wt.UINT(), wt.UINT(), wt.DWORD()
        nodes = None
        for _ in range(5):
            result = rm.RmGetList(session, ct.byref(needed), ct.byref(count), nodes, ct.byref(reason))
            if result == 234:
                count.value = needed.value
                nodes = (ProcessInfo * count.value)()
                continue
            checked(result)
            return [{"pid": n.process.pid, "image": process_name(n.process.pid), "app": n.app,
                     "process_start_filetime": (n.process.created.dwHighDateTime << 32) |
                                                n.process.created.dwLowDateTime}
                    for n in (nodes or [])[:count.value]]
        raise RuntimeError("The open-file owner list changed repeatedly.")
    finally:
        rm.RmEndSession(session)


def window_state(pid):
    windows = []
    previous = set_dpi(-4)
    @WINDOW_CALLBACK
    def visit(hwnd, _):
        owner, rect = wt.DWORD(), wt.RECT()
        window_pid(hwnd, ct.byref(owner))
        if owner.value == pid and is_visible(hwnd) and get_rect(hwnd, ct.byref(rect)):
            windows.append((rect.right * rect.bottom, rect.right, rect.bottom, int(bool(is_minimized(hwnd)))))
        return True
    try:
        enum_windows(visit, 0)
    finally:
        if previous:
            set_dpi(previous)
    front = wt.DWORD()
    window_pid(foreground_window(), ct.byref(front))
    _, width, height, minimized = max(windows, default=(0, 0, 0, 0))
    return width, height, minimized, int(front.value == pid)


def observe(run, output, players, seconds):
    by_seat = {}
    deadline = time.monotonic() + seconds
    output.mkdir(parents=True, exist_ok=True)
    while len(by_seat) < players and time.monotonic() < deadline:
        for log in sorted(run.glob("lua_player??_*.log")):
            seat = int(log.name[10:12])
            if seat in by_seat or not 1 <= seat <= players:
                continue
            owners = holders(log)
            renderers = [x for x in owners if (x["image"] or "").lower() == "game_x64h.exe"]
            if len(renderers) == 1:
                by_seat[seat] = {**renderers[0], "log": log.name, "sampled_qpc_s": time.perf_counter()}
                print(f"Player {seat} -> PID {renderers[0]['pid']} ({log.name})", flush=True)
        time.sleep(.3)
    if len(by_seat) != players or len({v["pid"] for v in by_seat.values()}) != players:
        raise RuntimeError(f"Could not establish a one-to-one log owner mapping: {by_seat}")
    evidence = {"run": run.name, "method": "Windows Restart Manager file owner + exact game image",
                "seats": by_seat}
    (output / "seat_processes.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2),
                                               encoding="utf-8")
    with (output / "window_state.csv").open("x", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["qpc_s", "seat", "pid", "client_width", "client_height", "minimized", "foreground"])
        while time.monotonic() < deadline and not (output / "stop_present").exists():
            any_alive = False
            for seat, owner in by_seat.items():
                pid = owner["pid"]
                if process_name(pid) != owner["image"]:
                    continue
                any_alive = True
                writer.writerow([time.perf_counter(), seat, pid, *window_state(pid)])
            f.flush()
            if not any_alive:
                break
            time.sleep(.8)


def native_markers(run, seat, owner):
    with (run / owner["log"]).open(encoding="utf-8-sig", errors="replace") as log:
        for line in log:
            if "event=MOBLOAD_BEGIN " not in line and "event=MOBLOAD_FINISH " not in line:
                continue
            data = dict(re.findall(r"(\w+)=([^\s]+)", line))
            if data["run"] != run.name or data["client"] != seat:
                raise ValueError("Native seat or run differs from its named log.")
            yield [seat, owner["pid"], data["tier"], data["event"], data["counter_ns"], data["tick"]]


def analyze(run, output, replay_to=None):
    mapping = json.loads((output / "seat_processes.json").read_text(encoding="utf-8"))
    cap = json.loads((output / "frame_capture.json").read_text(encoding="utf-8"))
    freq = cap["clock_start"]["frequency_hz"]
    processes = defaultdict(lambda: defaultdict(list))
    with (output / "present.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            processes[int(row["ProcessId"])][row["SwapChainAddress"]].append(
                (int(row["QpcTime"]) / freq, float(row["MsBetweenPresents"])))
    with (output / "window_state.csv").open(encoding="utf-8", newline="") as f:
        window_rows = list(csv.DictReader(f))
    if run is not None and run.name != mapping["run"]:
        raise ValueError("Log run does not match the live file-owner mapping.")
    report = {"run": mapping["run"], "source": cap["source"], "qpc_hz": freq, "seats": {}}
    markers = []
    if replay_to is not None:
        with (output / "native_markers.csv").open(encoding="utf-8", newline="") as f:
            saved = list(csv.reader(f))[1:]
    for seat, owner in mapping["seats"].items():
        pid = owner["pid"]
        points = {n: {} for n in (20, 50, 100)}
        native = (native_markers(run, seat, owner) if replay_to is None
                  else (row for row in saved if row[0] == seat))
        for row in native:
            _, source_pid, number, event, ns, _ = row
            tier = int(number)
            if int(source_pid) != pid or event in points[tier]:
                raise ValueError(f"Invalid PID or duplicate marker for seat {seat}: {row}")
            points[tier][event] = int(ns) / 1e9
            markers.append(row)
        if any(set(v) != {"MOBLOAD_BEGIN", "MOBLOAD_FINISH"} for v in points.values()):
            raise ValueError(f"Missing native tier boundaries for seat {seat}: {points}")
        all_chains = processes[pid]
        if not all_chains:
            raise ValueError(f"No native Present events for seat {seat}, PID {pid}")
        tiers = {}
        for tier, bounds in points.items():
            start, end = bounds["MOBLOAD_BEGIN"], bounds["MOBLOAD_FINISH"]
            if end <= start:
                raise ValueError(f"Invalid native time window for seat {seat} / {tier}")
            counts = {c: sum(start <= t <= end for t, _ in items) for c, items in all_chains.items()}
            chain = max(counts, key=counts.get)
            samples = [w for w in window_rows if w["seat"] == seat and start <= float(w["qpc_s"]) <= end]
            stats = summarize(sorted(all_chains[chain]), start, end)
            tiers[tier] = {**stats, "qpc_start_s": start, "qpc_end_s": end, "selected_chain": chain,
                           "swapchain_event_counts": counts, "window_samples": len(samples),
                           "client_sizes": dict(Counter(f'{w["client_width"]}x{w["client_height"]}' for w in samples)),
                           "foreground_samples": sum(int(w["foreground"]) for w in samples),
                           "minimized_samples": sum(int(w["minimized"]) for w in samples)}
        report["seats"][seat] = {"pid": pid, "log": owner["log"], "tiers": tiers}
    if replay_to is None:
        with (output / "native_markers.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["seat", "pid", "tier", "event", "counter_ns", "tick"])
            writer.writerows(markers)
    target = replay_to or (output / "逐席位逐档帧时间.json")
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["observe", "analyze", "replay"])
    ap.add_argument("run", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--players", type=int, choices=[2, 4])
    ap.add_argument("--seconds", type=int, default=300)
    args = ap.parse_args()
    if args.mode == "observe":
        if not args.players:
            ap.error("--players is required to observe")
        observe(args.run, args.output, args.players, args.seconds)
    elif args.mode == "replay":
        analyze(None, args.run, replay_to=args.output)
    else:
        analyze(args.run, args.output)

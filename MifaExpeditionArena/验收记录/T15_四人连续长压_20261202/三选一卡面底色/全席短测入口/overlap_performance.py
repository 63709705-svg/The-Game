"""Measure only the actual renderer behind each native Y3 player log in T15-02."""
import argparse
from collections import Counter, defaultdict
import csv
import ctypes as ct
from ctypes import wintypes as wt
import json
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from collect_present import SDK
from multiplayer_present import holders
from performance_memory import PerformanceTrace, creation_filetime, exit_code
from party_present_source import inputs, use_dxgi
from summarize_present import percentile, summarize
from y3_test_job import checked


class PartyTrace:
    def __init__(self, run, players, job, trace_dxgi=False, expose_windows=False, capture_seconds=900,
                 dxgi_seconds=250, graphics=False, choice_cpu_only=False, choice_wait=False, choice_stacks=False,
                 choice_level17=False, party_soak=False, ghost_outline_probe=False, boss_heap=False,
                 all_party_menus=False):
        if not SDK.is_file() and not (trace_dxgi and players == 4):
            raise FileNotFoundError(f"FrameView SDK public client missing: {SDK}")
        self.run = run
        self.dxgi_seconds = dxgi_seconds
        self.graphics = graphics
        self.choice_cpu_only = choice_cpu_only
        self.choice_wait = choice_wait
        self.choice_stacks = choice_stacks
        self.choice_level17 = choice_level17
        self.party_soak = party_soak
        self.all_party_menus = all_party_menus
        self.ghost_outline_probe = ghost_outline_probe
        self.boss_heap = boss_heap
        self.choice_collectors = {}
        self.players = players
        self.job = job
        self.trace_dxgi = trace_dxgi and players == 4
        self.dxgi = None
        self.expose_windows=expose_windows and self.trace_dxgi
        self.thread_trace=None
        self.before_cleanup = {}
        self.folder = run / "performance"
        self.folder.mkdir()
        self.seats = {}
        self.traces = {}
        self.next_bind = 0
        self.map_file = self.folder / "seat_processes.json"
        command = [sys.executable, "-B", str(Path(__file__).with_name("collect_present.py")),
                   "--output", str(self.folder), "--seconds", str(capture_seconds), "--seat-map", str(self.map_file)]
        if self.trace_dxgi:
            command.append('--stop-failed-provider-with-dxgi')
        with (self.folder / "collector.log").open("xb") as stream:
            self.collector = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT,
                                              creationflags=subprocess.CREATE_NO_WINDOW)

    def bind(self):
        for log in sorted(self.run.glob("lua_player??_*.log")):
            seat = int(log.name[10:12])
            if not 1 <= seat <= self.players or seat in self.seats:
                continue
            owners = [p for p in holders(log) if (p["image"] or "").lower() == "game_x64h.exe"]
            if len(owners) != 1:
                continue
            owner = owners[0]
            if owner["pid"] in {previous["pid"] for previous in self.seats.values()}:
                raise ValueError("One renderer owns multiple seat logs")
            trace = PerformanceTrace(owner["pid"], self.folder / f"P{seat}")
            if creation_filetime(trace.handle) != owner["process_start_filetime"] or not self.job.owns_process(trace.handle):
                trace.close()
                raise ValueError("Seat renderer identity or ownership does not match this playtest job")
            self.traces[seat] = trace
            self.seats[seat] = {**owner, "log": log.name, "bound_qpc_s": time.perf_counter()}
        if len(self.seats) == self.players and not self.map_file.exists():
            record = {"run": self.run.name, "players": self.players, "seats": self.seats,
                      "method": "Restart Manager log owner, Game_x64h.exe, creation FILETIME and membership in this playtest job"}
            pending = self.map_file.with_suffix(".tmp")
            pending.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            pending.replace(self.map_file)
            if self.trace_dxgi:
                with (self.folder / "seat-present.log").open("xb") as stream:
                    self.dxgi = subprocess.Popen([sys.executable, "-I", "-B",
                        str(Path(__file__).with_name("frame_dxgi.py")), str(self.run),
                        "--seconds",str(self.dxgi_seconds),*(["--graphics"] if self.graphics else [])], stdout=stream,
                        stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
            if self.graphics or self.choice_cpu_only or self.choice_wait or self.choice_stacks or self.ghost_outline_probe:
                commands = {}
                if self.graphics or self.choice_cpu_only or self.choice_wait:
                    commands["choice_cpu"] = [str(self.run), "--seconds", str(self.dxgi_seconds)]
                if self.graphics:
                    commands["choice_d3d11"] = ["--arm", str(self.run), "--seconds", str(self.dxgi_seconds)]
                if self.party_soak or self.all_party_menus:
                    commands["party_soak_stacks"] = [str(self.run)]
                    commands["party_soak_vm"] = [str(self.run)]
                    if self.boss_heap:
                        commands["party_soak_vm"].append("--boss-va")
                    if self.party_soak:
                        commands["party_soak_regions"] = [str(self.run)]
                elif self.choice_wait:
                    commands["choice_wait_observer"] = [str(self.run)]
                if self.ghost_outline_probe:
                    commands["party_soak_vm"] = [str(self.run)]
                if self.choice_level17:
                    commands["choice_level_stacks"] = [str(self.run)]
                elif self.choice_stacks:
                    commands["choice_stack_observer"] = [str(self.run)] if self.choice_wait else [str(self.run), "--on-demand"]
                for name, arguments in commands.items():
                    with (self.folder / (name + ".log")).open("xb") as stream:
                        self.choice_collectors[name] = subprocess.Popen(
                            [sys.executable, "-I", "-B", str(Path(__file__).with_name(name + ".py")), *arguments],
                            stdout=stream, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
            if self.expose_windows:
                with (self.folder/"seat-threads.log").open("xb") as stream:
                    self.thread_trace=subprocess.Popen([sys.executable,"-I","-B",
                        str(Path(__file__).with_name("frame_threads.py")),str(self.run)],stdout=stream,
                        stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)

    def sample(self):
        if self.collector.poll() is not None and not self.trace_dxgi:
            raise RuntimeError(f"FrameView exited early; see {self.folder/'collector.log'}")
        if len(self.traces) < self.players and time.perf_counter() >= self.next_bind:
            self.bind()
            self.next_bind = time.perf_counter() + .5
        for trace in self.traces.values():
            status = wt.DWORD()
            if exit_code(trace.handle, ct.byref(status)) and status.value == 259:
                trace.sample()

    def process_codes(self):
        statuses = {}
        for seat, trace in self.traces.items():
            status = wt.DWORD()
            checked(exit_code(trace.handle, ct.byref(status)))
            statuses[seat] = status.value
        return statuses

    def stop_capture(self):
        (self.folder / "stop_present").touch()
        try:
            code = self.collector.wait(timeout=45)
        except subprocess.TimeoutExpired:
            self.collector.kill()
            code = self.collector.wait()
            if not self.trace_dxgi:
                raise RuntimeError("FrameView failed to flush the party trace")
        self.before_cleanup = self.process_codes()
        for name, process in self.choice_collectors.items():
            try:
                code_probe = process.wait(timeout=60)
                if code_probe:
                    print(f"{name} diagnostic exited {code_probe}: {self.folder / (name + '.log')}", flush=True)
            except subprocess.TimeoutExpired:
                print(f"{name} diagnostic still finalizing: {self.folder / (name + '.log')}", flush=True)
        if self.thread_trace is not None:
            self.thread_trace.wait(timeout=20)
        if self.dxgi is not None:
            try:
                status = self.dxgi.wait(timeout=10)
                if status:
                    detail = (self.folder/"seat-present.log").read_text(encoding="utf-8",errors="replace")
                    print(f"DXGI trace exited {status}: {detail[-1200:]}", flush=True)
            except subprocess.TimeoutExpired:
                print(f"DXGI trace finalization still pending: {self.folder/'seat-present.log'}", flush=True)
        metadata = self.folder/'frame_capture.json'
        capture = json.loads(metadata.read_text(encoding='utf-8')) if metadata.is_file() else {}
        expected = {entry['pid'] for entry in self.seats.values()}
        if code or (self.trace_dxgi and (not capture.get('unique_events') or set(capture.get('sampled_pids',[])) != expected)):
            reason = f"FrameView collector exit {code}, {capture.get('unique_events',0)} events, sampled PIDs {capture.get('sampled_pids',[])}; see collector.log and frame_capture.json"
            if not self.trace_dxgi or self.dxgi is None:
                raise RuntimeError(reason)
            if self.dxgi.wait(timeout=20):
                raise RuntimeError(reason + '; native DXGI collector failed; see seat-present.log')
            receipt = use_dxgi(self.run, reason)
            print(f"{reason}. Validated independent frame source: {receipt['input']}", flush=True)

    def close(self):
        # Keep the bound process objects alive through job cleanup; numeric PIDs cannot substitute another renderer.
        try:
            statuses = self.process_codes()
            receipt = {"run": self.run.name, "job_root_pid": self.job.root_pid, "expected_players": self.players,
                       "seats": {seat: {"pid": self.seats[seat]["pid"],
                                        "process_start_filetime": self.seats[seat]["process_start_filetime"],
                                        "code_before_job_cleanup": self.before_cleanup.get(seat),
                                        "code_after_job_cleanup": code} for seat, code in statuses.items()}}
            (self.folder / "seat_exits.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
            require(all(code != 259 for code in statuses.values()), "A bound renderer remains active after job cleanup")
        finally:
            for trace in self.traces.values():
                trace.close()


PHASES = ("horde", "rescue", "boss")


def require(value, message):
    if not value:
        raise ValueError(message)


def markers(log, run, seat):
    windows = {phase: {} for phase in PHASES}
    modal = {phase: [] for phase in PHASES}
    choices = {phase: [] for phase in PHASES}
    current = None
    finished = False
    with log.open(encoding="utf-8-sig", errors="replace") as src:
        for line in src:
            if "[MIFA] " not in line or not any(token in line for token in
                    ("event=OVERLAP_BEGIN ", "event=OVERLAP_FINISH ", "event=OVERLAP_END ",
                     "event=OVERLAP_MODAL ", "event=CHOICE_WORLD ")):
                continue
            fields = dict(re.findall(r"(\w+)=([^\s]+)", line.split("[MIFA]", 1)[1]))
            require(fields["run"] == run and fields["client"] == str(seat), "Marker/log seat mismatch")
            event = fields["event"]
            if event == "CHOICE_WORLD":
                if current is not None:
                    choices[current].append((int(fields["tick"]), int(fields["paused"])))
                continue
            if event == "OVERLAP_MODAL":
                require(current == fields["phase"] and current is not None, "Pause edge outside measured phase")
                modal[current].append((int(fields["tick"]), int(fields["paused"]), int(fields["counter_ns"]) / 1e9))
                continue
            if event == "OVERLAP_END":
                require(not finished and current is None and fields["failures"] == "0",
                        "Incomplete or duplicate scenario result")
                finished = True
                continue
            phase = fields["phase"]
            stage = windows[phase]
            require(not finished and event not in stage, "Duplicate or out-of-order QPC marker")
            stage[event] = (int(fields["counter_ns"]) / 1e9, int(fields["tick"]))
            if event == "OVERLAP_BEGIN":
                require(current is None, "Overlapping native phases")
                current = phase
            else:
                require(current == phase, "Unpaired phase finish")
                current = None
    require(finished and all(len(w) == 2 for w in windows.values()), "Missing per-seat overlap markers")
    for phase in PHASES:
        require([m[:2] for m in modal[phase]] == choices[phase], f"Missing native card pause edge at P{seat}/{phase}")
    return windows, modal


def active_performance(frames, memory, start, end, edges):
    """Pool complete original Present intervals fully contained within the unpaused QPC windows."""
    require(len(edges) % 2 == 0, "Missing close of a native card pause")
    windows = []
    pauses = []
    left = start
    for opened, closed in zip(edges[::2], edges[1::2]):
        opening_tick, pause, opening = opened
        closing_tick, resume, closing = closed
        require((pause, resume) == (1, 0) and opening_tick == closing_tick
                and left <= opening <= closing <= end, "Invalid native card pause boundary")
        windows.append((left, opening))
        pauses.append({"battle_tick": opening_tick, "from_qpc_s": opening, "to_qpc_s": closing})
        left = closing
    windows.append((left, end))

    values = []
    segments = []
    for left, right in windows:
        if right <= left:
            continue
        complete = [(t, ms) for t, ms in frames if ms > 0 and left <= t - ms / 1000 and t <= right]
        segment = summarize(complete, left, right)
        segments.append({"from_qpc_s": left, "to_qpc_s": right, **segment})
        values.extend(ms for _, ms in complete)
    values.sort()
    require(values, "Missing active combat Present intervals")
    seconds = sum(right - left for left, right in windows)
    samples = [r for r in memory if any(left <= float(r["qpc_s"]) < right for left, right in windows)]
    return {"seconds": round(seconds, 5), "paused_seconds": round(sum(p["to_qpc_s"] - p["from_qpc_s"] for p in pauses), 5),
            "pause_count": len(pauses), "count": len(values), "p50_ms": percentile(values, .50),
            "p95_ms": percentile(values, .95), "p99_ms": percentile(values, .99), "max_ms": values[-1],
            "coverage_pct": round(sum(values) / (10 * seconds), 3), "over_50ms_frames": sum(ms > 50 for ms in values),
            "inferred_capture_gaps": sum(s.get("inferred_capture_gaps", 0) for s in segments),
            "memory_samples": len(samples),
            "peak_working_set_MiB": round(max(int(r["working_set_B"]) for r in samples) / 2**20, 2) if samples else None,
            "peak_private_commit_MiB": round(max(int(r["private_B"]) for r in samples) / 2**20, 2) if samples else None,
            "pauses": pauses, "windows": segments}


def phase_performance(seat, phase, start, end, chains, memory):
    counts = {chain: sum(start <= qpc <= end for qpc, _ in frames) for chain, frames in chains.items()}
    require(counts and max(counts.values()) > 1, f"Missing Present window at P{seat}/{phase}")
    chain = max(counts, key=counts.get)
    stats = summarize(sorted(chains[chain]), start, end)
    require(stats["count"] >= 2, f"No complete Present intervals at P{seat}/{phase}")

    samples = [row for row in memory if start <= float(row["qpc_s"]) <= end]
    require(len(samples) >= 2, f"Too few process memory samples at P{seat}/{phase}")
    stamps = [start, *(float(row["qpc_s"]) for row in samples), end]
    stats.update(
        qpc_start_s=start, qpc_end_s=end, selected_chain=chain, swapchain_counts=counts,
        memory_samples=len(samples),
        max_memory_sample_gap_s=round(max(b - a for a, b in zip(stamps, stamps[1:])), 3),
        peak_working_set_MiB=round(max(int(row["working_set_B"]) for row in samples) / 2**20, 2),
        peak_private_commit_MiB=round(max(int(row["private_B"]) for row in samples) / 2**20, 2),
        client_sizes=dict(Counter(f'{row["client_w"]}x{row["client_h"]}' for row in samples)),
        missing_window_samples=sum(row["window_observed"] != "1" for row in samples),
        foreground_samples=sum(int(row["foreground"]) for row in samples),
        minimized_samples=sum(int(row["minimized"]) for row in samples),
    )
    return stats


def analyze(run, folder):
    mapping = json.loads((folder / "seat_processes.json").read_text(encoding="utf-8"))
    exits = json.loads((folder / "seat_exits.json").read_text(encoding="utf-8"))
    capture, present_path = inputs(folder)
    count = mapping["players"]
    require(mapping["run"] == run.name and count in (2, 4)
            and set(mapping["seats"]) == {str(i) for i in range(1, count + 1)},
            "Incomplete native renderer mapping")
    pids = {v["pid"] for v in mapping["seats"].values()}
    require(len(pids) == count and set(capture["sampled_pids"]) == pids, "Missing or extra renderer PID")
    require(exits["run"] == run.name and exits["expected_players"] == count
            and set(exits["seats"]) == set(mapping["seats"]), "Missing per-renderer exit receipts")

    hz = capture["clock_start"]["frequency_hz"]
    chains = defaultdict(lambda: defaultdict(list))
    with present_path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            pid = int(row["ProcessId"])
            require(pid in pids, "Foreign Present PID")
            interval = int(row["QpcTime"]) / hz, float(row["MsBetweenPresents"])
            chains[pid][row["SwapChainAddress"]].append(interval)

    report = {
        "run": run.name, "players": count, "source": capture["source"], "qpc_frequency_hz": hz,
        "frame_metric": "Application Present submission intervals on the dominant swap chain within each native phase",
        "memory_metric": "Sampled process working set and private commit, peak values per phase in MiB",
        "seats": {},
    }
    table = []
    phase_ticks = {}
    keys = ("segment_seconds", "count", "p50_ms", "p95_ms", "p99_ms", "max_ms", "over_50ms_frames",
            "coverage_pct", "inferred_capture_gaps", "memory_samples", "peak_working_set_MiB",
            "peak_private_commit_MiB", "max_memory_sample_gap_s", "foreground_samples", "minimized_samples")
    for seat, owner in sorted(mapping["seats"].items()):
        pid = owner["pid"]
        exit_receipt = exits["seats"][seat]
        require(exit_receipt["pid"] == pid and exit_receipt["process_start_filetime"] == owner["process_start_filetime"]
                and exit_receipt["code_after_job_cleanup"] != 259, f"Unconfirmed renderer exit at P{seat}")
        with (folder / f"P{seat}" / "process.csv").open(encoding="utf-8", newline="") as stream:
            memory = list(csv.DictReader(stream))
        require(memory and all(int(row["pid"]) == pid for row in memory), "Unexpected native memory source")
        native, modal = markers(run / owner["log"], run.name, seat)
        stages = {}
        report["seats"][seat] = {"pid": pid, "process_start_filetime": owner["process_start_filetime"],
                                 "log": owner["log"], "exit": exit_receipt, "stages": stages}
        previous_end = 0
        for phase in PHASES:
            start, start_tick = native[phase]["OVERLAP_BEGIN"]
            end, end_tick = native[phase]["OVERLAP_FINISH"]
            require(previous_end <= start < end and start_tick < end_tick, "Invalid native overlap window")
            previous_end = end
            require(phase_ticks.setdefault(phase, (start_tick, end_tick)) == (start_tick, end_tick),
                    "Native peers disagree on phase battle ticks")
            stats = phase_performance(seat, phase, start, end, chains[pid], memory)
            stats.update(start_tick=start_tick, end_tick=end_tick)
            active = active_performance(sorted(chains[pid][stats["selected_chain"]]), memory, start, end, modal[phase])
            stats["active_combat"] = active
            stages[phase] = stats
            table.append({"players": count, "seat": seat, "pid": pid, "phase": phase, **{k: stats[k] for k in keys},
                          **{"active_" + k: v for k, v in active.items() if k not in ("pauses", "windows")}})

    (folder / "overlap-performance.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    with (folder / "overlap-performance.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    result = analyze(args.run, args.capture or args.run / "performance")
    print(f"Verified {len(result['seats'])} native renderer PIDs and three load windows per seat.")

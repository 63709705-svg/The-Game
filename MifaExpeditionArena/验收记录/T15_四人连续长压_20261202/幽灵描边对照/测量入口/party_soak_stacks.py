"""Watch every seat and every card menu in a supervised multiplayer soak."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import csv
import ctypes
import json
from pathlib import Path
import re
import sys
import time

ASSETS = Path(__file__).resolve().parent
sys.path.insert(0, str(ASSETS))
from choice_stack_fast import fast_capture, prepare
from choice_stack_observer import one_time_presenters
from choice_stack_snapshot import acquire, close, modules, sym_cleanup
from choice_wait_observer import FIELD
from performance_memory import MemoryCounters, read_memory

SEATS = tuple("1234")
SILENCE = .150
PEER_LEAD = .095
DEADLINE = 4000


class Menu:
    def __init__(self, run, seat):
        self.run = run.encode("ascii")
        self.seat = seat.encode("ascii")
        self.batch = None
        self.participating = True
        self.latest = self.closed = -1.
        self.visible = self.touch = None
        self.count = self.pulses = 0

    def read(self, raw):
        if b" event=NATURAL_CARD_PULSE " in raw:
            action = b"pulse"
        elif b" event=NATURAL_CARD_TRACE " in raw:
            if not any(key in raw for key in (b"action=CHOICE_OPEN ", b"action=CHOICE_CLOSE ",
                       b"action=cards_visible ", b"action=touch_begin ")):
                return
            action = None
        else:
            return
        data = dict(FIELD.findall(raw))
        if data[b"run"] != self.run or data[b"client"] != self.seat:
            raise ValueError("Foreign event in seat log")
        q = int(data[b"counter_ns"]) / 1e9
        action = action or data[b"action"]
        if action == b"CHOICE_OPEN":
            self.batch = data[b"batch"].decode("ascii")
            listed = data.get(b"seats", b"")
            self.participating = (not re.fullmatch(rb"[1-4](?:,[1-4])*", listed)
                                  or self.seat in listed.split(b","))
            self.round, self.tick = int(data[b"round"]), int(data[b"tick"])
            self.level = int(data[b"level"])
            self.opened = self.latest = q
            self.visible = self.touch = None
            self.attempts = 0
            self.last_sample = -1.
            self.count += 1
        elif self.batch and self.round == int(data[b"round"]) and self.tick == int(data[b"tick"]):
            if action == b"CHOICE_CLOSE" and data[b"batch"].decode("ascii") == self.batch:
                self.batch, self.closed = None, q
            elif action == b"cards_visible" and self.visible is None:
                self.visible = q
                self.options = data[b"options"].decode("ascii")
            elif action == b"touch_begin" and self.touch is None:
                self.touch = q
            elif action == b"pulse":
                self.pulses += 1
            self.latest = q


def eligible(states, now, controls):
    candidates = []
    for seat, s in states.items():
        if not s.batch or not s.participating or now - s.opened > 5 or s.attempts >= 2 or now - s.last_sample < .25:
            continue
        same = {peer: other for peer, other in states.items() if peer != seat and
                other.batch == s.batch and (other.round, other.tick) == (s.round, s.tick)}
        recent = {peer: other.latest for peer, other in same.items() if 0 <= now-other.latest <= .120}
        age = now - s.latest
        if age >= SILENCE and any(q - s.latest >= PEER_LEAD for q in recent.values()):
            candidates.append(((0, s.attempts, -age, seat), "pulse_gap", seat, recent))
        elif (s.visible is not None and s.touch is None and len(recent) >= 2 and
              .19 <= now - s.visible <= .31 and 0 <= age < .08 and
              s.batch == f"r{s.round}.level{3+int(seat)}" and (s.round, seat) not in controls):
            candidates.append(((1, 0, 0, seat), "control", seat, recent))
    return min(candidates, key=lambda x:x[0])[1:] if candidates else None


def run(room):
    room = room.resolve(strict=True)
    if room.parent != ASSETS.parent / "maps/EntryMap/script/.log" or not re.fullmatch("[0-9a-f]{32}", room.name):
        raise ValueError("Expected this project's supervised room")
    perf = room / "performance"
    manifest = json.loads((perf / "seat_processes.json").read_text(encoding="utf-8"))
    seats = manifest["seats"]
    if (manifest["run"] != room.name or manifest["players"] != 4 or set(seats) != set(SEATS) or
        len({e["pid"] for e in seats.values()}) != 4 or (perf / "seat_exits.json").exists() or
        (perf / "stop_present").exists()):
        raise ValueError("Expected four live bound game clients")
    dest = perf / "party-soak-stacks"
    dest.mkdir()
    start, cpu_start = time.perf_counter(), time.process_time()
    handles, images, files = {}, {}, {}
    states = {seat: Menu(room.name, seat) for seat in SEATS}
    remainder = {s: b"" for s in SEATS}
    n_samples = n_memory = errors = 0
    controls = set()
    pending = None
    with ExitStack() as stack:
        for seat, entry in seats.items():
            if entry["image"].lower() != "game_x64h.exe" or not re.fullmatch(
                    "lua_player0" + seat + r"_[^/\\]+\.log", entry["log"]):
                raise ValueError("Expected bound game executable and matching seat log")
            h = acquire(entry["pid"], entry["process_start_filetime"], entry["image"], allow_va_clone=False)
            stack.callback(close, h)
            handles[seat] = h
            images[seat] = modules(entry["pid"])
            prepare(h, images[seat])
            stack.callback(sym_cleanup, h)
            files[seat] = stack.enter_context((room / entry["log"]).open("rb", buffering=0))
        for attempt in range(30):
            presenters, groups = one_time_presenters(seats, images)
            if len(presenters) == 4:
                break
            time.sleep(1.)
        else:
            raise RuntimeError("Missing uniquely identified seat presenter")
        armed = dict(run=room.name, armed_qpc=time.perf_counter(), threshold_ms=SILENCE*1000,
                     trigger="Local menu pulse silence with an active peer in the same batch; verify against DXGI",
                     controls="Once per seat and round at levels 4/5/6/7 respectively",
                     pids={s: seats[s]["pid"] for s in SEATS}, presenters=presenters, targets=groups,
                     creation_filetimes={s: seats[s]["process_start_filetime"] for s in SEATS})
        (dest / "armed.json").write_text(json.dumps(armed, indent=2), encoding="utf-8")
        sink = stack.enter_context((dest / "captures.jsonl").open("x", encoding="utf-8"))
        memory = stack.enter_context((dest / "menu-process.csv").open("x", encoding="utf-8", newline=""))
        writer = csv.writer(memory)
        writer.writerow(("qpc_begin", "qpc_end", "seat", "pid", "private_B", "working_set_B", "page_faults"))
        executor = stack.enter_context(ThreadPoolExecutor(max_workers=1))

        def finish(item):
            future, row = item
            try:
                row["sample"] = future.result()
            except Exception as exc:
                row["error"] = str(exc)
            sink.write(json.dumps(row)+"\n")
            sink.flush()
            return int("error" in row)

        next_memory = flush_at = 0.
        while time.perf_counter()-start < DEADLINE:
            if (perf / "stop_present").exists() or (perf / "seat_exits.json").exists():
                break
            for seat, f in files.items():
                chunk = f.read(256*1024)
                if chunk:
                    lines = (remainder[seat]+chunk).split(b"\n")
                    remainder[seat] = lines.pop()
                    for line in lines:
                        states[seat].read(line)
            if pending and pending[0].done():
                errors += finish(pending)
                pending = None
            now = time.perf_counter()
            pick = None if pending else eligible(states, now, controls)
            if pick:
                kind, seat, peers = pick
                s = states[seat]
                if kind == "control":
                    controls.add((s.round, seat))
                else:
                    s.attempts += 1
                s.last_sample = now
                row = dict(run=room.name, seat=seat, pid=seats[seat]["pid"], round=s.round, tick=s.tick,
                           batch=s.batch, trigger=kind, requested=now, opened_qpc=s.opened,
                           cards_visible_qpc=s.visible, options=s.options if s.visible else None,
                           touch_qpc=s.touch, latest_local_marker=s.latest, peer_latest_qpc=peers,
                           presenter_tid=presenters[seat][0], presenter_created=presenters[seat][1])
                pending = (executor.submit(fast_capture, handles[seat], seats[seat]["pid"],
                                           groups[seat], images[seat]), row)
                n_samples += 1
            near_menu = any(s.batch or now-s.closed < .5 for s in states.values())
            if now >= next_memory:
                for seat, h in handles.items():
                    counts = MemoryCounters()
                    counts.size = ctypes.sizeof(counts)
                    a = time.perf_counter()
                    if read_memory(h, ctypes.byref(counts), counts.size):
                        writer.writerow((a, time.perf_counter(), seat, seats[seat]["pid"], counts.private_bytes,
                                         counts.working_set, counts.page_faults))
                        n_memory += 1
                next_memory = now + (.035 if near_menu else .16)
            if now >= flush_at:
                memory.flush()
                flush_at = now + 1
            time.sleep(.009 if near_menu else .020)
        if pending:
            errors += finish(pending)
    (dest / "receipt.json").write_text(json.dumps(dict(**armed, samples=n_samples, sample_errors=errors,
        memory_rows=n_memory, finished_qpc=time.perf_counter(), own_cpu_s=time.process_time()-cpu_start,
        menus_seen={seat:s.count for seat,s in states.items()}, pulses={seat:s.pulses for seat,s in states.items()}),
        indent=2), encoding="utf-8")


if __name__ == "__main__":
    run(Path(sys.argv[1]))

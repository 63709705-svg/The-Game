"""Sample P4 at fixed offsets in real, visible level-up menus in one supervised room."""
from contextlib import ExitStack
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


LEVELS = (9, 16, 17, 18)
OFFSETS_MS = (100, 275, 450)


class Menu:
    def __init__(self, run):
        self.run = run.encode("ascii")
        self.level = self.tick = self.visible = None
        self.offset = 0

    def read(self, line):
        if b" event=NATURAL_CARD_TRACE " not in line:
            return
        data = dict(FIELD.findall(line))
        if data[b"client"] != b"4" or data[b"run"] != self.run:
            raise ValueError("Mismatched menu log identity")
        action = data.get(b"action")
        tick = int(data[b"tick"])
        if action == b"CHOICE_OPEN":
            self.tick, self.visible, self.offset = tick, None, 0
            self.level = next((level for level in LEVELS
                               if data.get(b"batch") == f"r1.level{level}".encode()), None)
        elif self.level and self.tick == tick:
            if action == b"cards_visible" and self.visible is None:
                if len(data.get(b"options", b"").split(b",")) == 3:
                    self.visible = int(data[b"counter_ns"]) / 1e9
            elif action in (b"probe_begin", b"touch_begin", b"CHOICE_INPUT_SENT", b"CHOICE_CLOSE"):
                self.level = None

    def due(self, now):
        if self.level is None or self.visible is None or self.offset == len(OFFSETS_MS):
            return None
        offset = OFFSETS_MS[self.offset]
        delay_ms = (now - self.visible) * 1000 - offset
        if delay_ms < 0:
            return None
        self.offset += 1
        # Do not run back-to-back late captures when a log flush or previous unwind was slow.
        return offset, delay_ms


def run(room):
    room = room.resolve(strict=True)
    if room.parent != ASSETS.parent / "maps/EntryMap/script/.log" or not re.fullmatch("[0-9a-f]{32}", room.name):
        raise ValueError("Expected the supervised project room")
    perf = room / "performance"
    manifest = json.loads((perf / "seat_processes.json").read_text(encoding="utf-8"))
    seats = manifest["seats"]
    if (manifest["run"] != room.name or manifest["players"] != 4 or set(seats) != set("1234")
            or len({seat["pid"] for seat in seats.values()}) != 4):
        raise ValueError("Incomplete four-seat binding")
    seat = seats["4"]
    if (seat["image"].lower() != "game_x64h.exe" or not re.fullmatch(r"lua_player04_[^/\\]+\.log", seat["log"])
            or (perf / "stop_present").exists() or (perf / "seat_exits.json").exists()):
        raise ValueError("Expected this room's live P4 game log")
    dest = perf / "choice-level-stacks"
    dest.mkdir()
    started, cpu_start = time.perf_counter(), time.process_time()
    manifest_sample = dict(run=room.name, seat="4", pid=seat["pid"],
                           process_start_filetime=seat["process_start_filetime"], levels=LEVELS, offsets_ms=OFFSETS_MS)
    measured, skipped = [], []
    with ExitStack() as cleanup:
        handle = acquire(seat["pid"], seat["process_start_filetime"], seat["image"], allow_va_clone=False)
        cleanup.callback(close, handle)
        images = modules(seat["pid"])
        prepare(handle, images)
        cleanup.callback(sym_cleanup, handle)
        for attempt in range(30):
            presenters, groups = one_time_presenters(seats, {"4": images})
            if "4" in presenters:
                break
            time.sleep(1)
        else:
            raise ValueError("No unique P4 presenter in the supervised game")
        targets = groups["4"]
        manifest_sample.update(presenter_tid=presenters["4"][0], targets=targets, armed_qpc=time.perf_counter())
        (dest / "armed.json").write_text(json.dumps(manifest_sample, indent=2), encoding="utf-8")
        log = cleanup.enter_context((room / seat["log"]).open("rb", buffering=0))
        output = cleanup.enter_context((dest / "captures.jsonl").open("x", encoding="utf-8"))
        menu, remainder = Menu(room.name), b""
        while time.perf_counter() - started < 1150 and not (perf / "stop_present").exists():
            block = log.read(256 * 1024)
            if block:
                lines = (remainder + block).split(b"\n")
                remainder = lines.pop()
                for line in lines:
                    menu.read(line)
            now = time.perf_counter()
            due = menu.due(now)
            if due is not None:
                offset, lateness = due
                row = dict(run=room.name, seat="4", tick=menu.tick, batch=f"r1.level{menu.level}",
                           cards_visible_qpc=menu.visible, requested=now, offset_ms=offset,
                           presenter_tid=presenters["4"][0], presenter_created=presenters["4"][1])
                if lateness > 65:
                    skipped.append(dict(row, late_ms=lateness))
                else:
                    row["sample"] = fast_capture(handle, seat["pid"], targets, images)
                    output.write(json.dumps(row) + "\n")
                    output.flush()
                    measured.append((row["batch"], offset))
            time.sleep(.006 if menu.level else .025)
    summary = dict(manifest_sample, measured=measured, skipped=skipped, start=started,
                   end=time.perf_counter(), own_cpu_s=time.process_time() - cpu_start)
    (dest / "receipt.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    run(Path(sys.argv[1]))

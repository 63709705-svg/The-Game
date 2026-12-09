"""Find short combat voices still on the game's voice schedule when the six stalled menus opened."""
from collections import deque
import csv
import json
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
ROOMS = ("172963b3703c4edfa0b3a8ca1522e7c4", "ab9b788685574cfdb6076bf16f11a189")
FIELDS = re.compile(rb"\b(\w+)=([^\s]+)")
# Project controller frames, from the ordinary bus in mifa_feedback.lua.
DURATIONS = dict(orb_cast=12, hit=8, hurt=10, pickup=6, mark_cast=14, mark_fire=16)


def collect(room, wanted, source):
    result = []
    for log in sorted(room.glob("lua_player0[1-4]_*.log")):
        seat = int(re.search(r"player0(\d)", log.name)[1])
        recent = deque(maxlen=64)
        ready = None
        for line in log.open("rb"):
            if not any(tag in line for tag in (b" event=CHOICE_WORLD ", b" event=FEEDBACK_STOP ",
                                                b" event=FEEDBACK_AUDIO ", b" event=FEEDBACK_CLEAR ")):
                continue
            row = {k.decode(): v.decode() for k, v in FIELDS.findall(line.partition(b"[MIFA] ")[2])}
            assert row["run"] == room.name and int(row["client"]) == seat
            event = row["event"]
            tick = int(row["tick"])
            if event == "FEEDBACK_CLEAR":
                recent.clear()
            elif event == "CHOICE_WORLD":
                if row["paused"] == "1":
                    ready = (tick, list(recent)) if tick in wanted else None
                    recent.clear()
            elif event == "FEEDBACK_STOP":
                recent = deque((r for r in recent if (r["kind"], r["token"]) != (row["kind"], row["token"])),
                               maxlen=64)
            elif row["bus"] == "ordinary" and row["native"] == "1":
                assert row["kind"] in DURATIONS
                recent.append(row)
            elif row["kind"] == "choice_open" and ready is not None:
                pause_tick, before = ready
                assert pause_tick == tick
                now = int(row["frame"])
                live = [v for v in before if 0 <= now - int(v["frame"]) < DURATIONS[v["kind"]]]
                assert 1 <= len(live) <= 2
                for v in live:
                    key = v["sound"]
                    asset = json.loads((source / f"{key}.json").read_text(encoding="utf-8-sig"))
                    result.append(dict(run=room.name, tick=tick, slow_seat=wanted[tick], observed_seat=seat,
                                       token=v["token"], kind=v["kind"], sound=key, source=v["source"],
                                       native_path=v["path"], started_frame=v["frame"],
                                       pause_frame=now, age_frames=now-int(v["frame"]),
                                       project_lifetime_frames=DURATIONS[v["kind"]],
                                       asset_duration_s=asset["total_time"]))
                ready = None
    assert {(r["tick"], r["observed_seat"]) for r in result} == {(tick, s) for tick in wanted for s in range(1, 5)}
    return result


def main():
    rows = []
    assets = next(p / "maps/EntryMap/editor_table/soundall" for p in HERE.parents
                  if (p / "maps/EntryMap/editor_table/soundall").is_dir())
    for run in ROOMS:
        folder = HERE.parent / run
        with (folder / "DXGI/slow_choice_presents.csv").open(encoding="utf-8-sig", newline="") as f:
            windows = {int(r["tick"]): int(r["seat"]) for r in csv.DictReader(f) if float(r["ms"]) >= 1000}
        assert len(windows) == 3
        rows += collect(folder, windows, assets)
    with (HERE / "六次秒峰前的普通声部.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()


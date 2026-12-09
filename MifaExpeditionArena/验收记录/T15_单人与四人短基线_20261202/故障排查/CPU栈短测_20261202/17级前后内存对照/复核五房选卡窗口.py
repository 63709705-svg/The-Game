"""Replay P4 memory around the first three-card display at level 17 in five supervised rooms."""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
PROJECT = next(p for p in HERE.parents if (p / "header.project").is_file())
ROOMS = ("cb87f6dac33d4ffbb12f62f271be572d", "823727a69f464d2ab48bf775821a06ec",
         "47a4e0f74bd44687b3857ed659ec5b45", "81258e879d7046879715aa730b933eb0",
         "f87d283c13de4213a217fa5ba5a1c013")


def unique(rows):
    if len(rows) != 1:
        raise ValueError(f"Expected one native marker, found {len(rows)}")
    return rows[0]


def native_markers(data, room):
    lines = data.splitlines(keepends=True)
    opened = unique([line for line in lines if b" event=CHOICE_OPEN batch=r1.level17 " in line])
    tick = re.search(rb"\btick=(\d+)", opened)[1]
    segment = [line for line in lines if b"tick=" + tick + b" " in line]
    shown = unique([line for line in segment if b" event=NATURAL_CARD_TRACE action=cards_visible " in line])
    options = re.search(rb"\boptions=([^\s]+)", shown)[1].split(b",")
    assert len(options) == 3
    assert all(b"client=4 " in line and b"run=" + room.encode() in line for line in [opened, shown])
    return opened + shown, int(tick), int(re.search(rb"\bcounter_ns=(\d+)", shown)[1]), [s.decode() for s in options]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def audit_room(room, archive):
    dest = HERE / room
    if archive:
        dest.mkdir(exist_ok=True)
    live = PROJECT / "maps/EntryMap/script/.log" / room
    if archive and not (live / "performance/seat_exits.json").is_file():
        raise ValueError("Only collect a finished room")
    sources = {}
    def read_original(tail, name, extract=None):
        source = live / tail
        path = dest / name
        if archive:
            data = source.read_bytes()
            payload = extract(data) if extract else data
            path.write_bytes(payload)
            sources[name] = {"path_from_study": Path(os.path.relpath(source, HERE)).as_posix(),
                             "source_sha256": digest(data), "archive_sha256": digest(payload)}
        else:
            payload = path.read_bytes()
            assert digest(payload) == sources[name]["archive_sha256"]
        return payload
    manifest_file = dest / "来源指纹.json"
    if not archive:
        sources = json.loads(manifest_file.read_text(encoding="utf8"))
    path = Path("performance/seat_processes.json")
    binding = json.loads(read_original(path, path.name))
    assert binding["run"] == room and binding["players"] == 4 and set(binding["seats"]) == set("1234")
    owner = binding["seats"]["4"]
    assert owner["image"].lower() == "game_x64h.exe" and re.fullmatch(r"lua_player04_[^/\\]+\.log", owner["log"])
    native = read_original(owner["log"], "P4_17级开牌原行.log", lambda data: native_markers(data, room)[0])
    _, tick, stamp, cards = native_markers(native, room)
    visible = stamp / 1e9
    raw = read_original("performance/P4/process.csv", "P4_process.csv")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert rows and all(int(r["pid"]) == owner["pid"] for r in rows)
    assert all(float(a["qpc_s"]) <= float(b["qpc_s"]) for a,b in zip(rows,rows[1:]))
    lo = max(i for i,r in enumerate(rows) if float(r["qpc_s"]) <= visible)
    hi = min(i for i,r in enumerate(rows) if float(r["qpc_s"]) >= visible + .7)
    window = rows[lo:hi+1]
    left, right = window[0], window[-1]
    def delta(column):
        return int(right[column]) - int(left[column])
    if archive:
        manifest_file.write_text(json.dumps(sources, ensure_ascii=False, indent=2), encoding="utf8")
    return dict(run=room, pid=owner["pid"], tick=tick, cards_and_icons=cards, cards_visible_qpc_s=visible,
                first_csv_line=lo+2, last_csv_line=hi+2, original_window_rows=window,
                before_offset_s=round(float(left["qpc_s"])-visible,6),
                after_offset_s=round(float(right["qpc_s"])-visible,6),
                span_s=round(float(right["qpc_s"])-float(left["qpc_s"]),6),
                private_delta_B=delta("private_B"), working_set_delta_B=delta("working_set_B"),
                private_delta_MiB=round(delta("private_B") / 2**20, 3),
                working_set_delta_MiB=round(delta("working_set_B") / 2**20, 3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", action="store_true", help="read the original completed rooms and refresh the archive")
    args = parser.parse_args()
    result = {"rule": "P4 last process sample at/before native cards_visible, first at/after native cards_visible + 0.700 s.",
              "units": "MiB = 1,048,576 bytes. Deltas span the two observed Windows samples.",
              "rooms": [audit_room(room, args.archive) for room in ROOMS]}
    out = HERE / "五房窗口数值.json"
    if args.archive:
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    else:
        assert result == json.loads(out.read_text(encoding="utf8"))
    for row in result["rooms"]:
        print(row["run"], row["tick"], row["span_s"], row["private_delta_MiB"], row["working_set_delta_MiB"])

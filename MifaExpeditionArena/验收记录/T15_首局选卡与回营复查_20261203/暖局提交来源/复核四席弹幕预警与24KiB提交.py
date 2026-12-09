"""Compare 24 KiB commits with each seat's own boss warning timestamps."""
import argparse
import bisect
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re


FIELDS = re.compile(rb"\b([a-z_]+)=([^ ]+)")
MS = 1_000_000
WINDOWS = {"before": (-32, -7), "after": (7, 32), "later": (45, 70)}


def warning_groups(path, room):
    groups = {}
    with path.open("rb") as stream:
        for line in stream:
            if b" event=NATURAL_MARK " not in line or b" source_event=BOSS_WARN " not in line:
                continue
            f = dict(FIELDS.findall(line.strip()))
            assert f[b"run"].decode() == room
            key = tuple(int(f[item]) for item in (b"round", b"source", b"group", b"tick"))
            group = groups.setdefault(key, {"kinds": set(), "clocks": [], "hud_created": []})
            group["kinds"].add(f[b"kind"].decode())
            group["clocks"].append(int(f[b"counter_ns"]))
            group["hud_created"].append(int(f[b"hud_created"]))
    assert groups
    return groups


def measure(raw):
    vm = raw / "performance/party-soak-vm"
    receipt = json.loads((vm / "receipt.json").read_text("utf-8-sig"))
    assert receipt["run"] == raw.name and not receipt["errors"]
    assert not any(receipt[k] for k in ("events_lost", "realtime_buffers_lost", "consumer_events_lost"))
    assert receipt["read_status"] == [0]
    frequency = receipt["frequency_hz"]
    seats = defaultdict(list)
    counts = Counter()
    with (vm / "vm.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            seat = row["seat"]
            assert receipt["pids"][row["pid"]] == seat
            counts[seat] += 1
            if int(row["op"]) == 98 and int(row["flags"]) == 0x1000 and int(row["size_B"]) == 24576:
                ns = int(row["qpc_ticks"]) * 1_000_000_000 // frequency
                seats[seat].append((ns, int(row["tid"])))
    assert dict(counts) == receipt["rows"]
    output = {}
    for seat in "1234":
        groups = warning_groups(raw / f"lua_player0{seat}_test_account{seat}.log", raw.name)
        events = sorted(seats[seat])
        times = [ns for ns, _ in events]
        rows = []
        train = Counter()
        for (rnd, source, group_id, tick), group in sorted(groups.items()):
            first, last = min(group["clocks"]), max(group["clocks"])
            assert first / 1e9 > receipt["start_qpc"] and last / 1e9 < receipt["stop_qpc"]
            ranges = {}
            for name, (lo, hi) in WINDOWS.items():
                anchor = first if name == "before" else last
                a = bisect.bisect_left(times, anchor + lo * MS)
                b = bisect.bisect_left(times, anchor + hi * MS)
                ranges[name] = [{"tid": tid, "offset_ms": round((ns - anchor) / MS, 4)} for ns, tid in events[a:b]]
            kind = "+".join(sorted(group["kinds"]))
            if rnd == 1 and kind == "barrage":
                train.update(item["tid"] for item in ranges["after"])
            rows.append({"round": rnd, "source": source, "group": group_id, "tick": tick, "kind": kind,
                         "arrows": len(group["clocks"]), "hud_created": sum(group["hud_created"]),
                         "first_ns": first, "last_ns": last, "events": ranges})
        leaders = [tid for tid, n in train.items() if n == max(train.values())] if train else []
        # Freeze only a unique cold selection. All-thread totals remain available in any room.
        tid = leaders[0] if len(leaders) == 1 else None
        summary = {}
        for row in rows:
            if row["round"] < 2:
                continue
            stats = summary.setdefault(row["kind"], {"groups": 0, "hud_created": 0, "windows": {}})
            stats["groups"] += 1
            stats["hud_created"] += row["hud_created"]
            for win, observed in row["events"].items():
                selected = [e for e in observed if e["tid"] == tid]
                s = stats["windows"].setdefault(win, {"all_groups_hit": 0, "all_events": 0,
                                                       "selected_groups_hit": 0, "selected_events": 0})
                s["all_groups_hit"] += bool(observed)
                s["all_events"] += len(observed)
                s["selected_groups_hit"] += bool(selected)
                s["selected_events"] += len(selected)
        output[seat] = {"all_24k_events": len(events), "cold_tid_votes": dict(train), "cold_tid": tid,
                        "warm": summary, "groups": rows}
    return {"room": raw.name, "windows_ms": WINDOWS, "seats": output}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    result = measure(args.raw)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for seat, item in result["seats"].items():
        for kind, s in item["warm"].items():
            print(seat, item["cold_tid"], kind, s["groups"], s["hud_created"],
                  *[(s["windows"][w]["selected_groups_hit"], s["windows"][w]["selected_events"],
                     s["windows"][w]["all_events"]) for w in WINDOWS])

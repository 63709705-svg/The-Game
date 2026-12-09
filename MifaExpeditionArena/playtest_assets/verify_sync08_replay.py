"""Replay one two-seat match under both local settings profiles on each observer."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


PROJECT = Path(__file__).resolve().parents[1]
RUNNER = PROJECT / "验收记录/T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def fields(line):
    return dict(re.findall(r"(\w+)=(\S+)", line))


def rows(text, tag):
    return [line for line in text.splitlines() if line.startswith("SYNC08_" + tag + " ")]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_same(expected, observed, label):
    for n, (a, b) in enumerate(zip(expected, observed), 1):
        require(a == b, f"{label} first diverged at row {n}\n{a}\n{b}")
    require(len(expected) == len(observed), f"{label} length {len(expected)} != {len(observed)}")


def replay(dll, viewer, swap):
    cmd = [sys.executable, "-B", "-X", "utf8", str(RUNNER), str(PROJECT), "test_sync08_replay_offline", str(dll)]
    result = subprocess.run(cmd, capture_output=True, encoding="utf-8", timeout=90,
                            env=dict(os.environ, MIFA_SYNC08_VIEWER=str(viewer), MIFA_SYNC08_SWAP=str(swap)))
    if result.returncode:
        raise RuntimeError(f"P{viewer} swap={swap}\n" + (result.stdout + result.stderr)[-3300:])
    content = result.stdout
    done, = rows(content, "REPLAY")
    end = fields(done)
    require(done.startswith("SYNC08_REPLAY PASS ") and end["seats"] == "2", done)
    streams = {key: rows(content, key) for key in ("INPUT", "EVENT", "RESULT")}
    for key, total in (("INPUT", "inputs"), ("EVENT", "events")):
        seq = streams[key]
        require(len(seq) == int(end[total]) > 0, f"incomplete {key}")
        require(all(int(fields(line)["n"]) == n for n, line in enumerate(seq, 1)), f"noncontiguous {key}")
    totals = dict(Counter(fields(line)["kind"] for line in streams["EVENT"]))
    for event in ("INPUT", "HIT_RESOLVED", "DAMAGE_APPLIED", "UNIT_DIED", "XP_PICKUP", "CHOICE_APPLIED",
                  "TRAINING_LOCK", "TRAINING_PAYLOAD", "TRAINING_SAVE"):
        require(totals.get(event, 0) > 0, f"missing production event {event}")
    require(totals["TRAINING_LOCK"] == 1 and totals["TRAINING_PAYLOAD"] == totals["TRAINING_SAVE"] == 2, "settlement count")
    results = [fields(line) for line in streams["RESULT"]]
    require([r["seat"] for r in results] == ["1", "2"], "missing seat result")
    for r in results:
        require(int(r["balance_before"]) + int(r["reward"]) == int(r["balance"]), "ledger delta")
        require(r["replay"] == "already_present" and r["head_writes"] == "1" and r["save"] == "saved", "ledger replay")
    settings = [fields(line) for line in rows(content, "LOCAL")]
    require([s["stage"] for s in settings] == ["start", "kill", "choice", "result"], "settings checks missing")
    for s in settings:
        require(s["viewer"] == s["follow"] == str(viewer) and s["remote_writes"] == "0", "wrong owner")
    require(settings[-1] == dict(settings[-2], stage="result"), "rebind changed preferences")
    return content, streams, {"viewer": viewer, "swap": swap, "inputs": len(streams["INPUT"]), "events": len(streams["EVENT"]),
                              "event_counts": totals, "seats": results, "local_settings": settings}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    runs, logs = {}, {}
    reference = None
    for swap in (0, 1):
        for seat in (1, 2):
            label = f"{'交换' if swap else '原配'}_P{seat}"
            content, streams, report = replay(args.engine.resolve(), seat, swap)
            if reference is None:
                reference = streams
            for key, stream in streams.items():
                check_same(reference[key], stream, label + "/" + key)
            name = label + ".txt"
            logs[name] = content.encode("utf-8")
            report.update(file=name, sha256=sha(logs[name]))
            runs[swap, seat] = report
    # One match, opposite visual/audio configurations. The swap reverses each seat's profile.
    for stage in range(4):
        for seat in (1, 2):
            start = runs[0, seat]["local_settings"][stage]
            other = runs[0, 3 - seat]["local_settings"][stage]
            swapped = runs[1, 3 - seat]["local_settings"][stage]
            for key in ("distance", "volume_pct", "mixer_music", "mixer_effects"):
                require(start[key] != other[key] and start[key] == swapped[key], f"local settings crossover {key}")
    checksums = {key: sha(("\n".join(stream) + "\n").encode("utf-8")) for key, stream in reference.items()}
    report = {"compared_processes": 4, "same_input_events_results": True, "stream_sha256": checksums, "runs": list(runs.values())}
    args.output.mkdir(parents=True, exist_ok=True)
    for name, data in logs.items():
        (args.output / name).write_bytes(data)
    (args.output / "重放对照.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    first = runs[0, 1]
    print(f"4 independent VMs matched: {first['inputs']} inputs, {first['events']} events, 2 settlements")
    print("settings crossover, owner isolation and rebind passed for both seats")


if __name__ == "__main__":
    main()

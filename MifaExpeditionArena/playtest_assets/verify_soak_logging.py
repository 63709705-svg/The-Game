"""Compare the native trigger logger with the map's independent on-disk log."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re


def read_log(path, run):
    records = []
    groups = defaultdict(list)
    active = None
    marker = b"[MIFA] "
    fixed = b"[MIFA_MEMDIAG_LOG] "
    for row in path.read_bytes().splitlines():
        if marker in row:
            body = row.split(marker, 1)[1]
            if b"run="+run not in body.split():
                raise ValueError(f"Unexpected run in {path.name}")
            number = int(re.search(rb" round=(\d+) ", body)[1])
            event = re.search(rb" event=(\w+) ", body)[1]
            records.append((number, event, body))
            if event == b"MEMDIAG_POINT_END" and b" stage=log_before " in body:
                active = int(re.search(rb" block=(\d+) ", body)[1])
                groups[active] = []
            elif event == b"MEMDIAG_POINT" and b" stage=log_after " in body:
                active = None
        elif fixed in row and active is not None:
            groups[active].append(row.split(fixed, 1)[1])
    return records, groups


def verify(native, trigger, run):
    main, main_fixed = read_log(native, run.encode("ascii"))
    engine, engine_fixed = read_log(trigger, run.encode("ascii"))
    seen = Counter(text for _, _, text in engine)
    active = {}
    windows = defaultdict(list)
    modes = {}
    for n, event, body in main:
        if event == b"MEMDIAG_POINT" and b" stage=result_post_gc " in body:
            modes[n] = re.search(rb" sink=(\w+) ", body)[1].decode("ascii")
        if event == b"SOAK30_CYCLE_BEGIN":
            active[n] = True
        if active.get(n):
            windows[n].append(body)
        if event == b"SOAK30_CLEAN" and b" stage=result " in body:
            active[n] = False
    if not modes or set(windows) != set(modes) or set(modes.values()) != {"default","file"}:
        raise ValueError("Missing completed crossover battles in the map log")
    result = []
    for n, data in sorted(windows.items()):
        matches = sum((Counter(data) & seen).values())
        expected = len(data) if modes[n] == "default" else 0
        if matches != expected:
            raise ValueError(f"Round {n}: native trigger logged {matches}/{len(data)}, expected {expected}")
        result.append(dict(round=n, mode=modes[n], map_messages=len(data), native_trigger_messages=matches))
    fixed = []
    if set(main_fixed) != {1,2,3,4} or set(engine_fixed) != set(main_fixed):
        raise ValueError("Missing fixed-load boundaries")
    for block, mode in enumerate(("default","file","file","default"), 1):
        output = main_fixed[block]
        if not output or output != main_fixed[1] or engine_fixed[block] != (output if mode == "default" else []):
            raise ValueError(f"Fixed block {block}: input or routed trigger contents differ")
        fixed.append(dict(block=block, mode=mode, map_messages=len(output), native_trigger_messages=len(engine_fixed[block])))
    return {"run":run, "native_map_log_sha256":hashlib.sha256(native.read_bytes()).hexdigest(),
            "engine_trigger_log_sha256":hashlib.sha256(trigger.read_bytes()).hexdigest(),
            "battle_windows":result, "fixed_workload":fixed}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("trigger", type=Path)
    parser.add_argument("--run", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.native, args.trigger, args.run)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")

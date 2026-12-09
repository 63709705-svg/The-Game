"""Match every observed block start, including short-lived allocations and old frees, to the two VM scans."""
from argparse import ArgumentParser
from collections import Counter
from functools import lru_cache
from hashlib import blake2s
from pathlib import Path
import json
import sys

project = next(p for p in Path(__file__).resolve().parents if (p / "playtest_assets/heap_etl_report.py").is_file())
sys.path.insert(0, str(project / "playtest_assets"))
from heap_etl_report import HEAP, module_resolver, payload_fields, read_etl, stack_replay

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def analyze(room):
    perf = room / "performance"
    meta = read(perf / "solo-heap.json")
    before, after = [read(perf / f"natural-regions-field_{stage}.json") for stage in ("start", "end")]
    assert all((s["run"], s["pid"], s["creation_filetime"]) ==
               (meta["run"], meta["pid"], meta["creation_filetime"]) for s in (before, after))
    assert before["allocation_granularity"] == after["allocation_granularity"] == 65536
    assert room.name == meta["run"]
    begin = before["scan_end_qpc_s"] * meta["qpc_frequency_hz"]
    end = after["scan_start_qpc_s"] * meta["qpc_frequency_hz"]
    categories = (1048576, 16580608, 33554432)
    hashes = []
    for scan in (before, after):
        reservations = {}
        for token, values in scan["private_allocations"].items():
            capacity = values["committed_B"] + values["reserved_uncommitted_B"]
            if capacity in categories:
                reservations[token] = capacity
        hashes.append(reservations)
    key = bytes.fromhex(meta["run"])
    @lru_cache(maxsize=None)
    def region_id(base):
        return blake2s(base.to_bytes(8, "little"), key=key, digest_size=12).hexdigest()
    @lru_cache(maxsize=None)
    def classify_bucket(bucket):
        answer = [0, 0]
        for delta in range(0, min(bucket + 1, max(categories)), 65536):
            token = region_id(bucket - delta)
            for ix, table in enumerate(hashes):
                capacity = table.get(token, 0)
                if capacity > delta:
                    assert answer[ix] == 0
                    answer[ix] = capacity
            if all(answer):
                break
        return tuple(answer)
    ledger = Counter()
    records = Counter()
    small = {}
    expand_keys = set()
    observed_limits = [None, None]
    def record(kind, address, requested=0):
        if not address:
            return
        prev, cur = classify_bucket(address & ~65535)
        ledger[kind, prev, cur, "count"] += 1
        ledger[kind, prev, cur, "size"] += requested
    def visit(ev):
        h = ev.header
        if bytes(h.provider) != HEAP or h.pid != meta["pid"]:
            return
        if observed_limits[0] is None:
            observed_limits[0] = h.qpc
        observed_limits[1] = h.qpc
        op = h.descriptor_other[3]
        if not begin < h.qpc < end or op not in (33, 34, 36, 37, 42):
            return
        v = payload_fields(ev, op)
        records[op] += 1
        if op in (33, 34):
            addr, size = (v[2], v[1]) if op == 33 else (v[1], v[3])
            if addr and 1048576 in classify_bucket(addr & ~65535):
                small[h.qpc, h.tid] = (op, size)
        if op in (37, 42):
            expand_keys.add((h.qpc, h.tid))
        if op == 33:
            record("allocate", v[2], v[1])
        elif op == 34:
            record("reallocate_new", v[1], v[3])
            record("reallocate_old", v[2], v[4])
        elif op == 36:
            record("free", v[1])
        else:
            record("expand" if op == 37 else "contract", v[2], v[1])
    header = read_etl(perf / "solo-heap.etl", visit)
    assert not any(v for k, v in header.items() if "lost" in k)
    assert observed_limits[0] < begin < end < observed_limits[1]
    keys = sorted(set((a, b, c) for a, b, c, _ in ledger))
    selected = {(qpc << 32) | tid: size << 6 | op for (qpc,tid), (op,size) in small.items()}
    stacks, repeated, *_ = stack_replay(perf / "solo-heap.etl", meta["pid"], set(small), selected)
    label = module_resolver([m for m in meta["modules_before"] if m in meta["modules_after"]])
    sites = {}
    for key, (op,size) in small.items():
        signature = ("missing_or_ambiguous",)
        if repeated[key] == 1 and key not in expand_keys and len(stacks[key]) == 1:
            frames, = stacks[key]
            signature = tuple(label(ip) for ip in frames)
        count, total = sites.get(signature, (0,0))
        sites[signature] = count+1, total+size
    return dict(run=meta["run"], pid=meta["pid"], qpc_limits=[begin, end], header=header,
                reservation_counts=[dict(Counter(table.values())) for table in hashes],
                one_MiB_request_sites=[dict(count=n, requested_B=b, frames=seq)
                                       for seq, (n,b) in sorted(sites.items(), key=lambda item: -item[1][1])],
                raw_opcodes=dict(records), block_starts=[
                    dict(operation=k, previous_capacity_B=p, latter_capacity_B=c,
                         count=ledger[k,p,c,"count"], raw_requested_B=ledger[k,p,c,"size"])
                    for k,p,c in keys])

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("rooms", nargs="+", type=Path)
    args = parser.parse_args()
    rows = [analyze(room) for room in args.rooms]
    args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for row in rows:
        print(row["run"], row["raw_opcodes"])
        print([x for x in row["block_starts"] if 33554432 in (x["previous_capacity_B"], x["latter_capacity_B"])])

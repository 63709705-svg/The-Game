"""Locate the first differing per-round combat receipt between two completed native clients."""
from argparse import ArgumentParser
from collections import defaultdict
from itertools import groupby, zip_longest
import json
from pathlib import Path


KINDS = {b"ENEMY_CREATED", b"ENEMY_SPAWN", b"ENEMY_TARGET", b"EXPEDITION_SPAWN", b"UNIT_ACTION",
         b"CAST_COMMITTED", b"SPELL_CONTACT", b"HIT_RESOLVED", b"DAMAGE_APPLIED", b"UNIT_DIED",
         b"XP_ORB_DROP", b"XP_PICKUP", b"PACE_CHOICE", b"PACE_SAMPLE", b"ROAD_SPEED",
         b"BOSS_SPAWN", b"BOSS_DEATH", b"TRAINING_PAYLOAD"}
OMIT = {b"client", b"round", b"run", b"mode", b"event", b"unit", b"template", b"counter_ns", b"match"}


def receipts(path):
    with path.open("rb") as stream:
        for row in stream:
            if b"[MIFA] " not in row or b" event=" not in row:
                continue
            data = row.partition(b"[MIFA] ")[2]
            kind = data.partition(b" event=")[2].partition(b" ")[0]
            if kind not in KINDS:
                continue
            values = dict(item.split(b"=", 1) for item in data.split() if b"=" in item)
            if int(values[b"tick"]) <= 0:
                continue
            details = tuple((k, v) for k, v in values.items() if k not in OMIT)
            yield int(values[b"round"]), kind, details


def grouped(records):
    by_kind = defaultdict(list)
    for _, kind, details in records:
        by_kind[kind].append(details)
    return by_kind


def compare(before, after):
    results = []
    a = groupby(receipts(before), key=lambda item: item[0])
    b = groupby(receipts(after), key=lambda item: item[0])
    for (cycle, old_rows), (other, new_rows) in zip(a, b, strict=True):
        if cycle != other:
            raise ValueError("Round receipts not aligned")
        old, new = grouped(old_rows), grouped(new_rows)
        changed, matching = [], {}
        for kind in sorted(KINDS):
            old_items, new_items = old[kind], new[kind]
            name = kind.decode()
            for n, (i, j) in enumerate(zip_longest(old_items, new_items)):
                if i != j:
                    left = {k.decode(): v.decode() for k, v in i} if i else None
                    right = {k.decode(): v.decode() for k, v in j} if j else None
                    changed.append(dict(event=name, equal_leading=n, old=left, new=right,
                                        earliest_tick=min(int(d["tick"]) for d in (left, right) if d)))
                    break
            else:
                matching[name] = len(old_items)
        results.append(dict(cycle=cycle, equal_event_counts=matching,
                            differences=sorted(changed, key=lambda r: (r["earliest_tick"],r["event"]))))
    return results


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    opts = parser.parse_args()
    output = compare(opts.before, opts.after)
    opts.out.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print([(r["cycle"], [(d["earliest_tick"], d["event"]) for d in r["differences"][:2]]) for r in output])

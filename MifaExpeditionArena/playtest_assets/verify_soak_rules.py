"""Check damage, seal transitions and settlements on the original and diagnostic expedition logs."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from verify_orb_mod import read, require


def check_rules(path, rows=None):
    if rows is None:
        rows = read(path)
    full = any(r["event"] == "SOAK30_BEGIN" and r.get("profile") == "full_expeditions" for r in rows)
    runs = {r["run"] for r in rows}
    require(len(runs) == 1 and {r["client"] for r in rows} == {"1"}, "Mixed runs or clients")
    by_round = defaultdict(list)
    sinks = {}
    for row in rows:
        by_round[int(row["round"])].append(row)
        if row["event"] == "MEMDIAG_POINT" and row["stage"] == "result_post_gc":
            sinks[int(row["round"])] = row["sink"]
    report, signatures = [], defaultdict(set)
    balance = 0
    for number, records in sorted(by_round.items()):
        end = [e for e in records if e["event"] == "SOAK30_CYCLE_END"]
        if not end:
            require(not any(e["event"] == "TRAINING_PAYLOAD" for e in records), "Unfinished settlement")
            continue
        require(len(end) == 1, "More than one cycle end")
        hits = [e for e in records if e["event"] == "HIT_RESOLVED"]
        damage = [e for e in records if e["event"] == "DAMAGE_APPLIED"]
        identity = ("key", "source", "target", "kind", "tick")
        def keys(events):
            return Counter(tuple(e[k] for k in identity) for e in events)
        require(keys(hits) == keys(damage) and len({e["key"] for e in hits}) == len(hits),
                f"Round {number}: damage and native hit receipts disagree")
        sink = sinks.get(number, "baseline")
        for e in damage:
            before, after, actual, amount = [float(e[k]) for k in ("before", "after", "actual", "amount")]
            require(abs(max(0, before-amount)-after) <= .021 and abs(actual-after) <= .021,
                    f"Round {number}: damage or native health mismatch at {e['key']}")
            signatures[sink].add((e["kind"], e.get("spell"), before, amount, after, actual))
        states = defaultdict(list)
        for e in records:
            if e["event"] == "SEAL_ART_STATE":
                states[e["actor"]].append(e["phase"])
        victories = [e for e in records if e["event"] == "SEAL_END" and e["outcome"] == "success"]
        if victories:
            require(len(victories) == 1 and victories[0]["left"] == "0" and len(states) == 3 and
                    all(s == ["intact","damaged","destroyed"] for s in states.values()),
                    f"Round {number}: seal transitions disagree with its completion")
        payloads = [e for e in records if e["event"] == "TRAINING_PAYLOAD"]
        saves = [e for e in records if e["event"] == "ACCOUNT_OPERATION" and e["action"] == "settle"]
        require(len(payloads)==len(saves)==1, f"Round {number}: expected one settlement and one save")
        won = full and payloads[0]["outcome"] == "win"
        expected = (100 if won else 40) + 60 * bool(victories)
        balance += expected
        require((payloads[0]["outcome"], payloads[0]["reason"]) == (("win","boss_defeated") if won else ("loss","all_down")) and
                (not full or bool([e for e in records if e["event"]=="BOSS_DEATH"])==won) and int(payloads[0]["reward"]) == expected and
                saves[0]["status"] == "submitted" and int(saves[0]["balance"]) == balance and
                int(saves[0]["revision"]) == number and int(end[0]["balance"]) == balance,
                f"Round {number}: settlement, issuance or account revision mismatch")
        report.append(dict(round=number, logging=sink, unique_hits=len(hits),
                           successful_seals=len(victories), reward=expected, balance=balance))
    require(report and all(r["unique_hits"] > 0 for r in report), "Missing combat in the log")
    return dict(run=runs.pop(), sha256=hashlib.sha256(path.read_bytes()).hexdigest(), rounds=report), signatures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("diagnostic", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    original, base = check_rules(args.baseline)
    rerun, modes = check_rules(args.diagnostic)
    require(original["run"] != rerun["run"] and set(modes) == {"default","file"}, "Need a separate crossover run")
    common = base["baseline"] & modes["default"] & modes["file"]
    require(common, "No directly comparable damage/health results across the three groups")
    result = dict(baseline=original, diagnostic=rerun, identical_damage_signatures_in_all_three=len(common),
                  damage_signature="kind, spell, HP before, damage amount, expected HP after, native HP after")
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

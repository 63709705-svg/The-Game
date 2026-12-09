"""Replay the two-seat fixture in fresh Lua states and compare native single-seat receipts."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


PROJECT = Path(__file__).resolve().parents[1]
NAMES = ("A", "B", "换种子")
EVENTS = {"CHOICE_RNG", "CHOICE_POOL", "SYNC06_SAMPLE", "SYNC06_NATIVE",
          "SYNC06_NATIVE_INPUT", "CARD_REPLAY_END", "SYNC06_EDGE", "RNG_TRACE", "SYNC06_DRAW"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def extract(content, native):
    rows = []
    for line in content.splitlines():
        if native:
            match = re.search(r"\[MIFA\] .*? event=(.+?) run=\w+$", line)
            if not match:
                continue
            line = match[1]
        event, _, payload = line.partition(" ")
        if event in EVENTS:
            rows.append((event, dict(re.findall(r"(\w+)=([^\s]+)", payload))))
    return rows


def examine(rows, seed, native):
    def select(event):
        return [fields for name, fields in rows if name == event]

    rolls, pools = select("CHOICE_RNG"), select("CHOICE_POOL")
    samples = select("SYNC06_NATIVE" if native else "SYNC06_SAMPLE")
    require(rolls and pools and samples, "incomplete event log")
    end, = select("CARD_REPLAY_END" if native else "SYNC06_DRAW")
    require(int(end["seed"]) == seed and int(end.get("failures", 0)) == 0, "unexpected end receipt")
    require(len(rolls) == int(end["draws" if native else "rng_calls"]), "missing rolls")
    for i, r in enumerate(rolls, 1):
        require(int(r["seq"]) == i and int(r["low"]) <= int(r["raw"]) <= int(r["high"]), f"invalid roll {i}")
    config, = {(r["pool_version"], r["catalog"], r["pool_mode"], r["arena_mode"], r["pace"]) for r in pools + rolls}
    require(config[2:] == ("standard", "manual", "tuned"), f"unexpected default pool mode {config}")
    require(all(int(r["seed"]) == seed for r in rolls + pools), "mixed seeds")
    for p in pools:
        before, after = int(p["draw_before"]), int(p["draw_after"])
        require(0 <= before <= after <= len(rolls) and after - before == int(p["rng_calls"]), "invalid roll span")
        for roll in rolls[before:after]:
            require(all(roll[key] == p[key] for key in ("batch", "reward", "phase", "player")), "roll belongs to another offer")
        excluded = set(p["excluded"].split(",")) - {"none"}
        tested = set(re.findall(r"(?:UG|SP|RL)_\w+?(?=[+,|]|$)", p["slot_pools"]))
        require(not excluded.intersection(tested | set(p["eligible"].split(",")) | set(p["options"].split(","))), "banished card offered")
    require(any(p["phase"] == "reroll" and int(p["rng_calls"]) > 0 for p in pools), "reroll missing")
    ban, = [p for p in pools if p["phase"] == "banish"]
    require(ban["excluded"] != "none" and ban["rng_calls"] == "0", "banish consumed RNG")
    masked = [p for p in pools if p["phase"] == "queue" and p["level"] == "8" and p["player"] == "1"]
    require(len(masked) == 1 and masked[0]["excluded"] == ban["excluded"], "banish did not persist")
    require(samples[0]["stage"] == "tutorial" and samples[0]["rng_seq"] == "0", "tutorial used RNG")
    reopen = {}
    for i, sample in enumerate(samples):
        if sample["stage"].endswith("_before"):
            stage = sample["stage"][:-7]
            after = samples[i + 1]
            require(after == dict(sample, stage=stage + "_after"), f"reopen altered {stage}")
            reopen[stage] = int(sample["rng_seq"])
    require(len(reopen) == (4 if native else 3), "missing reopen check")
    if not native:
        traces = select("RNG_TRACE")
        require(len(traces) == len(rolls), "generator trace length mismatch")
        for t, r in zip(traces, rolls):
            require(all(t[k] == r[k] for k in ("seq", "low", "high")) and t["value"] == r["raw"], "generator receipt mismatch")
        edges = {e["stage"]: e for e in select("SYNC06_EDGE")}
        for stage, delta in (("fixed_single", 0), ("same_random_hand", 6)):
            e = edges[stage]
            require(e["result"] == "no_alternative" and int(e["draw_after"]) - int(e["draw_before"]) == delta, stage)
    return {"seed": seed, "rng_calls": len(rolls), "pool_receipts": len(pools), "config": config,
            "banned": ban["excluded"], "reopen_sequences": reopen, "samples": samples, "edges": select("SYNC06_EDGE")}


def first_differences(base, changed):
    def events(rows, event):
        return [fields for name, fields in rows if name == event]

    for a, b in zip(events(base, "CHOICE_RNG"), events(changed, "CHOICE_RNG")):
        keys = ("seq", "channel", "slot", "low", "high", "reward", "player")
        require(all(a[k] == b[k] for k in keys), "input contexts diverged before random values")
        if a["raw"] != b["raw"]:
            rng = {k: a[k] for k in keys} | {"A": a["raw"], "changed": b["raw"]}
            break
    else:
        raise ValueError("no random value diverged")
    for a, b in zip(events(base, "CHOICE_POOL"), events(changed, "CHOICE_POOL")):
        keys = ("batch", "reward", "phase", "player", "revision")
        require(all(a[k] == b[k] for k in keys), "receipt contexts diverged before first candidate")
        cards_a = list(zip(a["options"].split(","), a["tiers"].split(",")))
        cards_b = list(zip(b["options"].split(","), b["tiers"].split(",")))
        if cards_a != cards_b:
            slot = next(i for i in range(max(len(cards_a), len(cards_b))) if cards_a[i:i+1] != cards_b[i:i+1])
            card = {k: a[k] for k in keys} | {"slot": slot + 1, "A": cards_a[slot:slot+1], "changed": cards_b[slot:slot+1]}
            return {"first_raw": rng, "first_candidate": card}
    raise ValueError("no candidate diverged")


def compare(output, seeds, native_ids, dll):
    native = native_ids is not None
    summary, receipts, originals = [], [], []
    for index, (label, seed) in enumerate(zip(NAMES, seeds)):
        if native:
            room = native_ids[index]
            require(re.fullmatch(r"[0-9a-f]{32}", room), "invalid room ID")
            path = PROJECT / "maps/EntryMap/script/.log" / room / "lua_player01_test_account1.log"
            raw = path.read_bytes()
            filename = f"原生_{label}_P1.log"
        else:
            runner = PROJECT / "验收记录/T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py"
            result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(runner), str(PROJECT),
                                     "test_sync06_draw_offline", str(dll)], capture_output=True,
                                    env=dict(os.environ, MIFA_SYNC06_SEED=str(seed)))
            if result.returncode:
                raise RuntimeError((result.stdout + result.stderr).decode("utf-8", errors="replace")[-3500:])
            require(b"SYNC06_DRAW PASS " in result.stdout, "missing fixture PASS")
            raw = result.stdout.replace(b"\r\n", b"\n")
            filename = f"离线_{label}.txt"
        content = raw.decode("utf-8-sig")
        require("event=CARD_REPLAY_ERROR" not in content, "native replay failed")
        rows = extract(content, native)
        report = examine(rows, seed, native)
        canonical = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("utf-8")
        report.update(file=filename, sha256=digest(raw), receipt_sha256=digest(canonical))
        if native:
            report["room"] = room
        receipts.append(rows)
        summary.append(report)
        originals.append(raw)
    require(receipts[0] == receipts[1], "same-seed receipts differ")
    require(native or originals[0] == originals[1], "same-seed offline output differs")
    require(len({s["config"] for s in summary}) == 1, "card pool version or mode changed")
    differences = first_differences(receipts[0], receipts[2])
    for run, raw in zip(summary, originals):
        (output / run["file"]).write_bytes(raw)
    return {"same_seed_match": True, **differences, "runs": summary}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True, help="installed Y3 lua54.dll")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seeds", type=int, nargs=2, default=(63017, 63018))
    parser.add_argument("--native-runs", nargs=3, metavar=("A", "B", "C"))
    args = parser.parse_args()
    first, other = args.seeds
    require(first != other, "supply two different seeds")
    args.output.mkdir(parents=True, exist_ok=True)
    seeds = (first, first, other)
    comparisons = {"offline": compare(args.output, seeds, None, args.engine.resolve())}
    if args.native_runs:
        comparisons["native"] = compare(args.output, seeds, args.native_runs, None)
    (args.output / "重放对照.json").write_text(json.dumps(comparisons, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for label, result in comparisons.items():
        print(label, result["runs"][0]["config"], result["runs"][0]["rng_calls"], result["first_raw"], result["first_candidate"])


if __name__ == "__main__":
    main()

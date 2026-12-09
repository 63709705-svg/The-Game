"""Run an original match, its replay and a cold receipt check with the installed Y3 Lua DLL."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory


def verify_events(events):
    nodes = {}
    for i, event in enumerate(events):
        key = event.get("message_id")
        if key is None:
            continue
        assert key not in nodes and event["match_id"] == "sync03.r1", key
        for field in ("parent_message_id", "previous_kill_message_id", "previous_xp_message_id",
                      "previous_choice_message_id", "last_kill_message_id", "last_choice_message_id"):
            parent = event.get(field, "-")
            if parent != "-":
                assert parent in nodes and nodes[parent]["tick"] <= event["tick"], (i, key, field, parent)
        nodes[key] = event
    return nodes


def account_head(ledger):
    slot, key = ledger["slot"], ledger["head_key"]
    raw = slot[key]
    manifest = re.fullmatch(r"W2([AB])(\d+)H[0-9a-f]{8}", raw)
    if manifest:
        bank, count = manifest.groups()
        raw = "".join(slot[f"C{bank}{i}K{key}"] for i in range(1, int(count) + 1))
    return json.loads(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    runner = project / "验收记录/T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py"
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    raw_log = []
    with TemporaryDirectory() as tmp:
        def run(mode, slot, trace):
            env = dict(os.environ, MIFA_CHAIN_MODE=mode, MIFA_CHAIN_SLOT=str(slot), MIFA_CHAIN_TRACE=str(trace))
            result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(runner), str(project),
                                     "test_lethal_event_chain_offline", str(args.engine.resolve())],
                                    env=env, capture_output=True, encoding="utf-8", errors="strict")
            raw_log.extend([f"--- {mode} exit={result.returncode} ---", result.stdout.rstrip(), result.stderr.rstrip()])
            (out / "链路专项.txt").write_text("\n".join(raw_log) + "\n", encoding="utf-8")
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)
            return result.stdout

        states, graphs, ledgers = [], [], []
        for mode, label in (("control", "对照"), ("replay", "重送")):
            slot, trace = (Path(tmp) / (mode + suffix) for suffix in ("-slot.json", "-trace.json"))
            text = run(mode, slot, trace)
            states.append(next(line for line in text.splitlines() if line.startswith("STATE ")))
            events = json.loads(trace.read_bytes())
            graphs.append(verify_events(events))
            ledger = json.loads(slot.read_bytes())
            head = account_head(ledger)
            assert head["balance"] == 40 and head["revision"] == 1
            assert head["last_op"]["kind"] == "settle" and head["last_op"]["id"] == "sync03.r1"
            ledgers.append(ledger)
            for filename, obj in ((f"原始事件_{label}.json", events), (f"离线账本_{label}.json", ledger)):
                (out / filename).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        assert states[0] == states[1], states
        assert graphs[0] == graphs[1], "accepted event graph differs after replay"
        assert list(graphs[0]) == list(graphs[1]), "accepted event order differs after replay"
        assert ledgers[0] == ledgers[1], "settlement payload or account head differs after replay"
        cold = run("cold", slot, trace)
        assert "new_head_writes=0" in cold
        summary = (f"PASS independent VMs=3 identical accepted events={len(graphs[0])} "
                   "payload_and_account_head=identical cold_replay=already_present")
        raw_log.append(summary)
        (out / "链路专项.txt").write_text("\n".join(raw_log) + "\n", encoding="utf-8")
        print(states[0])
        print(summary)


if __name__ == "__main__":
    main()

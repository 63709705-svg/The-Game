"""Replay the two SYNC-05 probes and the healing-source regression with the local Y3 Lua runtime."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys


CASES = {
    "test_sync05_damage_offline": "同靶伤害与溢疗.txt",
    "test_sync05_geometry_offline": "外观与三个边界.txt",
    "test_objective_healing_offline": "各治疗来源回执.txt",
}


def check_healing_sources(transcript):
    sources = Counter()
    for line in transcript.splitlines():
        if not line.startswith("TRACE ") or " heal_requested=" not in line:
            continue
        _, _, _, kind, body = line.split(" ", 4)
        values = dict(part.split("=", 1) for part in body.split() if "=" in part)
        base, multiplier, requested, restored, overflow = (
            float(values[f"heal_{key}"]) for key in ("base", "multiplier", "requested", "restored", "overflow")
        )
        # These offline units store fractional HP exactly; some legacy fields print fewer decimals.
        for lhs, rhs in ((base * multiplier, requested), (restored + overflow, requested),
                         (float(values["after"]) - float(values["before"]), restored)):
            if not math.isclose(lhs, rhs, abs_tol=1e-6):
                raise AssertionError(f"Unreconciled {kind} receipt: {body}")
        sources[kind] += 1
    required = {"POTION_PICKUP", "POTION_SHARE", "RELIC_DODGE_HEAL", "RELIC_CRIT_HEAL",
                "HERO_REGEN", "RELIC_LEVEL_HEAL", "RELIC_SHARD_HEAL"}
    if sources.keys() != required:
        raise AssertionError(f"Unexpected healing sources: {set(sources) ^ required}")
    return dict(sources)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    runner = project / "验收记录/T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py"
    logs, digests = {}, {}
    for run in range(2):
        for name, filename in CASES.items():
            cmd = [sys.executable, "-B", "-X", "utf8", str(runner), str(project), name, str(args.engine), "--trace"]
            result = subprocess.run(cmd, capture_output=True, encoding="utf-8", timeout=90)
            if result.returncode:
                raise RuntimeError(name + "\n" + (result.stdout + result.stderr)[-3000:])
            output = result.stdout.replace("\r\n", "\n")
            if run and output != logs[name]:
                raise AssertionError(f"{name} traces disagree")
            if not any(row.startswith("TRACE ") for row in output.splitlines()):
                raise AssertionError(f"{name} is missing its production events")
            logs[name] = output
            digests.setdefault(filename, []).append(hashlib.sha256(output.encode()).hexdigest())
    sources = check_healing_sources(logs["test_objective_healing_offline"])
    args.output.mkdir(parents=True, exist_ok=True)
    for name, filename in CASES.items():
        (args.output / filename).write_bytes(logs[name].encode())
    manifest = {"engine_sha256": hashlib.sha256(args.engine.read_bytes()).hexdigest(),
                "run_sha256": digests, "healing_source_receipts": sources}
    (args.output / "离线复跑摘要.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    main()

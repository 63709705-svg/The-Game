"""Run two independent offline replays and compare the ordered production event streams."""
import argparse
import collections
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


SUITES = (
    "sync04_targeting sync04_chain sync04_ground sync04_matrix beam_edges orbit_edges piercing_missile "
    "wings_edges march_mark_edges expanded_cardinal falling_edges hexbomb_edges familiar_edges "
    "returnblade_edges phantom_edges rockyroad_edges scepter_edges slam_edges signature_solar "
    "barrage_edges scythe_edges swipe_edges vine_edges dice_edges tremor_edges buzzsaw_edges "
    "fork_beam_edges seeking_beam_edges aura_beam_edges"
).split()


def source_digest(project):
    paths = set((project / "maps/EntryMap/script").glob("*.lua"))
    paths.update((project / "playtest_assets").glob("*.lua"))
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(project).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def replay(project, runner, dll):
    rows = []
    for suite in SUITES:
        script = f"test_{suite}_offline"
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(runner), str(project), "trace_sync04", str(dll)],
            capture_output=True, encoding="utf-8", env={**os.environ, "MIFA_REPLAY_CASE": script},
            timeout=60,
        )
        if result.returncode:
            raise RuntimeError(script + "\n" + (result.stdout + result.stderr)[-3000:])
        count = 0
        for line in result.stdout.splitlines():
            if not line.startswith("EVENT\t"):
                rows.append([suite, "assertions", line])
                continue
            _, instance, round_no, tick, kind, detail = line.split("\t", 5)
            rows.append([suite, int(instance), int(round_no), int(tick), kind, detail])
            count += 1
        if not count:
            raise ValueError(f"{suite} did not exercise the combat recorder")
    return rows


def audit(rows):
    spells = collections.Counter()
    damage_keys = set()
    hit_keys = set()
    applied_hits = set()
    event_count = 0
    for row in rows:
        if len(row) == 3:
            continue
        suite, instance, round_no, tick, kind, detail = row
        event_count += 1
        if kind not in {"HIT_RESOLVED", "DAMAGE_APPLIED"}:
            continue
        fields = dict(item.split("=", 1) for item in detail.split() if "=" in item)
        scope = (suite, instance, fields["match_id"])
        key = (*scope, fields["message_id"])
        if kind == "HIT_RESOLVED":
            if key in hit_keys:
                raise AssertionError(f"Repeated hit at tick {tick}: {key}")
            hit_keys.add(key)
            continue
        parent = (*scope, fields["parent_message_id"])
        if parent not in hit_keys or parent in applied_hits:
            raise AssertionError(f"Unmatched or twice-applied hit at tick {tick}: {parent}")
        applied_hits.add(parent)
        if key in damage_keys:
            raise AssertionError(f"Repeated damage receipt at tick {tick}: {key}")
        damage_keys.add(key)
        if fields.get("spell"):
            spells[fields["spell"]] += 1
    if hit_keys != applied_hits:
        raise AssertionError(f"{len(hit_keys - applied_hits)} hits are missing their damage receipt")
    missing = {f"SP_{n:03d}" for n in range(1, 26)} - spells.keys()
    if missing:
        raise AssertionError(f"Missing spell damage evidence: {sorted(missing)}")
    return {"events": event_count, "damage_receipts": len(damage_keys), "damage_by_spell": dict(sorted(spells.items()))}


def matrix_report(rows, output):
    cases = {}
    replays = 0
    for row in rows:
        if row[:2] != ["sync04_matrix", "assertions"] or not row[2].startswith("SYNC04_MATRIX spell="):
            continue
        fields = dict(item.split("=", 1) for item in row[2].split()[1:])
        key = (fields["spell"], fields["scenario"])
        if key in cases:
            raise ValueError(f"Duplicate matrix room {key}")
        hits = fields["hits"]
        if hits != "-" and int(fields["replays"]) != len(hits):
            raise ValueError(f"Unreplayed hit in {key}")
        replays += int(fields["replays"])
        for pattern in ("AB", "A", "B"):
            count = len(hits) // len(pattern)
            if count > 2 and hits == pattern * count:
                hits = f"{pattern} × {count}"
                break
        cases[key] = f"{hits} · {fields['hp'].replace(',', '/')} · `{fields['end']}`"
    lines = [
        "# 25 种术式的三场对照", "",
        "每格依次列出施法者的实际命中顺序、两靶最终生命、结束原因。"
        "A 为目标 10，B 为目标 11，初始生命均为 10000，横线表示本术式没有命中。"
        "在「原目标先死」场景中，另一席在施放后击杀 A。施放当拍已发生的命中计入顺序。", "",
        "| 术式 | 双靶等距 | 原目标先死 | 施法者立即离席 |", "| --- | --- | --- | --- |",
    ]
    for number in range(1, 26):
        spell = f"SP_{number:03d}"
        cells = [cases[spell, scene] for scene in ("equal", "first_dead", "owner_left")]
        lines.append("| " + " | ".join([spell, *cells]) + " |")
    if len(cases) != 75:
        raise ValueError(f"Expected 75 rooms, got {len(cases)}")
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"rooms": len(cases), "same_key_retries": replays}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dll", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    runner = project / "验收记录/T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py"
    args.evidence.mkdir(parents=True, exist_ok=True)
    sources = source_digest(project)
    runs = []
    for label in ("A", "B"):
        rows = replay(project, runner, args.dll.resolve())
        raw = b"".join((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode() for row in rows)
        (args.evidence / f"replay_{label}.jsonl.gz").write_bytes(gzip.compress(raw, mtime=0))
        runs.append((rows, hashlib.sha256(raw).hexdigest()))
    a, b = runs[0][0], runs[1][0]
    if a != b:
        for index, (left, right) in enumerate(zip(a, b)):
            if left != right:
                raise AssertionError(f"row {index + 1} differs\n{left}\n{right}")
        raise AssertionError(f"lengths differ: {len(a)}, {len(b)}")
    if source_digest(project) != sources:
        raise AssertionError("Project or test inputs changed during replay")
    summary = {
        **audit(a), "suites": SUITES, "lua_and_fixture_sha256": sources,
        "engine_sha256": hashlib.sha256(args.dll.read_bytes()).hexdigest(),
        "trace_sha256": [digest for _, digest in runs],
        "matrix": matrix_report(a, args.evidence / "逐术式核对.md"),
    }
    (args.evidence / "replay_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()

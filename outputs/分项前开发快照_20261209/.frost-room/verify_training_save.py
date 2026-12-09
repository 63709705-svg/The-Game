"""Audit the eleven training results against an independent Y3 reader and the native archive."""

import argparse
import json
from pathlib import Path
import re

from verify_choices import events, one, read_native, require
from verify_test_save import canonical, snapshot


def receipt(row):
    keys = ("ticks", "kills", "personal_kills", "level", "xp", "total_xp", "reward")
    numbers = {key: int(row[key]) for key in keys}
    require(all(n >= 0 for n in numbers.values()) and numbers["level"] >= 1
            and numbers["personal_kills"] <= numbers["kills"] and numbers["xp"] <= numbers["total_xp"],
            "Invalid locked training statistics")
    rule = {"win": ("survived", 1), "loss": ("all_down", 0)}
    require(rule.get(row["outcome"]) == (row["reason"], numbers["reward"]), "Training reward does not match the rule")
    body = "|".join(["v1", row["match"], row["player"], row["outcome"], row["reason"],
                     *(str(numbers[k]) for k in keys), "0", "none"])
    checksum = 2166136261
    for byte in body.encode("ascii"):
        checksum = ((checksum ^ byte) * 16777619) & 0xffffffff
    return f"{body}|{checksum:08x}"


def audit_storage(before_path, after_path, expected):
    before, after = snapshot(before_path), snapshot(after_path)
    require(before.keys() == after.keys(), "Player roster changed between archive snapshots")
    owners = [k for k, r in after.items() if r.get("role_id") == 1]
    require(len(owners) == 1, "Cannot uniquely identify the native test player")
    key = owners[0]
    slots = after[key]["archive"]
    old_slots = before[key]["archive"]
    slot = slots.get("1", {})
    require(slot.get("data_type") == 4 and isinstance(slot.get("data_value"), dict), "Missing native test table")
    existing = old_slots.get("1", {}).get("data_value", {})
    require(isinstance(existing, dict), "Cannot verify previous test-slot data")
    for match, value in expected.items():
        run, n = match.split(".r")
        name = f"t{run}r{n}p1"
        require(name not in existing, "Unexpected reuse of a match from the pre-run archive")
        require(slot["data_value"].pop(name, None) == value, "Native archive receipt disagrees with the locked payload")
    if "1" not in old_slots:
        require(slot == {"data_type": 4, "data_value": {}}, "Unrelated field in new training slot")
        del slots["1"]
    require(canonical(before) == canonical(after), "Another training record, player, slot or account field changed")
    return {"single_field_grants": len(expected), "other_archive_data_unchanged": True}


def verify(writer, reader, before=None, after=None):
    written, loaded = read_native(writer), read_native(reader)
    w, r = written[0]["run"], loaded[0]["run"]
    require(re.fullmatch("[0-9a-f]{32}", w) and re.fullmatch("[0-9a-f]{32}", r) and w != r,
            "Expected separate native runs")
    sessions = [{entry["session"] for entry in events(rows, "READY")} for rows in (written, loaded)]
    require(len(sessions[0]) == len(sessions[1]) == 1 and sessions[0] != sessions[1],
            "Reader did not start a new native session")
    grants = events(written, "TRAINING_PAYLOAD")
    expected_matches = [f"{w}.r{n}" for n in range(1, 12)]
    require([row["match"] for row in grants] == expected_matches and all(row["player"] == "1" for row in grants),
            "Expected exactly one locked receipt per match in the writer suite")
    require([row["outcome"] for row in grants] == ["loss"]*10+["win"]
            and all(int(row["ticks"]) < 2400 for row in grants[:-1]) and int(grants[-1]["ticks"]) == 2400,
            "Writer did not complete ten early defeats and a full-length victory")
    expected = {}
    for row in grants:
        locked = one(written, "TRAINING_LOCK", match=row["match"])
        require(all(locked[k] == row[k] for k in ("reason", "outcome", "kills", "level", "xp", "total_xp", "ticks")),
                "Player reward disagrees with the team's locked training result")
        expected[row["match"]] = receipt(row)
    end = one(loaded, "ROUND_READ_END", writer=w, cases=len(expected), failures=0)
    require(not events(loaded, "ROUND_READ_ERROR") and not events(loaded, "TRAINING_PAYLOAD")
            and not events(loaded, "TRAINING_LOCK"), "Unexpected readback error or settlement in second process")
    reads = events(loaded, "ROUND_REOPEN")
    require([row["match"] for row in reads] == expected_matches, "Missing, repeated, or unexpected native readback")
    for row in reads:
        require(row["receipt"] == expected[row["match"]] and row["writer"] == w and row["player"] == "1"
                and row["_index"] < end["_index"], "Reopened receipt does not reproduce the original reward and statistics")
    require(bool(before) == bool(after), "Pass both native archive snapshots")
    report = {"writer_run": w, "reader_run": r, "distinct_native_sessions": 2, "receipts_reopened": len(reads),
              "win_training_points": 1, "loss_training_points": 0,
              "total_training_points": sum(int(row["reward"]) for row in grants),
              "config_version": "v1", "passed": True}
    if before:
        report["archive_comparison"] = audit_storage(before, after, expected)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("writer", type=Path)
    parser.add_argument("reader", type=Path)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--after", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.writer, args.reader, args.before, args.after)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(1, f"FAIL: {exc}\n")
    output = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")
    print(output)

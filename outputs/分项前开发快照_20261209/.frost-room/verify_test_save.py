"""Verify a Y3 writer/reader pair, optionally against two full local archive snapshots."""

import argparse
import json
from pathlib import Path
import re

from verify_choices import events, one, read_native, require


def phase(path, expected):
    rows = read_native(path)
    ready = one(rows, "READY", players=1, roster=1)
    start = one(rows, "SAVE_PHASE", phase=expected, player=1, slot=1)
    token = start["token"]
    require(re.fullmatch("[0-9a-f]{32}", token) and re.fullmatch("[0-9a-f]{32}", start["run"]),
            "Malformed test token or native run ID")
    guard, probe = "guard-" + token, "probe-" + token
    writer = [
        ("fresh_test_key", 1, "nil", "-"),
        ("seed_existing_progress", 1, "submitted", "-"),
        ("injected_write_failure_reported", 0, "write_failed", "injected_test_failure"),
        ("failure_keeps_existing_progress", 1, guard, "-"),
        ("failure_leaves_new_key_empty", 1, "nil", "-"),
        ("injected_upload_failure_reported", 0, "upload_failed", "injected_test_failure"),
        ("native_retry_requested", 1, "already_present", "-"),
        ("duplicate_preserves_value", 1, "already_present", "-"),
        ("conflicting_value_rejected", 0, "conflict", "-"),
        ("retry_keeps_existing_progress", 1, guard, "-"),
        ("same_session_probe", 1, probe, "-"),
    ]
    checks = writer if expected == "write" else [
        ("reopened_guard", 1, guard, "-"),
        ("reopened_probe", 1, probe, "-"),
    ]
    end = one(rows, "SAVE_END", phase=expected, token=token, failures=0, cases=len(checks))
    require(not events(rows, "SAVE_ERROR") and len(events(rows, "SAVE_PHASE")) == len(events(rows, "SAVE_END")) == 1,
            "Save test reported a failure or repeated a phase")
    cases = events(rows, "SAVE_CASE")
    require(len(cases) == len(checks) and ready["_index"] < start["_index"] < cases[0]["_index"]
            and cases[-1]["_index"] < end["_index"], "Cases did not run between the expected phase markers")
    for row, (name, ok, status, detail) in zip(cases, checks):
        require((row["name"], row["pass"], row["ok"], row["status"], row["detail"])
                == (name, "1", str(ok), status, detail), f"Unexpected native outcome for {name}")
    return {"run": start["run"], "session": ready["session"], "token": token, "player": start["player"],
            "slot": start["slot"], "cases": [v[0] for v in checks]}


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def snapshot(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(data, dict), "Invalid archive root")
    for role in data.values():
        require(isinstance(role, dict) and isinstance(role.get("archive"), dict), "Invalid archive role")
        for slot in role["archive"].values():
            if slot.get("data_type") == 4:
                payload = slot["data_value"]
                if isinstance(payload, str):
                    try:
                        decoded = json.loads(payload)
                    except json.JSONDecodeError:
                        continue  # Compare opaque legacy payloads exactly.
                    if isinstance(decoded, dict):
                        slot["data_value"] = decoded
    return data


def compare_archives(before_path, after_path, run):
    before, after = snapshot(before_path), snapshot(after_path)
    require(before.keys() == after.keys(), "Player roster changed between archive snapshots")
    seat, slot = int(run["player"]), run["slot"]
    owners = [key for key, role in after.items() if role.get("role_id") == seat]
    require(len(owners) == 1, "Cannot uniquely identify the native test account")
    owner = owners[0]
    old_slots, new_slots = before[owner]["archive"], after[owner]["archive"]
    data = new_slots.get(slot, {})
    require(data.get("data_type") == 4 and isinstance(data.get("data_value"), dict), "Missing native JSON player table")
    fields = data["data_value"]
    token = run["token"]
    for prefix, stem in (("g", "guard-"), ("p", "probe-")):
        key = prefix + token
        require(key not in old_slots.get(slot, {}).get("data_value", {}), "The supposedly fresh key already existed")
        require(fields.pop(key, None) == stem + token, "Missing or incorrect persisted test field")
    if slot not in old_slots:
        require(data == {"data_type": 4, "data_value": {}}, "Unexpected data in newly materialized test slot")
        del new_slots[slot]
    require(canonical(before) == canonical(after), "An unrelated player, slot, field, or value changed")
    return {"added_test_fields": 2, "other_archive_data_unchanged": True}


def verify(writer_path, reader_path, before_path=None, after_path=None):
    writer = phase(writer_path, "write")
    reader = phase(reader_path, "read")
    require(writer["run"] != reader["run"] and writer["session"] != reader["session"],
            "Distinct Y3 runs and native sessions are required")
    require(all(writer[k] == reader[k] for k in ("token", "player", "slot")), "Writer and reader do not match")
    for_writer = re.fullmatch(r"lua_player\d+_(.+)\.log", writer_path.name)
    for_reader = re.fullmatch(r"lua_player\d+_(.+)\.log", reader_path.name)
    if for_writer and for_reader:
        require(for_writer[1] == for_reader[1], "Native player logs belong to different account names")
    result = {"passed": True, "writer_run": writer["run"], "reader_run": reader["run"],
              "same_test_token": True, "same_player_slot": True, "distinct_native_sessions": 2,
              "test_errors_injected": ["write_failed", "upload_failed"],
              "writer_cases": writer["cases"], "reader_cases": reader["cases"]}
    require(bool(before_path) == bool(after_path), "Pass both archive snapshots together")
    if before_path:
        result["archive_comparison"] = compare_archives(before_path, after_path, writer)
    return result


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

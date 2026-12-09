"""Decode the solo settings and boss-edge playtest receipts for QA_018."""
import argparse
import json
from pathlib import Path
import re


MARK = re.compile(r"\[MIFA_TEXT\] (\w+) (mifa_[\w]+\.lua):(\d+) ([0-9a-f]+)$")


def decode(log, suite, end_pattern):
    lines = log.read_text(encoding="utf-8-sig").splitlines()
    if not any(re.search(end_pattern, line) for line in lines):
        raise ValueError(f"{suite} did not finish successfully: {log}")
    rows = []
    for number, line in enumerate(lines, 1):
        if "event=QA018_ASSET_NAME " in line:
            match = re.search(r"kind=(sound|model) id=(\d+) label=(.*?) run=", line)
            if not match:
                raise ValueError(f"Invalid asset-name receipt: {line}")
            kind, resource_id, label = match.groups()
            folder = "maps/EntryMap/editor_table/soundall" if kind == "sound" else "editor_table/editormodel"
            rows.append(dict(source=f"MifaExpeditionArena/{folder}/{resource_id}.json",
                             location="/name", category="runtime_asset_metadata", text=label,
                             method="audio_key_to_str" if kind == "sound" else "model_key_to_str",
                             resource_id=int(resource_id), suite=suite, receipt=f"{log.name}#L{number}"))
        if "event=PLAYER_RESOURCE_NAME " in line:
            match = re.search(r"key=official_res_1 name=(.*?) balance=([-\d.]+) run=", line)
            if not match or match[1] != "铸辉币":
                raise ValueError(f"Unexpected name for official_res_1: {line}")
            rows.append(dict(source="MifaExpeditionArena/campinfo.json",
                             location="/role_res_types/0/items/1/name", category="runtime_resource_name",
                             text=match[1], method="get_res_name", suite=suite,
                             receipt=f"{log.name}#L{number}"))
        if "[MIFA_TEXT]" not in line:
            continue
        method, module, at, encoded = MARK.search(line).groups()
        value = bytes.fromhex(encoded).decode("utf-8")
        rows.append(dict(source=f"MifaExpeditionArena/maps/EntryMap/script/{module}",
                         location=f"L{at}", category="runtime_widget", text=value,
                         method=method, suite=suite, receipt=f"{log.name}#L{number}"))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path, required=True)
    parser.add_argument("--boss", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    settings = decode(args.settings, "settings", r"event=LOCAL_SETTINGS_END failures=0\b")
    if sum(r["category"] == "runtime_resource_name" for r in settings) != 1:
        raise ValueError("Missing or repeated resource-name readback in settings receipt")
    assets = [r["resource_id"] for r in settings if r["category"] == "runtime_asset_metadata"]
    if sorted(assets) != [200766, *range(134299892, 134299903)]:
        raise ValueError("Missing or repeated native sound/model-name readback")
    boss = decode(args.boss, "boss_edges", r"event=BOSS_TEST_END cases=\d+ failures=0\b")
    rows = settings + boss
    for module, phrases in {
        "camera": ["跟随镜头 · 近景", "跟随镜头 · 标准", "本地音量 · 0%", "本地音量 · 50%", "本地音量 · 100%"],
        "choice_view": ["选择成长方向", "为术式调律", "已选", "已调律为"],
        "boss_attacks_view": ["追踪锁定"],
        "training_view": ["远征胜利", "击败渊脊长君", "个人击杀", "已提交"],
    }.items():
        values = [r["text"] for r in rows if r["source"].endswith(f"/mifa_{module}.lua")]
        for phrase in phrases:
            if not any(phrase in value for value in values):
                raise ValueError(f"Missing native UI sample: {module} / {phrase}")
    with args.output.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False), file=stream)
    print(f"settings={len(settings)} boss_edges={len(boss)} total={len(rows)}")


if __name__ == "__main__":
    main()

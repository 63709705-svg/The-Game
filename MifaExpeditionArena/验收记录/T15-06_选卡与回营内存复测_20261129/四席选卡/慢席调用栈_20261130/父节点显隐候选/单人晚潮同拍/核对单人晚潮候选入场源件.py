"""核对第 4 场单人晚潮的入场档、实际代码及已实测对照房。"""
from hashlib import sha256
import argparse
import json
from pathlib import Path


def file_digest(path):
    return sha256(path.read_bytes()).hexdigest()


def inventory(folder):
    entries = {}
    for base in ("MifaExpeditionArena", "tools"):
        for path in (folder / base).rglob("*"):
            relative = path.relative_to(folder)
            if path.is_file() and not {".log", "__pycache__"}.intersection(relative.parts):
                entries[relative.as_posix()] = file_digest(path)
    return entries


def slots(path):
    archive = json.loads(path.read_text(encoding="utf-8-sig"))
    return {seat["role_id"]: json.loads(seat["archive"]["2"]["data_value"]) for seat in archive.values()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("baseline_fixture", "layout_fixture", "frozen_profile"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    before, after = inventory(args.baseline_fixture), inventory(args.layout_fixture)
    assert set(before) == set(after)
    diff = {k: {"before": v, "prepared": after[k]} for k, v in before.items() if after[k] != v}
    card = "MifaExpeditionArena/maps/EntryMap/script/mifa_choice_view.lua"
    profile = "MifaExpeditionArena/archive/archive_storage.json"
    assert set(diff) == {card, profile}
    assert (before[card], after[card]) == (
        "39c15d313692da9e7718c5250191ef9f37e8ef8916c221c3584398b1d7381b21",
        "992edcc7167ca04b6995ce30ef827228910b6f2035496636d8cbab42b79cb16f")
    assert after[profile] == file_digest(args.frozen_profile) == "dc52a86d52ddefe5f8ec7ce2c042c707a89c7c9afdd43c7b6d6a27a3772dc5d8"
    start = slots(args.layout_fixture / profile)
    previous = slots(args.baseline_fixture / profile)
    totals = {k: len(v) for k, v in start.items()}
    assert totals == {1: 494, 2: 90, 3: 90, 4: 90}
    room = "1e4b4cc80e4240a6b0ce29afbc9d1d2e"
    for key, fields in start.items():
        assert fields == {k: v for k, v in previous[key].items() if room not in k}
    assert len(previous[1]) == 500
    config = args.baseline_fixture / "MifaExpeditionArena/maps/EntryMap/script/.log" / room / "performance/camp_options.json"
    result = dict(baseline_room=room, fixture_name=args.layout_fixture.name, files_checked=len(before),
                  initial_slot_2_keys=totals, changed_vs_previous_post_run_fixture=diff,
                  unchanged_old_entries=True, baseline_room_unique_fields_after_one_settlement=6,
                  prepared_sha256_over_sorted_paths_and_sha256=sha256("".join(
                      k + "\0" + after[k] + "\n" for k in sorted(after)).encode()).hexdigest(),
                  baseline_settings=json.loads(config.read_text(encoding="utf8")),
                  launch_arguments=["-CheckCampMemory", "-CampRegions", "-NaturalHeapWindow", "-Solo", "-GameCamera"])
    output = Path(__file__).with_name("入场文件与存档校验.json")
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(result["files_checked"], totals, result["prepared_sha256_over_sorted_paths_and_sha256"])


if __name__ == "__main__":
    main()

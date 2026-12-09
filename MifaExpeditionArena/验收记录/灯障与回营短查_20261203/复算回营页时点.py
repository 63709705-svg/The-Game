"""按同一进程的回营准备时点，复算旧房 P1 跨下一营的新增提交页（字节）。"""

import json
from collections import Counter
from pathlib import Path


SOURCES = Path(__file__).resolve().parents[1] / "T15_首局选卡与回营复查_20261203"
PAGE_BYTES = 4096
WINDOW_NS = 2_000_000_000


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def review_transition(transition, prepare_ns, frequency):
    assert transition["source_interval_tail_omissions"] == 0
    assert transition["following_interval_tail_omissions"] == 0
    seen = set()
    timing = Counter()
    phases = Counter()
    overlaps = Counter()
    unknown = 0
    for row in transition["rows"]:
        if row["following_checkpoint"] != "same_position_without_observed_reversal":
            continue
        page_count = 0
        for start, length in row["pages"]:
            page_count += length
            for offset in range(start, start + length):
                page = (row["reservation_tag"], offset)
                assert page not in seen
                seen.add(page)
        size = page_count * PAGE_BYTES
        assert size == row["bytes"]
        if row["status"] != "last_observed_commit":
            unknown += size
            continue
        # 比对纳秒与 QPC，用整数保留边界的精度。
        delta = row["commit_qpc"] * 1_000_000_000 - prepare_ns * frequency
        if delta < -WINDOW_NS * frequency:
            window = "early"
        elif delta <= WINDOW_NS * frequency:
            window = "within_2s"
        else:
            window = "later"
        timing[window] += size
        phases[f"{window}/{row['context']['phase']}"] += size
        calls = row["context"]["overlapping_project_call_intervals"]
        if calls:
            overlaps[" + ".join(sorted(calls))] += size
    assert sum(timing.values()) + unknown == len(seen) * PAGE_BYTES
    return dict(camps=transition["camps"], timed_B=timing, phase_B=phases,
                project_interval_overlap_B=overlaps, unassigned_B=unknown)


def review_room(path):
    room = path.parent
    source = read(path)
    stamps = read(room / "回营后250毫秒的108KiB提交.json")
    clock = read(room / "选卡长帧取栈与内存原生对时.json")
    assert source["run"] == stamps["room"] == clock["run"] == room.name
    assert source["full_camp_series_and_loss_free"] and not source["missing_camps"]
    anchors = {r["camp_number"]: r["prepare_ns"] for r in stamps["rows"]
               if r["seat"] == 1 and r["pid"] == source["pid"]}
    windows = []
    for transition in source["transitions"]:
        start, end = transition["camps"]
        if start in (1, 2) and end == start + 1:
            assert transition["following_camp"] == end + 1
            windows.append(review_transition(transition, anchors[end], clock["frequency_hz"]))
    assert [r["camps"] for r in windows] == [[1, 2], [2, 3]]
    return dict(room=room.name, pid=source["pid"], frequency_hz=clock["frequency_hz"], windows=windows)


if __name__ == "__main__":
    rooms = [review_room(p) for p in sorted(SOURCES.glob("*/P1暖局提交来源.json"))]
    print(json.dumps(rooms, ensure_ascii=False, indent=2))

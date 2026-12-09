"""逐级比较两行文字版与父节点候选。保留真实时间窗、申请寿命、提交页与未归属的申请。"""
from collections import Counter
from pathlib import Path
import argparse
import csv
import json
import runpy
import subprocess
import sys


HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p / "Playtest.ps1").is_file())
ALLOC = HERE.parents[3] / "回营内存" / "13_已有堆栈与分配来源"
REF = ALLOC / "单局自然晚潮分配"
FIT = ALLOC / "同值卡面更新复测" / "成员行与副标题画布专项"
RAW_FIT = FIT / "1e4b4cc80e4240a6b0ce29afbc9d1d2e"
BASE_COMMITS = REF / "自然晚潮逐笔真实扩堆调用栈.json"
NEW_COMMITS = "父节点候选实际扩堆.json"
COCOS = "heap_expand_game_stack_2"


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def extract(room, destination):
    core = ALLOC / "提交调用栈与页差"
    subprocess.run([sys.executable, "-B", core / "复算扩堆请求调用栈.py", room, destination / NEW_COMMITS], check=True)
    subprocess.run([sys.executable, "-B", core / "复算纹理读取全窗分配.py", room, destination,
                    "--matched-commits", BASE_COMMITS], check=True)
    subprocess.run([sys.executable, "-B", REF / "复算晚潮至回营的实际提交页.py", room, destination], check=True)


def menu_rows(metrics, center, hz):
    with (metrics / "扩堆同栈请求逐笔申请.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = [r for r in csv.DictReader(stream) if r["kind"] == COCOS and abs(int(r["qpc"]) / hz - center) <= .2]
    return sorted(rows, key=lambda r: int(r["qpc"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", type=Path)
    parser.add_argument("--out", type=Path, default=HERE)
    parser.add_argument("--already-extracted", action="store_true")
    args = parser.parse_args()
    assert args.room.name != RAW_FIT.name
    args.out.mkdir(parents=True, exist_ok=True)
    if not args.already_extracted:
        extract(args.room, args.out)
    pair = runpy.run_path(str(FIT.parent / "复算前后两次开牌与同窗申请.py"))
    geo = runpy.run_path(str(FIT.parent / "逐控件分解开牌申请和扩堆.py"))
    inputs = [(RAW_FIT, FIT, "画布候选实际扩堆.json"), (args.room, args.out, NEW_COMMITS)]
    reference = load(BASE_COMMITS)
    duration = min(pair["compare"](*v, reference) for v in inputs)
    cases = []
    native_settings = []
    sizes_by_level = {}
    for room, metrics, commit_name in inputs:
        settings = load(room / "performance" / "camp_options.json")
        native_settings.append({k: [x for x in v if not x.startswith(("lua_mifa_meta_profile@", "lua_mifa_run@"))] if k == "lua_options" else v for k, v in settings.items() if k != "run"})
        data = pair["compare"](room, metrics, commit_name, reference, common_duration=duration)
        commits = load(metrics / commit_name)
        pages = load(metrics / "单局五时点实际提交页.json")
        data["late_pages"] = pages["late_pages_at_later_scans"]
        hz = commits["header"]["qpc_frequency_hz"]
        exact_both = True
        for level, menu in data["menus"].items():
            assert menu["fully_in_trace"], (room.name, level, menu)
            rows = menu_rows(metrics, menu["first_choice_qpc_s"], hz)
            sizes = [int(r["size_B"]) for r in rows]
            if room == RAW_FIT:
                sizes_by_level[level] = sizes
                assert len(sizes) == 31 and sum(sizes) == 965973
            same = sizes == sizes_by_level[level]
            diff = Counter(sizes)
            diff.subtract(sizes_by_level[level])
            menu["ordered_cocos_request_sizes_B"] = sizes
            menu["identical_requests_in_original_31_control_order"] = same
            menu["cocos_requests_B"] = sum(sizes)
            menu["cocos_requests_freed_before_trace_end"] = sum(bool(r["ended_qpc"]) for r in rows)
            menu["new_minus_baseline_size_multiplicities"] = {str(k): v for k, v in sorted(diff.items()) if v}
            exact_both = exact_both and same
        if room == args.room and exact_both:
            controls = geo["run"](room, metrics, commits, data, center_widths={"队伍等级副标题": 368, "队伍成员": 240})
            write(args.out / "原序逐控件扩堆链接.json", controls)
        cases.append(data)
    assert native_settings[0] == native_settings[1]
    fixed = cases[0]
    candidate = cases[1]
    for k in ("seed", "hero_key", "players"):
        assert fixed["play"][k] == candidate["play"][k]
    field_starts = [r["play"]["from_battle_tick"] for r in cases]
    assert all(t >= 8520 for t in field_starts)
    for level, control in fixed["menus"].items():
        variant = candidate["menus"][level]
        for k in ("tick", "options", "pick", "click_source"):
            assert control[k] == variant[k], (level, k, control[k], variant[k])
    result = dict(baseline_room=RAW_FIT.name, candidate_room=args.room.name, common_seconds=duration,
                  observed_first_field_sample_ticks=field_starts,
                  first_sample_rule="First native field sample at or after tick 8520; per-menu comparisons use the actual native open QPC of each room.",
                  compared_native_settings=native_settings, cases=cases)
    write(args.out / "两场同拍开牌与原生分配.json", result)
    for case in cases:
        print(case["run"], {l: (v["tick"], len(v["ordered_cocos_request_sizes_B"]), v["cocos_requests_B"])
                            for l, v in case["menus"].items()}, case["late_pages"])


if __name__ == "__main__":
    main()

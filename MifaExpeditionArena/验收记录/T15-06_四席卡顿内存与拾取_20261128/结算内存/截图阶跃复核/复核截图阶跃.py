"""Compare native screenshot markers with Windows process private bytes, using only archived data."""
import argparse
import bisect
import csv
import ctypes
import json
import os
import re
import statistics
import struct
from pathlib import Path


HERE = Path(__file__).resolve().parent
GAME = HERE.parents[3]
RUNS = {"A": "5e1f9139a1a2488db7d4cf60c128c2dc", "B": "308e71b0c0974ab2ae76e24f646a7559"}
OFFSETS = [-25, -10, -3, 0, 3, 10, 25]
INTERVALS = list(zip(OFFSETS, OFFSETS[1:])) + [(-3, 3), (0, 25)]
MIB = 1024 ** 2


def idle():
    if os.name == "nt":
        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x40)


def source(run):
    for folder in HERE.parent.iterdir():
        if (folder / ("soak30_" + run + "_opening.png")).is_file() and (folder / "performance/process.csv").is_file():
            return folder
    return GAME / "maps/EntryMap/script/.log" / run


def events(folder):
    captures, samples, complete, gc = [], [], set(), {}
    with (folder / "lua_player01_test_account1.log").open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if not any(key in line for key in ("event=SOAK30_CAPTURE ", "event=SOAK30_SAMPLE ", "event=SOAK30_CYCLE_END ", "event=MEMDIAG_POINT stage=result_post_gc ", "event=MEMDIAG_POINT_END stage=result_post_gc ")):
                continue
            record = dict(re.findall(r"(\w+)=([^\s]+)", line))
            record.update(round=int(record["round"]), tick=int(record["tick"]), time=int(record["counter_ns"]) / 1e9)
            if record["event"] == "SOAK30_CAPTURE":
                captures.append(record)
            elif record["event"] == "SOAK30_SAMPLE":
                samples.append(record)
            elif record["event"] == "SOAK30_CYCLE_END":
                complete.add(record["round"])
            else:
                gc.setdefault(record["round"], {})[record["event"]] = record["time"]
    return captures, samples, complete, gc


def clocks(folder):
    with (folder / "performance/process.csv").open(encoding="utf-8-sig", newline="") as stream:
        records = [(float(row["qpc_s"]), int(row["private_B"])) for row in csv.DictReader(stream) if row.get("private_B")]
    return list(zip(*records))


def band(record):
    return min(record["tick"] // 2400, 4)


def interval_label(lo, hi):
    return f"{lo}..{hi}s"


def sample_at(qpc, private, at):
    index = bisect.bisect_right(qpc, at) - 1
    if index < 0 or index == len(qpc) - 1 and at > qpc[-1] or at - qpc[index] > 1:
        return None
    return qpc[index], private[index]


def native_sample(samples, times, time):
    return samples[max(0, bisect.bisect_right(times, time) - 1)]


def controls(shot, captures, samples, times, used, post_only=False):
    at = shot["time"]
    phase = native_sample(samples, times, at)["phase"]
    candidates = []
    for sample in samples:
        when = sample["time"]
        if sample["round"] != shot["round"] or band(sample) != band(shot) or sample["phase"] != phase:
            continue
        # Protect the previous 25s after each shot from use as a control observation.
        lookback = 25 if post_only else 50
        if abs(when - at) > 120 or any(when-lookback <= c["time"] <= when+25 for c in captures) or any(abs(when - u) < lookback for u in used):
            continue
        limits = [native_sample(samples, times, when + t) for t in (0 if post_only else -25, 25)]
        if any(v["round"] != shot["round"] or band(v) != band(shot) or v["phase"] in ("prepare", "result") for v in limits):
            continue
        if when - 25 < times[0] or when + 25 > times[-1]:
            continue
        candidates.append(sample)
    return min(candidates, key=lambda s: abs(s["time"] - at), default=None)


def capture_bands(captures, samples, times, qpc, private, shot, group, control, isolated, control_kind):
    output, endpoints = [], []
    for kind, record in [("capture", shot), (control_kind, control)]:
        if record is None:
            continue
        at = record["time"]
        near = native_sample(samples, times, at)
        row = dict(group=group, label=shot["label"], kind=kind, round=record["round"], tick=record["tick"],
                   phase_last_native=near["phase"], enemies_last_native=near["enemies"], orbs_last_native=near["orbs"],
                   qpc_s=round(at, 7), offset_to_capture_s=round(at-shot["time"], 3), isolated=isolated,
                   nearest_other_capture_s=round(min(abs(c["time"]-at) for c in captures if c is not record), 3))
        points = {}
        for offset in OFFSETS:
            if kind == "matched_post_only" and offset < 0:
                points[offset] = None
                continue
            point = sample_at(qpc, private, at+offset)
            points[offset] = point
            if point:
                endpoints.append(dict(group=group, label=shot["label"], kind=kind, offset_s=offset,
                                      request_or_control_qpc_s=round(at, 7), sampled_qpc_s=round(point[0], 7),
                                      age_before_target_s=round(at+offset-point[0], 5), private_B=point[1]))
        for lo, hi in INTERVALS:
            row[interval_label(lo, hi)] = round((points[hi][1] - points[lo][1])/MIB, 5) if points[hi] and points[lo] else None
        first = bisect.bisect_right(qpc, at)
        stop = bisect.bisect_right(qpc, at+3)
        if points[0] and first < stop:
            row["first_post_delay_s"] = round(qpc[first]-at, 5)
            row["first_post_minus_pre0_MiB"] = round((private[first]-points[0][1])/MIB, 5)
            peak = max(range(first, stop), key=private.__getitem__)
            row["largest_observed_first3s_delay_s"] = round(qpc[peak]-at, 5)
            row["largest_observed_first3s_minus_pre0_MiB"] = round((private[peak]-points[0][1])/MIB, 5)
        # Keep last observed process sample after final, when even the first 3s bin is censored.
        if shot["label"] == "final" and points[0] and 0 < qpc[-1]-at < 3:
            row["final_last_sample_delay_s"] = round(qpc[-1]-at, 4)
            row["final_last_minus_pre0_MiB"] = round((private[-1]-points[0][1])/MIB, 5)
        output.append(row)
    return output, endpoints


def write_csv(name, rows):
    with (HERE / name).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)


def analyze(rows, groups):
    output = {}
    for name, lo, hi in [(interval_label(a, b), a, b) for a, b in INTERVALS]:
        pairs = []
        for row in rows:
            if row["group"] not in groups or row["kind"] != "capture" or not row["isolated"] or row[name] is None:
                continue
            control = next((r for r in rows if r["group"] == row["group"] and r["label"] == row["label"] and r["kind"] == "matched_no_capture"), None)
            if control and control[name] is not None:
                pairs.append((row[name], control[name]))
        if pairs:
            shots, controls = zip(*pairs)
            diff = [s-c for s,c in pairs]
            output[name] = dict(n=len(pairs), shot_median=round(statistics.median(shots), 4),
                                control_median=round(statistics.median(controls), 4), paired_median=round(statistics.median(diff), 4),
                                paired_positive=sum(d > 0 for d in diff), paired_negative=sum(d < 0 for d in diff),
                                shot_min=round(min(shots), 4), shot_max=round(max(shots), 4))
    return output


def gc_windows(group, selected_rounds, gc, captures, qpc, private):
    windows = []
    for number in selected_rounds:
        first = gc[number]["MEMDIAG_POINT"]
        last = gc[number]["MEMDIAG_POINT_END"]
        before = max((s for s in captures if s["time"] <= first), key=lambda s:s["time"])
        after = min((s for s in captures if s["time"] >= last), key=lambda s:s["time"], default=None)
        assert not any(first <= shot["time"] <= last for shot in captures)
        local = private[bisect.bisect_left(qpc, first):bisect.bisect_right(qpc, last)]
        windows.append(dict(group=group, round=number, start_qpc_s=round(first, 7), end_qpc_s=round(last, 7),
                            samples=len(local), median_private_MiB=round(statistics.median(local)/MIB, 4),
                            previous_capture=before["label"], seconds_since_previous=round(first-before["time"], 3),
                            next_capture=after["label"] if after else "",
                            seconds_to_next=round(after["time"]-last, 3) if after else None))
    return windows


def write_report(rows, holds, report):
    summary = report["all_matched_isolated"]
    photos = [r for r in rows if r["kind"] == "capture"]
    field = [r for r in photos if r["label"] != "final"]
    counts = [sum(r["group"] == g for r in field) for g in RUNS]
    rising = sum(r["0..3s"] > 0 for r in field)
    falling = sum(r["3..10s"] < 0 for r in field)
    delta = summary["0..25s"]
    strict = [r for r in rows if r["kind"] == "matched_no_capture"]
    post_only = [r for r in rows if r["kind"] == "matched_post_only"]
    lines = ["# 长测截图与 Windows 私有内存", "",
             f"A 组纳入 {len(report['A']['complete_rounds'])} 局、{counts[0]} 张野外截图。B 组纳入 {len(report['B']['complete_rounds'])} 局、{counts[1]} 张野外截图。"
             f"全部野外截图中，{rising}/{len(field)} 张在 API 返回后 0 至 3 秒的 Private Bytes 增加，{falling}/{len(field)} 张在 3 至 10 秒回落。"
             f"可独立配对的 {delta['n']} 张截图，0 至 25 秒相对同阶段对照的增量中位数为 {delta['paired_median']:+.2f} MiB，{delta['paired_positive']} 正、{delta['paired_negative']} 负。", "",
             "## 同局同阶段对照", "",
             "下表单位为 MiB。逐对差取同一张截图与其对照窗口各自的终点减起点，再对两者差值取中位数。前后均用同一原生 QPC 对齐。", "",
             "| 相对截图 API 返回的区间 | 配对数 | 截图窗中位增量 | 对照窗中位增量 | 逐对差中位数 | 正差/负差 |",
             "|---|---:|---:|---:|---:|---:|"]
    for key, s in summary.items():
        lines.append(f"| {key} | {s['n']} | {s['shot_median']:+.2f} | {s['control_median']:+.2f} | "
                     f"{s['paired_median']:+.2f} | {s['paired_positive']}/{s['paired_negative']} |")
    lines += ["", "## 正式结算窗", "",
              "表中稳定窗从原生 MEMDIAG_POINT 到同局 MEMDIAG_POINT_END。以窗内全部 Windows Private Bytes 样本的中位数复现正式验收取值。", "",
              "| 房间 | 局次 | 稳定窗中位数 MiB | 窗开始距上一张截图（秒） | 窗结束距下一张截图（秒） |",
              "|---|---:|---:|---:|---:|"]
    for h in holds:
        gap = f"{h['seconds_to_next']:.3f}" if h['seconds_to_next'] is not None else "尚无后续截图"
        lines.append(f"| {h['group']} | {h['round']} | {h['median_private_MiB']:.3f} | {h['seconds_since_previous']:.3f} | {gap} |")
    lines += ["", f"结算后各个正式窗口离上一张截图至少 {min(h['seconds_since_previous'] for h in holds):.3f} 秒。"
              "上一张图的 3 秒峰值出现在这些窗口之前。战斗中的截图、敌人生成和界面变化一直同时存在，这项观察只能定位截图的短期影响。"
              "要估计截图本身留下的长期私有内存，需要同负载的截图与无截图对照。", "",
              "末次营地截图靠近停采。以下是最后一次可见 Windows 样本，仅用于说明尾样本受截图影响的程度。", ""]
    for r in photos:
        if r.get("final_last_sample_delay_s") is not None:
            lines.append(f"- {r['group']} 组尾样本在截图标记后 {r['final_last_sample_delay_s']:.3f} 秒，"
                         f"较标记前增加 {r['final_last_minus_pre0_MiB']:+.2f} MiB。该截图的 3、10、25 秒端点都缺失。")
        elif r["label"] == "final":
            lines.append(f"- {r['group']} 组最后一张图的后续覆盖见逐图表，缺失端点留空。")
    png = sorted({r.get("actual_PNG_px","未验") for r in photos})
    first = [r["first_post_minus_pre0_MiB"] for r in field]
    first_lags = [r["first_post_delay_s"] for r in field]
    lines += ["", "## 时标与取样", "",
              "- 原生测试先调用 GameAPI.screenshot_func_for_lua，再读取 python.debug_ns_timestamp() 记录 SOAK30_CAPTURE。标记位于 API 返回后，PNG 完成写盘时刻未单独记录。"
              f"已核对 {sum('actual_PNG_px' in r for r in photos)}/{len(photos)} 个指定文件的 PNG 头，像素为 {'、'.join(png)}。"
              "内存取自同 PID 的 performance/process.csv，由 Windows 进程计数器提供。",
              f"- 两场 Windows 私有内存采样间隔中位数分别为 {report['A']['process_period_median_s']:.3f}、{report['B']['process_period_median_s']:.3f} 秒。"
              "各端点取目标 QPC 时刻之前最近样本，最多滞后 1 秒。进程采样停止后不做外推。采样端点表保留了每个真实 QPC 和原始字节值。",
              f"- 野外截图返回后第一个 Windows 样本落在 {min(first_lags):.3f} 至 {max(first_lags):.3f} 秒。"
              f"其中 {sum(d>0 for d in first)}/{len(first)} 个超过标记前最近样本，增量中位数 {statistics.median(first):+.2f} MiB。"
              "因此单个采样点不能进一步区分 API 返回之前的同步分配与之后的异步工作。",
              "- 正式战斗按 mifa_expedition.lua 的 0、2400、4800、7200 拍分段。对照中心取同局、同段、相同原生阶段的最近 SOAK30_SAMPLE，允许距截图最多 120 秒。"
              "严格对照前后各 25 秒均在同一战斗分段，期间与任一截图后 25 秒隔开，不重复使用相互重叠的严格对照。"
              "开场以及第一局早段相隔约 18.5 秒，这两张和最后的营地截图均排除在配对汇总外。",
              f"- 共 {len(strict)} 个严格对照。另有 {len(post_only)} 个后窗补充对照，只保证对照后 25 秒处于同段且未暴露于截图后 25 秒；可与其他对照重用，在逐图表中标成 matched_post_only。"
              "补充对照仅用于逐图核查。独立汇总仅计严格匹配且前后未混入相邻截图的记录。", "",
              "## 复现", "",
              "在工作区用随包 Python 执行本目录的 复核截图阶跃.py。若 B 房仍在 Y3 原始目录，传入 --captures 和本机 Y3 的 LocalData/MifaArenaCaptures 路径。"
              "可用 --b-rounds 限制只读取到指定已结算局次。", "",
              f"A 房 `{RUNS['A']}`，B 房 `{RUNS['B']}`。原始目录由汇总 JSON 的 source 字段指向。"
              "逐图表包含当时的场上单位与灵屑数，供核对战斗负载。", "",
              "[逐图及同局对照](逐图及同局对照.csv) · [采样端点](采样端点.csv) · [结算稳定窗与截图间距](结算稳定窗与截图间距.csv) · [数值汇总](汇总.json) · [复核脚本](复核截图阶跃.py)", ""]
    (HERE/"截图阶跃实测.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    idle()
    parser = argparse.ArgumentParser()
    parser.add_argument("--b-rounds", type=int, default=4)
    parser.add_argument("--captures", type=Path, help="Y3 LocalData/MifaArenaCaptures if a run has not yet been archived")
    args = parser.parse_args()
    rows, points, holds, report = [], [], [], {}
    for group, run in RUNS.items():
        folder = source(run)
        captures, samples, complete, gc = events(folder)
        qpc, private = clocks(folder)
        times = [s["time"] for s in samples]
        used = []
        selected = [c for c in captures if c["round"] in complete and (group == "A" or c["round"] <= args.b_rounds)
                    or c["label"] == "final" and (group == "A" or args.b_rounds >= 4)]
        selected_rounds = sorted(r for r in complete if group == "A" or r <= args.b_rounds)
        holds.extend(gc_windows(group, selected_rounds, gc, captures, qpc, private))
        # Place isolated regularly scheduled shots first to avoid spending their control on an overlapping opening shot.
        ordered = sorted(selected, key=lambda shot: (not shot["label"].startswith("r"), shot["time"]))
        paired = {}
        for shot in ordered:
            control = controls(shot, captures, samples, times, used) if shot["label"] != "final" else None
            if control:
                used.append(control["time"])
                paired[shot["label"]] = ("matched_no_capture", control)
        for shot in ordered:
            control_kind, control = paired.get(shot["label"], ("matched_post_only", None))
            if control is None and shot["label"] != "final":
                control = controls(shot, captures, samples, times, [], post_only=True)
            isolated = shot["label"] != "final" and not any(c is not shot and shot["time"]-50 <= c["time"] <= shot["time"]+25 for c in captures)
            data, endpoints = capture_bands(captures, samples, times, qpc, private, shot, group, control, isolated, control_kind)
            png = folder / shot["file"]
            if not png.is_file() and args.captures:
                png = args.captures / shot["file"]
            data[0]["file"] = shot["file"]
            if png.is_file():
                with png.open("rb") as image:
                    header = image.read(24)
                assert header[:8] == b"\x89PNG\r\n\x1a\n" and header[12:16] == b"IHDR", png
                data[0]["actual_PNG_px"] = "x".join(map(str,struct.unpack(">II", header[16:24])))
            rows.extend(data)
            points.extend(endpoints)
        report[group] = dict(run=run, source=str(folder.relative_to(GAME)), included_shots=len(selected),
                             complete_rounds=selected_rounds,
                             process_period_median_s=round(statistics.median(b-a for a,b in zip(qpc,qpc[1:])), 4))
    for name, groups in [("A", {"A"}), ("B", {"B"}), ("all", set(RUNS))]:
        report[name+"_matched_isolated"] = analyze(rows, groups)
    rows.sort(key=lambda r: (r["group"], r["qpc_s"] - r["offset_to_capture_s"], r["kind"]))
    write_csv("逐图及同局对照.csv", rows)
    write_csv("采样端点.csv", points)
    write_csv("结算稳定窗与截图间距.csv", holds)
    (HERE/"汇总.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(rows, holds, report)
    for group in ["A", "B", "all"]:
        print(group, json.dumps(report[group+"_matched_isolated"], ensure_ascii=True))


if __name__ == "__main__":
    main()

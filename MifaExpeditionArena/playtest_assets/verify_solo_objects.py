"""Verify the opt-in full-speed campaign telemetry and export its native object peaks."""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
import re


METRICS = ("enemies", "projectiles", "particles", "hero_shots", "spit_shots", "boss_shots", "areas")


def verify(log_path, directory, require_success=True):
    events = defaultdict(list)
    with log_path.open(encoding="utf-8", errors="replace") as raw:
        for line in raw:
            prefix, tag, body = line.partition("[MIFA] ")
            if tag:
                row = dict(re.findall(r"(\w+)=([^\s]+)", body))
                if "event" in row:
                    row["stamp"] = prefix[1:prefix.index("]")]
                    events[row["event"]].append(row)
    status = events["ART_TEST_END"]
    if len(status) != 1 or status[0]["owners"] != "1" or (require_success and status[0]["failures"] != "0"):
        raise ValueError("The solo campaign did not pass its native checks")
    if not events["PACE_RUN"] or events["PACE_RUN"][0]["speed"] != "1" or not events["BOSS_DEATH"]:
        raise ValueError("A real-time expedition through boss defeat is required")
    start, = events["PERF_START"]
    finish = events["PERF_END"][0] if len(events["PERF_END"]) == 1 else None
    if len(events["PERF_END"]) > 1 or (require_success and not finish):
        raise ValueError("Expected a single native PERF_END")
    marks = {r["source"]: {"counter_ns": int(r["counter_ns"]), "wall_s": int(r["wall_s"]), "tick": int(r["tick"])}
             for r in events["PERF_MARK"]}
    if marks and list(marks) != ["PACE_RUN", "BOSS_SPAWN", "BOSS_DEATH", "ART_TEST_END"]:
        raise ValueError("Native phase markers are incomplete or out of order")
    windows = []
    contiguous = 1
    for row in events["PERF_OBJECTS"]:
        item = {k: int(row[k]) for k in ("first", "last", "samples", "first_tick", "last_tick", "wall_s", *METRICS)}
        item.update(phase=row["phase"], counter_ns=int(row["counter_ns"]), log_time=row["stamp"])
        if (item["first"] != contiguous or item["last"] != contiguous + item["samples"] - 1
                or not 1 <= item["samples"] <= 20 or row["run"] != start["run"]):
            raise ValueError(f"Missing, duplicated or mixed control samples at {row['first']}")
        contiguous = item["last"] + 1
        windows.append(item)
    if not windows or (finish and contiguous != int(finish["samples"]) + 1):
        raise ValueError("The native object series is incomplete")
    phases = {w["phase"] for w in windows}
    if not {"prepare", "field", "seal", "choice", "boss1", "boss2", "boss3", "result"} <= phases:
        raise ValueError(f"Campaign phases missing. Found {sorted(phases)}")
    for metric in METRICS:
        if max(w[metric] for w in windows) < 1:
            raise ValueError(f"Expected to see at least one {metric}")
    if any(w["projectiles"] > sum(w[k] for k in ("hero_shots", "spit_shots", "boss_shots")) for w in windows):
        raise ValueError("Aggregate projectile peak exceeds its component peaks")

    def stats(rows):
        return {"windows": len(rows), "samples": sum(w["samples"] for w in rows),
                "peaks": {k: max(w[k] for w in rows) for k in METRICS}}

    fieldnames = ("phase", "first", "last", "samples", "first_tick", "last_tick", *METRICS, "wall_s", "counter_ns", "log_time")
    with (directory / "战斗对象分段峰值.csv").open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(windows)
    display = [{k.removeprefix("get_"): v for k, v in row.items() if k.startswith("get_")}
               for row in events["PERF_DISPLAY"]]
    campaign = stats(windows)
    result = {
        "run": start["run"], "source_log": str(log_path.resolve()), "logical_hz": 20,
        "start": {k: start[k] for k in ("wall_s", "counter_ns", "stamp")},
        "end": {k: finish[k] for k in ("wall_s", "counter_ns", "stamp")} if finish else None,
        "native_phase_marks": marks,
        "display_at_start_and_end": display, "campaign": campaign,
        "by_phase": {phase: stats([w for w in windows if w["phase"] == phase])
                     for phase in dict.fromkeys(w["phase"] for w in windows)},
        "first_window_at_peak": {k: next(w for w in windows if w[k] == campaign["peaks"][k]) for k in METRICS},
        "definitions": {
            "enemies": "存活普通敌人加存活首领，排除封像、灵屑与玩家。按全战场统计，包含镜头外。",
            "projectiles": "在同一控制拍将逐影珠（含分裂）、喷兽飞弹与首领弹体的在途实例相加。预警、区域、排队施法单列或排除。",
            "particles": "经 y3.particle.create 创建且 GameAPI.sfx_is_exist 返回存在的粒子特效实例。含弹体外观，不含 HUD、静态环境、模型内置效果与单颗 GPU 粒子；各指标可有重叠。",
            "areas": "伏燃印与蚀光涡的逻辑区域数，排除已经结束后仍在播放的尾迹。",
            "windows": "每 0.05 游戏秒采样一次。每 20 拍或阶段切换记录各列独立最大值；同段各分项峰值可在不同拍发生。",
            "timing": "first/last 为控制拍序号，first_tick/last_tick 为战斗拍；选卡期间战斗拍停走。wall_s 为本机 Unix 秒，counter_ns 为引擎高精度时钟读数。"
        },
        "native_checks": {k: status[0][k] for k in ("cases", "failures", "owners")},
    }
    (directory / "战斗对象峰值复核.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.log, args.directory)["campaign"], ensure_ascii=False))

"""Measure ordinary enemy population and kill spacing in a recorded single-player eight-minute expedition."""
import argparse
import hashlib
import json
from math import ceil
from pathlib import Path
from statistics import mean, median

from verify_orb_mod import read
from verify_choices import events, one, require


HZ = 20
STAGE = 120 * HZ


def audit(log, replay_index=None):
    report = audit_round(read(log), replay_index)
    report["日志文件"] = log.name
    report["日志SHA256"] = hashlib.sha256(log.read_bytes()).hexdigest()
    return report


def audit_round(rows, replay_index=None, *, field_defeat=None):
    start = one(rows, "PACE_RUN", players=1)
    rows = [r for r in rows if r["round"] == start["round"]]
    terminal = field_defeat if field_defeat is not None else one(rows, "EXPEDITION_BOSS_ENTER", tick=4 * STAGE)
    limit = int(terminal["tick"])
    require(0 < limit <= 4 * STAGE, "Invalid terminal field clock")
    rows = [r for r in rows if r["_index"] < terminal["_index"] and
            (int(r["tick"]) < limit or (field_defeat is not None and int(r["tick"]) == limit))]
    boundaries = [r for r in events(rows, "EXPEDITION_STAGE") if int(r["tick"]) < limit]
    require([int(r["tick"]) for r in boundaries] == list(range(0, limit, STAGE)),
            "Missing an ordinary expedition phase before the observed ending")
    births, deaths, active = {}, {}, set()
    counts = [0] * limit
    peaks = [0] * 4
    last_tick = 0
    frames = []
    samples = 0
    for r in rows:
        tick, event = int(r["tick"]), r["event"]
        require(last_tick <= tick, "Battle clock moved backwards before boss handoff")
        counts[last_tick:tick] = [len(active)] * (tick - last_tick)
        last_tick = tick
        if event == "ENEMY_SPAWN" and r["reason"] == "ok":
            actor = r["target"]
            require(actor not in births, "Duplicate enemy birth")
            births[actor] = tick
            active.add(actor)
            require(len(active) == int(r["alive"]), "Spawn and ledger disagree about living enemies")
        elif event == "UNIT_DIED" and r["team"] == "enemy":
            actor = r["target"]
            require(actor in active, "Death without a living spawn")
            active.remove(actor)
            deaths[actor] = tick
        elif event == "ACTOR_REMOVED" and r["team"] == "enemy":
            active.discard(r["target"])
        elif event == "PACE_SAMPLE":
            require(len(active) == int(r["enemies"]), "Independent game population differs from ledger")
            samples += 1
        elif event == "PACE_FRAME" and r["phase"] == "battle":
            require(int(r["battle"]) == tick, "Frame and combat clocks disagree")
            frames.append((tick, int(r["frame"]), len(active)))
        phase_index = min(tick, limit - 1) // STAGE
        peaks[phase_index] = max(peaks[phase_index], len(active))
    counts[last_tick:] = [len(active)] * (len(counts) - last_tick)
    directed = [(r["actor"], int(r["tick"])) for r in events(rows, "EXPEDITION_SPAWN", result="ok")]
    native = [(r["target"], int(r["tick"])) for r in events(rows, "ENEMY_CREATED")]
    require(list(births.items()) == directed == native, "Encounter contains units outside the ordinary spawn decisions")
    require(samples > 0, "Missing native population observations")

    screen_rows = events(rows, "PACE_SCREEN")
    if screen_rows:
        game_samples = events(rows, "PACE_SAMPLE")
        require(len(screen_rows) == len(game_samples) and all(
            a["tick"] == b["tick"] and int(a["enemies"]) == int(b["total"]) and
            int(b["width"]) > 0 and int(b["height"]) > 0 and 0 <= int(b["projected"]) <= int(b["total"])
            for a, b in zip(game_samples, screen_rows)), "Per-second screen and simulation samples disagree")
    stages = []
    for stage, label in enumerate(boundaries):
        first, end = stage * STAGE, min((stage + 1) * STAGE, limit)
        count_until = end + int(field_defeat is not None and end == limit)
        alive = counts[first:end]
        kills = [t for t in deaths.values() if first <= t < count_until]
        gaps = [(b - a) / HZ for a, b in zip(kills, kills[1:])]
        stages.append({
            "起止战斗秒": [first / HZ, end / HZ], "阶段": label["name"],
            "自然生成只数": sum(first <= t < count_until for t in births.values()), "击杀只数": len(kills),
            "全图活怪峰值": peaks[stage], "按战斗拍加权的平均活怪数": round(mean(alive), 3),
            "全图空场秒数": alive.count(0) / HZ,
            "击杀间隔样本数": len(gaps), "段内击杀间隔中位秒": median(gaps) if gaps else None,
            "段内击杀间隔P95秒": sorted(gaps)[ceil(.95 * len(gaps)) - 1] if gaps else None,
        })
        if screen_rows:
            inside = [int(r["projected"]) for r in screen_rows if first <= int(r["tick"]) < end]
            stages[-1]["镜头投影"] = {"样本数": len(inside), "平均": round(mean(inside), 2) if inside else None,
                                   "中位数": median(inside) if inside else None, "最大": max(inside, default=None),
                                   "说明": "每战斗秒检查存活普通怪脚下中心是否投影在窗口内。与实际可辨模型数分别记录。"}
    report = {
        "运行编号": start["run"], "配置": start["profile"], "操作策略": start["policy"],
        "采样说明": "战斗时间以每秒20拍累计，选卡停表。以出生和实际死亡或移除维护全图普通活怪数。"
                   "平均按每拍结束时的活数计算，峰值含同拍内短暂存活。击杀间隔只比较同一阶段相邻两次击杀。",
        "游戏内额外核对的存量样本数": samples, "分段": stages,
    }
    if replay_index:
        index = json.loads(replay_index.read_text(encoding="utf-8-sig"))
        require(index["run"] == start["run"], "Replay index belongs to another game")
        hold = set(index["held_previous_frame"])
        fps = index["playback_multiplier"] / index["sampled_control_seconds"]
        positions = []
        for second in range(30, 480, 60):
            tick, frame, population = next(f for f in frames if f[0] >= second * HZ and f[1] not in hold)
            require(tick / HZ - second <= 1 and 1 <= frame <= index["expected_samples"],
                    "Cannot match planned time to a fresh frame within one second")
            positions.append({"预定战斗秒": second, "实际战斗秒": tick / HZ, "原生采样帧号": frame,
                              "归档视频播放秒": (frame - 1) / fps, "该帧日志全图活怪": population})
        video = replay_index.parent / index["video"]
        report["回放"] = {"文件": video.name, "SHA256": hashlib.sha256(video.read_bytes()).hexdigest(),
                        "说明": "每隔60战斗秒取一帧，从30秒开始。全图活数来自日志，镜头内可见数须在相应原图另行点数。",
                        "定位": positions}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--replay-index", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = json.dumps(audit(args.log, args.replay_index), ensure_ascii=False, indent=2, allow_nan=False)
    if args.out:
        args.out.write_text(result + "\n", encoding="utf-8")
    else:
        print(result)

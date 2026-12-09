"""复核本目录中的四局占位实机记录。使用工作区随包 Python。"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean, median
import struct
import sys

folder = Path(__file__).resolve().parent
project = next(p for p in folder.parents if (p / "header.project").is_file())
sys.path[:0] = [str(project / "playtest_assets"), str(project)]
from summarize_present import summarize
from verify_choices import one, events, require
from verify_full_expeditions import xp_ledger
from verify_memory_attribution import points, trend
from verify_orb_mod import read
from verify_soak30 import read_frames


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def qpc(row):
    return int(row["counter_ns"]) / 1e9


def check():
    run = "d1395000ffce4607a193af71d6bb7261"
    raw = folder / run
    perf = raw / "performance"
    log, = raw.glob("lua_player*.log")
    manifest = read_json(folder / "原件SHA256.json")
    for relative, entry in manifest.items():
        contents = (folder / relative).read_bytes()
        require(len(contents) == entry["字节"] and sha256(contents).hexdigest() == entry["SHA256"], relative)
    model = read_json(perf / "expedition-inputs.json")
    require(model["run"] == run and model["changed_during_test"] == [], "输入文件在测量期间有变动")
    hashes = model["files_sha256"]
    require(len(hashes) == 1490 and all(len(value) == 64 for value in hashes.values()), "输入指纹记录不全")
    model_digest = sha256(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    rows = read(log)
    require({r["run"] for r in rows} == {run} and {r["client"] for r in rows} == {"1"}, "混入其他场次")
    identity = read_json(perf / "target.json")
    require(identity["run"] == run and identity["image"].lower() == "game_x64h.exe", "监督进程不同")
    begin, end = one(rows, "SOAK30_BEGIN"), one(rows, "SOAK30_END")
    require(begin["speed"] == "1" and begin["required_rounds"] == "4" and end["failures"] == "1", "驱动终态不符")
    require(not events(rows, "SOAK30_FINISH") and not events(rows, "SOAK30_CYCLE_DEFEAT"), "收尾或受控击倒与档案不符")
    capture_events = events(rows, "SOAK30_CAPTURE")
    images = sorted((folder / "实机截图").glob("*.png"))
    require({image.name for image in images} == {row["file"] for row in capture_events}
            and len(images) == len(capture_events) == 14, "截图与原生请求不符")
    image_rows = {}
    for row in capture_events:
        data = (folder / "实机截图" / row["file"]).read_bytes()
        require(data.startswith(b"\x89PNG\r\n\x1a\n") and data.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82"), "PNG不完整")
        image_rows[row["label"]] = {"文件": row["file"], "战斗拍": int(row["tick"]), "尺寸": struct.unpack(">II", data[16:24])}
    expected = {"opening", "middle"} | {f"r{n}_{label}" for n in range(1, 5) for label in ("early", "middle", "late")}
    require(set(image_rows) == expected, "截图阶段不符")

    final_sample = events(rows, "SOAK30_SAMPLE", round=4)[-1]
    # The defeat has a combat tick but no QPC field. Stop Present analysis at the last native QPC before death.
    frames, frame_meta = read_frames(perf / "frames", identity["pid"], qpc(begin), qpc(final_sample))
    rounds = []
    balance = 0
    for number in range(1, 5):
        rr = [row for row in rows if row["round"] == str(number)]
        payload = one(rr, "TRAINING_PAYLOAD", player=1)
        boss = events(rr, "EXPEDITION_BOSS_ENTER")
        require([int(r["tick"]) for r in boss] == ([9600] if number <= 3 else []), "首领交接与局时不合")
        limit = 9600 if boss else int(payload["ticks"])
        field_marks = events(rr, "SOAK30_FIELD_STAGE")
        require([r["stage"] for r in field_marks] == (["1", "2", "3", "4", "boss"] if boss else ["1", "2", "3", "4"]), "缺少阶段")
        early = one(rr, "SOAK30_FIELD_STAGE", stage="4", tick=7200)
        last = field_marks[-1] if boss else final_sample
        left, right = qpc(early), qpc(last)
        frame_stats = summarize(frames, left, right)
        require(frame_stats["count"] > 0, "缺少后期帧间隔")
        screens = [r for r in events(rr, "PACE_SCREEN") if 7200 <= int(r["tick"]) < limit]
        population = [r for r in events(rr, "PACE_SAMPLE") if 7200 <= int(r["tick"]) < limit]
        require([(r["tick"], r["total"]) for r in screens] == [(r["tick"], r["enemies"]) for r in population]
                and screens and all(0 <= int(r["projected"]) <= int(r["total"]) for r in screens), "镜头与存活数不符")
        visible = [int(r["projected"]) for r in screens]
        online = [int(r["total"]) for r in screens]
        ledger = xp_ledger(rr)
        account = one(rr, "ACCOUNT_OPERATION", action="settle")
        save = one(rr, "TRAINING_SAVE", player=1)
        balance += int(payload["reward"])
        require(payload["match"] == save["match"] == f"{run}.r{number}" and save["attempt"] == "1"
                and (save["status"], save["code"], account["status"]) == ("saved", "submitted", "submitted")
                and int(account["balance"]) == balance and int(account["revision"]) == number, "结算与写档回执不符")
        require((payload["outcome"], payload["reason"]) == (("win", "boss_defeated") if boss else ("loss", "all_down")),
                "实机终态不符")
        require(bool(events(rr, "BOSS_DEATH")) == bool(boss), "首领死亡与游戏结果不符")
        rounds.append({"局次": number, "原日志首末行": [rr[0]["_index"] + 1, rr[-1]["_index"] + 1],
                       "普通战斗拍": limit, "普通战斗秒": limit / 20, "结算拍": int(payload["ticks"]),
                       "结果": payload["outcome"], "原因": payload["reason"], "击杀": int(payload["kills"]),
                       "等级": int(payload["level"]), "灵屑账本": ledger, "奖励": int(payload["reward"]),
                       "保存状态": save["status"], "累计余额": balance, "存档修订": int(account["revision"]),
                       "后期帧时间": {"首末原生QPC秒": [left, right], "战斗起止拍": [7200, int(last["tick"])], **frame_stats},
                       "后期镜头": {"观察战斗拍": [int(screens[0]["tick"]), int(screens[-1]["tick"])], "样本数": len(visible),
                                "镜头投影平均": round(mean(visible), 2), "镜头投影中位数": median(visible),
                                "镜头投影峰值": max(visible), "全图活怪平均": round(mean(online), 2),
                                "全图采样峰值": max(online), "客户端尺寸": dict(Counter(f'{r["width"]}×{r["height"]}' for r in screens))}})
    fourth = [r for r in rows if r["round"] == "4"]
    death = one(fourth, "UNIT_DIED", team="hero")
    hit = one(fourth, "DAMAGE_APPLIED", key=death["key"])
    wiped = one(fourth, "PARTY_DEFEAT")
    failed, = [r for r in events(fourth, "SOAK30_CASE") if r["name"] == "eight_minute_field"]
    require((death["tick"], death["kind"], hit["before"], hit["actual"], wiped["living"], failed["pass"]) ==
            ("8955", "melee", "4.00", "0.00", "0", "0"), "第四局自然击倒链不符")

    native = {event: events(rows, event) for event in ("MEMDIAG_POINT", "MEMDIAG_POINT_END")}
    records = points(native, perf, identity, ("prepare", "result_pre_gc", "result_post_gc"))
    states = [("prepare", 0)]
    for n in (1, 2, 3):
        states.extend([("result_pre_gc", n), ("result_post_gc", n), ("prepare", n)])
    require([(r["stage"], r["cycle"]) for r in records] == states, "回收窗口或覆盖局次不符")
    post = [r for r in records if r["stage"] == "result_post_gc"]
    memory = []
    for r in post:
        native_objects = {k: int(r["native"][k]) for k in ("probe_units", "probe_particles", "probe_timers")}
        require(not any(native_objects.values()) and r["window_samples"] >= 2, "回收窗口存在残留或采样不足")
        memory.append({"局次": r["round"], "原生窗口": r["point"], "Windows采样": r["window_samples"],
                       "进程私有字节中位MiB": round(r["window_memory"]["process_private_B"]["median"] / 2**20, 2),
                       "工作集中位MiB": round(r["window_memory"]["process_ws_B"]["median"] / 2**20, 2),
                       "Lua回收前KiB": float(r["native"]["gc_before_kib"]),
                       "Lua回收后KiB": float(r["native"]["gc_after_kib"]), "追踪残留": native_objects})
    return {"运行编号": run, "资源": "玩法占位", "启动时工程输入文件": len(hashes), "进程": identity,
            "输入清单内容SHA256": model_digest, "运行中变更": model["changed_during_test"],
            "日志SHA256": sha256(log.read_bytes()).hexdigest(), "归档原件数": len(manifest),
            "普通战斗实际总秒": sum(r["普通战斗秒"] for r in rounds), "逐局": rounds,
            "原生截屏": image_rows, "主机帧时间元数据": frame_meta, "结算后回收": memory,
            "三轮GC首末与逐次比较": trend(post), "第四局近战伤害键": hit["key"],
            "缺失": ["第四局结算后 GC 与回营基线", "终场截图及 SOAK30_FINISH"],
            "说明": "末局击倒及保存有实机回执。末局第8955拍只有战斗时钟，帧时间统计保守截到第8937拍最后一次原生QPC，镜头末次观测为8940拍。"}


if __name__ == "__main__":
    result = check()
    (folder / "逐局复核.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(result["运行编号"], result["普通战斗实际总秒"], [r["结算拍"] for r in result["逐局"]])

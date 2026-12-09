"""Reconcile ten expedition restarts against one native client and its isolated account."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_account_storage import checksum, contents
from verify_round import NO_COMBAT, events, one, ordered, read_native, require


ROUNDS = 10
PAYOUT = 40


def account_fields(run, raw_path):
    archive = json.loads(raw_path.read_text(encoding="utf-8-sig"))
    owners = [entry for entry in archive.values() if entry.get("role_id") == 1]
    require(len(owners) == 1, "无法唯一定位原生 P1 存档")
    slot = owners[0]["archive"]["2"]
    require(slot["data_type"] == 4, "P1 槽 2 并非原生实时表")
    values = slot["data_value"]
    if isinstance(values, str):
        values = json.loads(values)
    # Prefix includes the namespace length. Alternate A/B chunks also belong
    # to this namespace, but never include another player's or run's keys.
    key = re.compile(r"(?:C[AB][1-9][0-9]*K)?A33NT" + run + r"(?:H|V1|[MP].+)")
    subset = {k: v for k, v in values.items() if key.fullmatch(k)}
    require(subset, "槽 2 中未找到本次隔离账号")
    return {"seat": 1, "slot": 2, "namespace": "T"+run, "fields": subset}


def ledger(profile, run, payloads):
    require((profile["seat"], profile["slot"], profile["namespace"]) == (1, 2, "T"+run),
            "提取的账号字段与本轮角色、数据槽或命名空间不符")
    fields = profile["fields"]
    root = "A33NT"+run
    indexed = [root+"M"+run+"Zdr"+str(n) for n in range(1, ROUNDS)]
    head_key = root+"H"
    keys = set(indexed+[head_key])
    require(keys == {k for k in fields if k.startswith(root)}, "原生账户头或历史交易索引的数量、局号不符")
    for k in fields:
        require(re.sub(r"^C[AB][1-9][0-9]*K", "", k) in keys, "账户摘录混入其他字段")
    head, head_chunks, _ = contents(fields, head_key)
    digest = head.pop("checksum")
    encoded = json.dumps(head, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    require(checksum(encoded) == digest, "账户头内容校验失败")
    require(head["version"] == 2 and head["revision"] == ROUNDS and head["balance"] == ROUNDS*PAYOUT
            and head["rank"] == 0 and head["migrated"] is False and head["hunt_unlocked"] is False,
            "第十局后账户余额、版本或独立测试账号状态不符")
    transactions = [contents(fields, k)[0] for k in indexed]+[head["last_op"]]
    require(head["last"] == transactions[-1]["receipt"], "账户头末次到账回执不一致")
    receipt_keys = ("player", "outcome", "reason", "ticks", "kills", "personal_kills", "level", "xp", "total_xp")
    for n, (op, payload) in enumerate(zip(transactions, payloads), 1):
        match = f"{run}.r{n}"
        receipt = op["receipt"]
        signature = "|".join([*(payload[k] for k in receipt_keys), "0"])
        require(op["id"] == match == receipt["match_id"] and op["kind"] == "settle" and op["signature"] == signature,
                f"第 {n} 局存档操作与原生结算载荷不一致")
        require(receipt["outcome"] == "loss" and receipt["base"] == receipt["total"] == PAYOUT
                and receipt["bonus"] == 0 and receipt["seal_success"] is False and receipt["unlocked_now"] is False,
                f"第 {n} 局持久化收益与失败局规则不符")
    return {"数据槽": 2, "测试命名空间": "T"+run, "历史交易索引数": len(indexed), "账户头末次交易数": 1,
            "唯一正额到账笔数": len(transactions), "余额": head["balance"], "修订号": head["revision"],
            "账户头分片数": head_chunks, "账户头校验": digest}


def button(round_rows, action, between):
    if action == "start":
        native = one(round_rows, "META_NATIVE_PROBE", action=action, player=1)
    else:
        native = one(round_rows, "ROUND_NATIVE_PROBE", action=action, source=1)
    require(native["path"].startswith("GameHUD."), "按钮未解析到真实 GameHUD")
    source = dict(action=action, source=1, origin="ui", attempt=int(action == "return"))
    sent = one(round_rows, "ROUND_INPUT_SENT", **source)
    confirmed = one(round_rows, "ROUND_INPUT_SYNC", accepted=1, reason="ok", **source)
    ordered(native, sent, between, confirmed)
    return native, confirmed


def check_flow(rows, run):
    ready = events(rows, "READY")
    sequence = [str(i) for i in range(1, ROUNDS+2)]
    require([r["round"] for r in ready] == sequence and int(ready[0]["session"]) > 0, "同一进程必须连续准备十一局")
    heroes = events(rows, "HERO")
    require([r["round"] for r in heroes] == sequence and all(r["player"] == "1" for r in heroes)
            and len({r["unit"] for r in heroes}) == ROUNDS+1, "准备阶段的角色未逐局新建或重复创建")
    require(len(events(rows, "TRAINING_LOCK")) == len(events(rows, "TRAINING_PAYLOAD")) == ROUNDS and
            len(events(rows, "ACCOUNT_OPERATION", action="settle")) == 2*ROUNDS, "结算锁、奖励载荷或重复提交总数不符")
    require(not events(rows, "ACCOUNT_SAVE_ERROR") and not events(rows, "ACCOUNT_OPERATION", action="buy"),
            "账号写入出错或发生了测试外消费")
    payloads, report = [], []
    for n in range(1, ROUNDS+2):
        match = f"{run}.r{n}"
        current = [r for r in rows if r["round"] == str(n)]
        phases = events(current, "TRAINING_PHASE", match=match)
        expected = ["prepare", "battle"] + (["confirm", "saving", "result"] if n <= ROUNDS else [])
        require([r["phase"] for r in phases] == expected, f"第 {n} 局阶段不完整或重复")
        load = one(current, "ACCOUNT_OPERATION", action="load", seat=1, status="new" if n == 1 else "loaded",
                   revision=n-1, balance=(n-1)*PAYOUT)
        departure = one(current, "ACCOUNT_DEPART", seat=1, rank=0, balance=(n-1)*PAYOUT)
        native, started = button(current, "start", phases[1])
        reset = one(current, "XP_RESET", previous=n-1, level=1, xp=0)
        ordered(reset, heroes[n-1], ready[n-1], phases[0], load, native, phases[1], departure, started)
        if n > ROUNDS:
            require(any(int(r["tick"]) > 0 and r["_index"] > started["_index"] for r in current),
                    "第十一局尚无开战后的战斗拍")
            break
        defeat = one(current, "PARTY_DEFEAT", reason="all_down", living=0)
        death = one(current, "UNIT_DIED", team="hero", target=1)
        lock = one(current, "TRAINING_LOCK", match=match, reason="all_down", outcome="loss")
        payload = one(current, "TRAINING_PAYLOAD", match=match, player=1, reward=PAYOUT)
        fields = ("outcome", "reason", "ticks", "kills", "level", "xp", "total_xp")
        require(all(lock[k] == payload[k] for k in fields), f"第 {n} 局结算锁与奖励载荷冲突")
        credit = one(current, "ACCOUNT_OPERATION", action="settle", status="submitted", seat=1, revision=n, balance=n*PAYOUT)
        duplicate = one(current, "ACCOUNT_OPERATION", action="settle", status="already_present", seat=1, revision=n, balance=n*PAYOUT)
        req = one(current, "TRAINING_SAVE_REQUEST", match=match, player=1, attempt=1)
        saved = one(current, "TRAINING_SAVE", match=match, player=1, attempt=1, status="saved", code="submitted")
        following = one(rows, "TRAINING_PHASE", match=f"{run}.r{n+1}", phase="prepare")
        back, _ = button(current, "return", following)
        # New logs trace the request before the account call. In the older
        # on-disk format SAVE_REQUEST acknowledged dispatch after that call.
        traced = any("message_id" in event for event in (payload, req, credit, saved))
        if traced:
            for parent, child in ((lock, payload), (payload, req), (req, credit), (credit, saved)):
                require(parent.get("message_id") and child.get("parent_message_id") == parent["message_id"]
                        and child.get("match_id") == match, f"第 {n} 局写档因果链不完整")
            require(duplicate.get("replay_of") == credit["message_id"], f"第 {n} 局重送未关联首次入账")
        first, second = (req, credit) if traced else (credit, req)
        ordered(started, death, defeat, phases[2], lock, payload, phases[3], first, second, saved, phases[4], duplicate, back)
        next_start = one(rows, "TRAINING_PHASE", match=f"{run}.r{n+1}", phase="battle")
        require(not any(r["event"] in NO_COMBAT and lock["_index"] < r["_index"] < next_start["_index"] for r in rows),
                f"第 {n} 局锁定后仍发生战斗或升级事件")
        spawned = [r["target"] for r in events(current, "ENEMY_CREATED")]
        removed = [r["target"] for r in events(current, "ACTOR_REMOVED")]
        require(spawned and sorted(removed) == sorted(["1", *spawned]) and len(set(removed)) == len(removed),
                f"第 {n} 局有未回收或重复回收的角色/敌人")
        cancelled = events(current, "SHOT_CANCEL", reason="round_ended", source=1)
        require(cancelled, f"第 {n} 局缺少跨结算的在途弹体取消记录")
        for shot in cancelled:
            cast = one(current, "CAST_COMMITTED", key=shot["key"], target=shot["target"], source=1)
            ordered(cast, death, lock, shot)
            require(not events(rows, "DAMAGE_APPLIED", key=shot["key"]),
                    f"已取消的弹体 {shot['key']} 仍造成伤害")
        payloads.append(payload)
        report.append({"局": n, "局号": match, "英雄单位": heroes[n-1]["unit"], "战斗拍": int(payload["ticks"]),
                       "结算前余额": (n-1)*PAYOUT, "实收": int(payload["reward"]), "结算后余额": int(credit["balance"]),
                       "重复提交后余额": int(duplicate["balance"]), "到账笔数": 1, "本局回收角色与敌人数": len(removed),
                       "结算时取消的弹体": [r["key"] for r in cancelled],
                       "日志行": {"结算锁": lock["_index"]+1, "新增到账": credit["_index"]+1,
                                  "重复提交": duplicate["_index"]+1, "下一局准备": following["_index"]+1}})
    return payloads, report


OBJECTS = ("heroes", "enemies", "shots", "orbs", "warnings", "bolts", "areas", "area_fx", "bursts", "choice")
CLOCKS = ("timers", "ctimers", "ltimers")
COUNTS = (*OBJECTS, "tracked_units", "old_units", "particles", "old_particles", *CLOCKS,
          "round_timers", "old_timers", "stale_callbacks", "audio", "loops", "demands")


def timer_ids(row, field, count):
    raw = row[field]
    values = [] if raw == "-" else [int(v) for v in raw.split(",")]
    require(len(values) == count and values == sorted(set(values)),
            f"第 {row['round']} 局 {row['stage']} 的 {field} 清单与有效定时器计数不一致")
    return values


def snapshots(rows, run, report):
    seen = events(rows, "RESTART_TEN_SAMPLE")
    expected = [(str(n), stage) for n in range(1, ROUNDS+2) for stage in
                (("prepare", "battle", "armed", "result", "quiet") if n <= ROUNDS else ("prepare", "battle"))]
    require([(r["round"], r["stage"]) for r in seen] == expected, "缺失、重复或乱序的逐局对象采样")
    stages = {}
    for r in seen:
        n, stage = int(r["round"]), r["stage"]
        require(r["match"] == f"{run}.r{n}", f"第 {n} 局采样关联到了旧局号")
        counts = {key: int(r[key]) for key in COUNTS}
        require(all(v >= 0 for v in counts.values()), f"第 {n} 局 {stage} 的计数无效")
        require(all(counts[k] == 0 for k in ("old_units", "old_particles", "old_timers", "stale_callbacks")),
                f"第 {n} 局 {stage} 记录了前局单位、定时器、过期回调或表现残留")
        ids = {key: timer_ids(r, key, counts[name]) for name, key in
               zip(CLOCKS, ("timer_ids", "ctimer_ids", "ltimer_ids"))}
        require(any(counts[k] for k in CLOCKS), f"第 {n} 局 {stage} 未观测到活动的游戏循环定时器")
        if stage in ("prepare", "battle", "armed"):
            require(r["unit"] == one(rows, "HERO", player=1, round=n)["unit"],
                    f"第 {n} 局 {stage} 与本局创建的英雄不一致")
        if stage in ("prepare", "quiet"):
            for key in OBJECTS:
                if key != "heroes":
                    require(counts[key] == 0, f"第 {n} 局 {stage} 仍有 {key}={counts[key]}")
            require(counts["heroes"] == int(stage == "prepare"), f"第 {n} 局 {stage} 英雄数量异常")
            require(counts["tracked_units"] == counts["heroes"], f"第 {n} 局 {stage} 的原生单位回收不完整")
        if stage == "quiet":
            require(all(counts[k] == 0 for k in ("particles", "round_timers", "loops", "demands")),
                    f"第 {n} 局结果页静置后仍有粒子、本局业务定时器或循环音效需求")
        if stage == "armed":
            require(counts["heroes"] == 1 and min(counts[k] for k in ("enemies", "shots", "particles")) > 0,
                    f"第 {n} 局缺少活敌、在途弹体和原生粒子正对照")
        phases = events(rows, "TRAINING_PHASE", match=r["match"])
        active_phase = "battle" if stage == "armed" else "result" if stage == "quiet" else stage
        phase_at_sample = [p["phase"] for p in phases if p["_index"] < r["_index"]]
        require(phase_at_sample and phase_at_sample[-1] == active_phase, f"第 {n} 局 {stage} 采样不在声明的阶段")
        closed = stage in ("result", "quiet")
        require(int(r["balance"]) == PAYOUT*(n-1+int(closed)) and int(r["revision"]) == n-1+int(closed),
                f"第 {n} 局 {stage} 的账号读数与逐局结算不一致")
        stages.setdefault(n, {})[stage] = {
            "日志行": r["_index"]+1, "战斗拍": int(r["tick"]), "单位": r["unit"],
            **counts, **ids,
        }
    for n in range(1, ROUNDS+1):
        rewards = one(rows, "RESTART_TEN_REWARD", round=n, match=f"{run}.r{n}", status="already_present",
                      before=(n-1)*PAYOUT, after=n*PAYOUT, replay=n*PAYOUT, revision=n, replay_revision=n)
        ordered(one(rows, "TRAINING_PAYLOAD", round=n), rewards, one(rows, "ROUND_INPUT_SENT", round=n, action="return"))
        report[n-1]["资源采样"] = stages[n]
    final = stages[ROUNDS+1]
    require(final["battle"]["heroes"] == 1 and final["battle"]["战斗拍"] > 0, "第十一次开局没有存活角色或战斗时钟")
    return final


def check_captures(folder, run):
    from PIL import Image
    images = {}
    dimensions, pixels = set(), set()
    for stage in ("result1", "result10", "battle11"):
        path = folder/f"restart10_{run}_{stage}.png"
        with Image.open(path) as image:
            require(image.format == "PNG", f"无效阶段截图 {path.name}")
            size = image.size
            image.verify()
        with Image.open(path) as image:
            visible = image.convert("RGB")
            require(any(low < high for low, high in visible.getextrema()), f"阶段截图为纯色 {path.name}")
            pixels.add(hashlib.sha256(visible.tobytes()).digest())
        dimensions.add(size)
        images[stage] = {"文件": path.name, "渲染请求尺寸": [1280, 720], "实际尺寸": list(size),
                         "SHA256": hashlib.sha256(path.read_bytes()).hexdigest()}
    require(len(dimensions) == 1 and len(pixels) == len(images), "三张原生图应为同一视口尺寸且阶段图像各异")
    return images


def verify(log, storage=None, profile_path=None, captures=None):
    rows = read_native(log)
    run = rows[0]["run"]
    require(re.fullmatch(r"[0-9a-f]{32}", run), "缺少原生运行标识")
    end = one(rows, "RESTART_TEN_END", failures=0)
    cases = events(rows, "RESTART_TEN_CASE")
    require(cases and len(cases) == int(end["cases"]) and all(r["pass"] == "1" for r in cases), "原生专项用例数或通过记录异常")
    require(not any(events(rows, e) for e in ("RESTART_TEN_ERROR", "RESTART_TEN_PROBE_ERROR", "RESTART_TEN_STALE_CALLBACK")),
            "原生专项场景报错")
    payloads, rounds = check_flow(rows, run)
    last = snapshots(rows, run, rounds)
    require(end["_index"]+1 > last["battle"]["日志行"], "终标早于第十一局实战观察")
    profile = account_fields(run, storage) if storage else json.loads(profile_path.read_text(encoding="utf-8-sig"))
    report = {"任务": "T15-03", "结果": "通过", "范围": "占位版，单人隔离账号远征，连续十次团灭后开战",
              "运行编号": run, "原生会话": one(rows, "READY", round=1)["session"],
              "原生日志": log.name, "日志SHA256": hashlib.sha256(log.read_bytes()).hexdigest(),
              "每局记录": rounds, "持久化账本": ledger(profile, run, payloads), "第十一局": last}
    if captures is not None:
        report["原生截图"] = check_captures(captures, run)
    return report, profile


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--storage", type=Path, help="Y3 archive_storage.json，仅提取本轮 P1 的测试命名空间")
    source.add_argument("--profile", type=Path, help="由 --export-profile 生成的本轮原生字段摘录")
    parser.add_argument("--export-profile", type=Path)
    parser.add_argument("--captures", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        result, profile = verify(args.log, args.storage, args.profile, args.captures)
        if args.export_profile:
            write_json(args.export_profile, profile)
        if args.out:
            write_json(args.out, result)
            print("PASS", result["运行编号"], "10 settlements, 400 credited; round 11 in battle")
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError, IndexError) as exc:
        parser.exit(1, f"FAIL: {exc}\n")

"""Independently verify native slot 2 and run the Lua account transaction tests."""
import argparse
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checksum(raw):
    value = 2166136261
    for b in raw.encode("utf-8"):
        value = ((value ^ b) * 16777619) & 0xffffffff
    return f"{value:08x}"


def contents(fields, key):
    raw = fields[key]
    match = re.fullmatch(r"W2([AB])(\d+)H([0-9a-f]{8})", raw)
    count = 0
    if match:
        bank, count, digest = match.groups()
        count = int(count)
        require(1 <= count <= 65535, "Invalid account block count")
        chunks = [fields[f"C{bank}{i}K{key}"] for i in range(1, count + 1)]
        require(all(0 < len(c.encode("utf-8")) <= 112 for c in chunks), "Unsafe native field length")
        raw = "".join(chunks)
        require(checksum(raw) == digest, "Native account chunks failed checksum")
    else:
        require(len(raw.encode("utf-8")) <= 128, "Oversized inline value")
    return json.loads(raw), count, len(raw.encode("utf-8"))


def check_profile(fields, run, legacy):
    require(re.fullmatch("[0-9a-f]{32}", run), "Expected native run ID")
    root = "A33NT" + run
    head, chunks, length = contents(fields, root + "H")
    logical_checksum = head.pop("checksum")
    rebuilt = json.dumps(head, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    require(checksum(rebuilt) == logical_checksum, "Account snapshot checksum differed")
    require(head["version"] == 2 and head["revision"] == 2, "Expected two committed transactions")
    require(head["migrated"] is legacy and head["hunt_unlocked"] is not legacy, "Unexpected migration/unlock")
    latest = head["last_op"]
    prior_key, = [k for k in fields if k.startswith(root + ("P" if legacy else "M"))]
    prior, prior_chunks, _ = contents(fields, prior_key)
    purchase, payout = (prior, latest) if legacy else (latest, prior)
    require(purchase["kind"] == "buy" and payout["kind"] == "settle", "Wrong indexed transaction")
    award = payout["receipt"]
    require(award == head["last"] and award["match_id"] == run + ".r1" and payout["id"] == award["match_id"],
            "Receipt does not match this expedition")
    require(award["seal_success"] is not legacy and award["unlocked_now"] is not legacy, "Unexpected event result")
    initial, cost, base, bonus, rank = (350, 300, 40, 0, 5) if legacy else (0, 100, 100, 60, 1)
    buy = purchase["receipt"]
    require(buy["study"] == "RS_001" and buy["cost"] == cost and buy["from_rank"] == rank-1 and
            buy["to_rank"] == rank == head["rank"] and buy["id"] == purchase["id"], "Invalid research receipt")
    require(award["base"] == base and award["bonus"] == bonus and award["total"] == base + bonus and
            award["outcome"] == ("loss" if legacy else "win"), "Invalid credit receipt")
    require(head["balance"] == initial + base + bonus - cost, "Ledger balance does not reconcile")
    if legacy:
        backup, _, _ = contents(fields, root + "V1")
        require(backup == {"balance": 350, "rank": 4, "version": 1, "hunt_unlocked": False,
                           "paid": {"legacy.r1": True}}, "Original v1 balance, rank or paid IDs changed")
    return {"实机编号":run, "原生槽":2, "原生座位":1, "当前头分片数":chunks,
            "当前头字节数":length, "头内容校验":logical_checksum, "历史回执分片数":prior_chunks,
            "初始余额":initial, "基础奖励":base, "封像奖励":bonus, "研习扣款":cost,
            "当前余额":head["balance"], "锋研等级":rank, "珠猎已解锁":head["hunt_unlocked"],
            "版本":2, "提交笔数":head["revision"], "已验证v1原始备份":legacy}


def run(args):
    data = json.loads(args.storage.read_text(encoding="utf-8-sig"))
    owner, = [v for v in data.values() if v["role_id"] == 1]
    slot = owner["archive"]["2"]
    require(slot["data_type"] == 4, "Expected native real-time table")
    fields = json.loads(slot["data_value"]) if isinstance(slot["data_value"], str) else slot["data_value"]
    tests = subprocess.run([str(args.lua), "playtest_assets/test_account.lua"], cwd=ROOT, check=True,
                           capture_output=True, text=True).stdout.strip().splitlines()
    require(len(tests)==2 and all(t.startswith("PASS ") for t in tests), "Lua unit tests incomplete")
    probe, = args.probe.glob("lua_player01_*.log")
    lines = [r for r in probe.read_text(encoding="utf-8-sig").splitlines() if "event=ACCOUNT_NATIVE_FORMAT " in r]
    require(any("length=9 ok=true" in r for r in lines) and
            any("length=255 ok=false" in r and "128字节" in r for r in lines), "Native limit evidence missing")
    result = {"原生限制":{"实机编号":args.probe.name,"短JSON字节":9,"超限拒绝样本字节":255,"Y3上限字节":128,
                         "生产单片上限字节":112},
              "提交与恢复":"先写不活动的A/B组并逐片读回，再一次发布新指针。读取时重算FNV-1a与头内容校验；缺片或损坏停止加载。上传失败保留待确认状态，重试使用同一操作ID。",
              "旧档策略":"先保存完整v1原文，再迁移余额、研习、解锁与已发奖局号；历史训练收据仅作去重，训练点不转为铸辉币。未知版本或损坏的记录保留原样。",
              "Lua5.4独立回归":tests, "原生迁移专项":check_profile(fields, args.edges, True)}
    if args.first:
        result["正式首局与购买"] = check_profile(fields, args.first, False)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage", type=Path, default=ROOT / "archive/archive_storage.json")
    parser.add_argument("--lua", type=Path, required=True)
    parser.add_argument("--probe", type=Path, required=True)
    parser.add_argument("--edges", required=True)
    parser.add_argument("--first")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.write_text(json.dumps(run(args), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

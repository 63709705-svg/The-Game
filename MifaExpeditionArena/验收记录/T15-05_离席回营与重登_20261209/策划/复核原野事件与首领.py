"""从原野归档的真实客户端日志复算事件和首领时钟，不启动房间。"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parents[1]
SOURCES = {
    "封像双席": "专属属性_封像放怪_重抽_20261206/封像/129ced41a50746cbb926459716ffd525",
    "夜孢双席": "T14-05_T16-05_同拍救援与夜孢_20261208/双席夜孢/46a5a8fad067488c82f096c39d47f51b",
    "献火双席": "T14-05_T16-05_同拍救援与夜孢_20261208/策划/双席结算原图",
    "原野单人长房": "独立工程_20261209/单人长君",
}


def records(folder, events, seats):
    logs = sorted((EVIDENCE / folder).glob("lua_player*.log"))
    assert len(logs) == seats
    copies, sources = [], []
    for path in logs:
        data = path.read_bytes()
        sources.append({"文件": (Path(folder) / path.name).as_posix(), "SHA256": sha256(data).hexdigest()})
        selected = []
        for line in data.decode("utf-8-sig").splitlines():
            prefix, marker, message = line.partition("[MIFA] ")
            if not marker:
                continue
            match = re.search(r"\bevent=(\w+)", message)
            if match and match[1] in events:
                entry = dict(re.findall(r"(\w+)=([^\s]+)", message))
                for col in ("client", "mode", "run"):
                    entry.pop(col)
                selected.append(entry)
        copies.append(selected)
    assert copies[0] and all(c == copies[0] for c in copies[1:])
    return copies[0], sources


def named(rows, event):
    return [row for row in rows if row["event"] == event]


def check():
    sources = {}
    seals, sources["封像"] = records(SOURCES["封像双席"], {
        "SEAL_BREAK", "SEAL_RELEASE", "SEAL_REWARD_QUEUED", "SEAL_END", "XP_ORB_DROP",
    }, 2)
    released = named(seals, "SEAL_RELEASE")
    drops = named(seals, "XP_ORB_DROP")
    assert len(released) == len(drops) == len(named(seals, "SEAL_BREAK")) == 3
    assert [r["seal"] for r in released] == [r["actor"] for r in named(seals, "SEAL_BREAK")]
    assert [r["target"] for r in released] == [r["source"] for r in drops]
    assert all(r["kind"] == "EN_001" and r["ordinal"] == "1" for r in released)
    assert all(r["amount"] == "4" for r in drops)
    assert [r["player"] for r in named(seals, "SEAL_REWARD_QUEUED")] == ["1", "2"]
    assert [r["outcome"] for r in named(seals, "SEAL_END")] == ["success"]
    spores, sources["夜孢"] = records(SOURCES["夜孢双席"], {"SPORE_END", "SPORE_REWARD_QUEUED"}, 2)
    endings = named(spores, "SPORE_END")
    assert len({r["round"] for r in endings}) == len(endings) == 4
    rewards = named(spores, "SPORE_REWARD_QUEUED")
    for end in endings:
        receipts = [r["player"] for r in rewards if r["round"] == end["round"]]
        assert receipts == (["1", "2"] if end["outcome"] == "success" else [])
    fire_events = {"FIRE_RITE_OPEN", "FIRE_RITE_END", "FIRE_RITE_REWARD_QUEUED"}
    duo, sources["献火双席"] = records(SOURCES["献火双席"], fire_events, 2)
    solo, sources["原野单人长房"] = records(SOURCES["原野单人长房"], fire_events | {
        "BOSS_SPAWN", "BOSS_PHASE", "BOSS_WARN", "BOSS_WARN_CANCEL", "BOSS_FIRE",
        "BOSS_SHOT_END", "BOSS_DEATH", "TRAINING_LOCK", "BOSS_TEST_END",
    }, 1)
    fire = {}
    for name, rows in (("单人正常战斗时钟", solo), ("双席受控场", duo)):
        opening, = named(rows, "FIRE_RITE_OPEN")
        finish, = named(rows, "FIRE_RITE_END")
        assert (opening["x"], opening["y"], opening["radius"], opening["deadline"]) == ("-710", "-2560", "300", "9200")
        assert not named(rows, "FIRE_RITE_REWARD_QUEUED")
        fire[name] = [opening, finish]
    assert [r["tick"] for r in fire["单人正常战斗时钟"]] == ["8000", "9200"]
    assert [r["tick"] for r in fire["双席受控场"]] == ["8400", "8404"]
    assert fire["单人正常战斗时钟"][1]["outcome"] == "timeout" and fire["双席受控场"][1]["outcome"] == "round_ended"
    warnings = {r["key"]: r for r in named(solo, "BOSS_WARN")}
    shots = {r["key"]: r for r in named(solo, "BOSS_FIRE")}
    cancels = {r["key"] for r in named(solo, "BOSS_WARN_CANCEL")}
    expired = {r["key"]: r for r in named(solo, "BOSS_SHOT_END")}
    assert warnings.keys() == shots.keys() | cancels and not shots.keys() & cancels
    assert shots.keys() == expired.keys()
    deltas = Counter((r["kind"], int(r["tick"]) - int(warnings[k]["tick"])) for k, r in shots.items())
    assert set(deltas) == {("barrage", 28), ("tracking", 36)}
    death, = named(solo, "BOSS_DEATH")
    lock, = named(solo, "TRAINING_LOCK")
    assert death["tick"] == lock["tick"] == "10190" and lock["reason"] == "boss_defeated"
    ended = [r["key"] for r in expired.values() if r["tick"] == death["tick"] and r["reason"] == "boss_dead"]
    assert ended and not any(int(r["tick"]) >= int(death["tick"]) for r in shots.values())
    return {"证据文件": sources, "普通封像": {"释怪": released, "灵屑掉落": drops, "个人奖励": named(seals, "SEAL_REWARD_QUEUED")},
            "夜孢": {"结案": endings, "奖励": rewards}, "献火": fire,
            "渊脊长君": {"阶段": named(solo, "BOSS_PHASE"), "预警数": len(warnings), "取消预警数": len(cancels),
                       "发射": {f"{kind} {span}拍": count for (kind, span), count in sorted(deltas.items())},
                       "死亡时清理的在途弹": ended, "死亡及结果拍": death["tick"]}}


if __name__ == "__main__":
    result = check()
    (HERE / "原野事件与首领逐笔复算.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

"""Reconcile the same player's native settlement, purchase, restart, damage and imprint offers."""
import argparse
import json
from pathlib import Path

from verify_build import events, load, one, ordered, require


def read_session(folder, suite):
    path, = folder.glob("lua_player01_*.log")
    rows = load(path, suite)
    require(rows[0]["run"] == folder.name, "Wrong run directory")
    summary = one(rows, suite + "_END", failures=0, owners=1)
    cases = events(rows, suite + "_CASE")
    require(len(cases) == int(summary["cases"]) and all(r["pass"] == "1" for r in cases), "Incomplete native suite")
    return rows, len(cases)


def compare(first, second, edges):
    a, count1 = read_session(first, "ACCOUNT_TEST")
    b, count2 = read_session(second, "ACCOUNT_TEST")
    e, count3 = read_session(edges, "ACCOUNT_EDGE")
    require(len({first.name,second.name,edges.name}) == 3, "The persistence test requires different sessions")
    earnings = one(a, "TRAINING_PAYLOAD", reason="boss_defeated", outcome="win", reward=160)
    settlement = one(a, "ACCOUNT_OPERATION", action="settle", status="submitted", balance=160, hunt="true")
    repeated = one(a, "ACCOUNT_OPERATION", action="settle", status="already_present", balance=160)
    locked = one(a, "ACCOUNT_OFFER", pool="AU_007,AU_008", balance=0, unlocked=0)
    opening = one(a, "ACCOUNT_DEPART", rank=0, hunt=0, local_percent="0.00")
    purchase, = [r for r in events(a, "ACCOUNT_OPERATION", action="buy", balance=60, rank=1)
                 if r["status"] in ("submitted","already_present")]
    handoff = one(a, "ACCOUNT_HANDOFF", balance=60, rank=1, hunt=1, match=earnings["match"])
    ordered(opening, locked, earnings, settlement, repeated, purchase, handoff)
    recovered = one(b, "ACCOUNT_OPERATION", action="load", status="loaded", balance=60, rank=1, hunt="true")
    reopened = one(b, "ACCOUNT_REOPEN", previous=handoff["match"], balance=60, rank=1, hunt=1)
    departure = one(b, "ACCOUNT_DEPART", rank=1, hunt=1, permanent=7, local_percent="0.00")
    offered = one(b, "ACCOUNT_OFFER", pool="AU_007,AU_008,AU_009", balance=60, unlocked=1)
    chosen = one(b, "CHOICE_APPLIED", option="AU_009", origin="ui")
    ordered(recovered, reopened, departure, offered, chosen)
    hits = []
    for rows, expected in ((a,10), (b,10.7)):
        hit = events(rows, "DAMAGE_APPLIED", kind="spell", source=1, spell="SP_003", relation="enemy")[0]
        delta = float(hit["before"]) - float(hit["actual"])
        require(abs(delta - expected)<.03 and abs(delta-float(hit["amount"]))<.02,"Unexpected native hit")
        hits.append({k:float(hit[k]) for k in ("before","actual","amount")})
    loss = one(e, "TRAINING_PAYLOAD", outcome="loss", reason="all_down", reward=40)
    one(e, "ACCOUNT_OPERATION", action="settle", status="submitted", balance=90, rank=5, hunt="false")
    return {
        "首局": {"实机编号":first.name,"对局":earnings["match"],"击败首领秒数":int(earnings["ticks"])/20,
                 "队伍等级":int(earnings["level"]),"击杀":int(earnings["kills"]),"基础铸辉币":100,"封像奖励":60,
                 "初始逐影珠命中":hits[0],"封像选项":locked["pool"].split(","),"锋研花费":100,"结余":int(purchase["balance"])},
        "第二局": {"独立实机进程":second.name,"读取首局对局":reopened["previous"],"读取余额":int(recovered["balance"]),
                   "锋研等级":int(departure["rank"]),"永久伤害百分比":7,"开局本局加成百分比":0,
                   "初始逐影珠命中":hits[1],"封像选项":offered["pool"].split(","),"选中的刻印":chosen["option"],
                   "选中时游戏秒数":int(chosen["tick"])/20},
        "专项": {"实机编号":edges.name,"旧档余额":350,"旧档锋研等级":4,"升满级后余额":50,
                 "未完成封像的失败局所得":int(loss["reward"]),"结算后余额":90,"珠猎解锁":False},
        "原生通过项数":{"首局":count1,"次局":count2,"迁移与异常专项":count3},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("first","second","edges","out"):
        parser.add_argument("--"+name, required=True, type=Path)
    args = parser.parse_args()
    summary = compare(args.first, args.second, args.edges)
    args.out.write_text(json.dumps(summary, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")

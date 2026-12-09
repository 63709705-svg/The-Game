"""从既有原野客户端日志复算花卫和保存重试的证据。"""
import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent.parent


def records(path):
    rows = []
    for line in path.read_text("utf-8").splitlines():
        if "[MIFA] " in line:
            rows.append(dict(re.findall(r"(\w+)=(\S+)", line.split("[MIFA] ", 1)[1])))
    return rows


def matching(rows, **criteria):
    return [row for row in rows if all(row.get(k) == str(v) for k, v in criteria.items())]


def one(rows, **criteria):
    item, = matching(rows, **criteria)
    return item


def file_info(path):
    return {"path": path.relative_to(AUDIT).as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def flower(path):
    rows = records(path)
    flowers = []
    for spawn in matching(rows, event="ENEMY_SPAWN", kind="EN_012"):
        actor = spawn["target"]
        created = one(rows, event="ENEMY_CREATED", target=actor, kind="EN_012")
        assert float(created["hp"]) == 40
        director = one(rows, event="EXPEDITION_SPAWN", actor=actor, selected="EN_012", result="ok")
        assert director["sentry_alive"] == "0" and int(director["stage"]) >= 3
        assert int(director["ranged_alive"]) < int(director["ranged_cap"])
        xy = [float(spawn[k]) for k in ("x", "y")]
        result = {"actor": actor, "spawn_tick": int(spawn["tick"]), "xy": xy, "warnings": []}
        for warning in matching(rows, event="SPIT_WARN", source=actor):
            key = warning["key"]
            assert [float(warning[k]) for k in ("x", "y")] == xy
            outcomes = matching(rows, event="SPIT_FIRE", key=key) + matching(rows, event="SPIT_WARN_CANCEL", key=key)
            end, = outcomes
            assert end["target"] == warning["target"] and [float(end[k]) for k in ("x", "y")] == xy
            assert int(warning["fire_at"]) - int(warning["tick"]) == 30
            assert int(end["tick"]) <= int(warning["fire_at"])
            item = {"id": key, "warning": int(warning["tick"]), "target": end["target"], "decision": int(end["tick"])}
            if end["event"] == "SPIT_FIRE":
                done = one(rows, event="SPIT_END", key=key)
                assert end["tick"] == warning["fire_at"]
                item.update(outcome=done["reason"], hit=int(done["hit"]), projectile_end=int(done["tick"]))
            else:
                assert not matching(rows, event="SPIT_END", key=key)
                item["outcome"] = "cancel_" + end["reason"]
            result["warnings"].append(item)
        drops = matching(rows, event="XP_ORB_DROP", source=actor, kind="EN_012")
        assert len(drops) <= 1
        if drops:
            drop = drops[0]
            assert [float(drop[k]) for k in ("death_x", "death_y")] == xy and int(drop["amount"])==6
            result["drop"] = {"tick": int(drop["tick"]), "id": drop["id"], "xp": int(drop["amount"])}
        flowers.append(result)
    assert flowers
    return dict(file_info(path), flowers=flowers)


def savings(root):
    writer = root / "0a54bdc4770a4903901b114aa49dfd39"
    receipt = writer / "peer-rejoin-results.json"
    cold = json.loads(receipt.read_text("utf-8"))
    assert cold["passed"] and len(cold["rooms"]) == 2
    p1, = writer.glob("lua_player01*.log")
    rows = records(p1)
    steps = matching(rows, event="ACCOUNT_OPERATION", action="settle", seat=1)
    assert [(x["status"], x["balance"], x["revision"]) for x in steps] == [
        ("write_failed","0","0"),("submitted","40","1"),("already_present","40","1")]
    feedback = one(rows, event="FAULT_PROBE_CASE", name="write_retry_visible", error="write_failed")
    assert feedback["pass"]=="1" and feedback["balance"]=="0" and feedback["revision"]=="0"
    assert rows.index(steps[0]) < rows.index(feedback) < rows.index(steps[1])
    assert steps[1]["message_id"]==steps[2]["replay_of"] and steps[1]["match_id"] == steps[2]["match_id"] == writer.name+".r1"
    one(rows, event="ACCOUNT_OPERATION", round=2, seat=1, action="load", status="loaded", balance=40, revision=1)
    raw=[]
    deltas=[]
    for epoch in cold["rooms"]:
        assert epoch["passed"]
        balances=[]
        for seat,owner in epoch["owners"].items():
            source=root/epoch["room"]/owner["client_log"]
            real=records(source)
            assert real and real[0]["run"]==epoch["room"] and real[0]["client"]==seat
            assert owner["balance"]==40 and owner["revision"]==1
            balances.append((int(seat), owner["balance"]-int(owner["initial_balance"])))
            assert epoch["editor_slot_2"]["after"][seat]["match"] == writer.name+".r1"
            if epoch["epoch"]=="repeat":
                stored=epoch["editor_slot_2"]
                assert stored["before"][seat]==stored["after"][seat] and not owner["handoff"]
            raw.append(file_info(source))
        deltas.append([delta for _,delta in sorted(balances)])
    assert deltas==[[0,40],[0,0]]
    return {"writer":file_info(p1), "cold_results":file_info(receipt), "cold_logs":raw,
            "p1_steps":[{k:r[k] for k in ("status","balance","revision")} for r in steps],
            "retry_visible_before_credit":True,"cold_deltas":deltas}


if __name__=="__main__":
    solo=AUDIT/"独立工程_20261209/单人长君/lua_player01_test_account1.log"
    pilot=AUDIT/"蓄运_20261206/单人性能基线/7e89f3dc038a412fb215ac28e2eb2a7e/lua_player01_test_account1.log"
    native=AUDIT/"T15-05_离席回营与重登_20261209/实机/升级按钮延后"
    result={"花卫": [flower(solo),flower(pilot)],"结算":savings(native)}
    (HERE/"花卫与保存重试原始记录复算.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n","utf-8")
    print([(len(room["flowers"]),sum(len(f["warnings"]) for f in room["flowers"])) for room in result["花卫"]])

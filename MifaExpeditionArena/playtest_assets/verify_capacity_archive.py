"""Verify three cold processes and the decoded active account and receipt bank in native slot 2."""
import argparse
import json
from pathlib import Path
from verify_build import load
from verify_imprint import events, one, require
from verify_account_storage import contents


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def verify(writer, reader, token, reopen):
    phases = {}
    states = {}
    closed = 0
    for name, folder in (("write", writer), ("read", reader), ("reopen", reopen)):
        log, = folder.glob("lua_player01_*.log")
        rows = load(log, "CAPACITY_ARCHIVE")
        end = one(rows, "CAPACITY_ARCHIVE_END", phase=name, failures=0, token=token)
        checks = events(rows, "CAPACITY_ARCHIVE_CASE")
        require(end["run"] == folder.name and len(checks) == int(end["cases"]) and all(r["pass"] == "1" for r in checks), "fixture case failure")
        clean = read_json(folder / "cleanup.json")
        require(clean["remaining"] == 0 and clean["verified_after_supervisor_cleanup"] and clean["run"] == folder.name
                and clean["qpc_s"] > closed, "unclean or out of order")
        closed = clean["qpc_s"]
        phases[name] = {"run": folder.name, "pid": clean["pid"], "closed_qpc": closed, "remaining": 0, "cases": [r["name"] for r in checks]}
        for row in events(rows, "CAPACITY_ARCHIVE_STATE"):
            require(row["stage"] not in states and row["ns"] == "T"+token and row["slot"] == "2", "wrong native account")
            require([row[k] for k in ("balance", "rank", "hunt", "owned")] == ["186","2","1","1"], "old assets changed")
            states[row["stage"]] = {k:int(row[k]) for k in ("rev","keep","keep_v","scale","scale_v","earn","reward","keys")}
    require(len({v["pid"] for v in phases.values()}) == len({v["run"] for v in phases.values()}) == 3, "expected independent processes")
    expected = {"blocked": (3,2,1,3,1,1,0), "cold_blocked": (3,2,1,3,1,1,0), "restored": (4,2,1,3,1,2,1),
                "migrated": (5,2,2,4,2,2,1), "cold_migrated": (5,2,2,4,2,2,1)}
    require(set(states) == set(expected), "missing account transition")
    for stage, expected_state in expected.items():
        require(tuple(states[stage][k] for k in ("rev","keep","keep_v","scale","scale_v","earn","reward")) == expected_state,
                "wrong progression at "+stage)
    require(states["blocked"]["keys"] == states["cold_blocked"]["keys"] == 500, "slot not durably saturated")
    require(0 < states["restored"]["keys"] < 500 and states["migrated"]["keys"] == states["cold_migrated"]["keys"] < 500,
            "recovery or idempotent reload changed account keys")
    require({"new_501st_key_refused","native_account_write_refused","active_head_same_bytes"} <= set(phases["write"]["cases"])
            and "freed_only_run_filler" in phases["read"]["cases"] and "cold_grant_replayed_once" in phases["reopen"]["cases"], "missing storage checks")
    snapshot = writer / "capacity_profile.json"
    if not snapshot.is_file():
        archive = read_json(writer.parents[4] / "archive" / "archive_storage.json")
        player, = [v for v in archive.values() if v["role_id"] == 1]
        slot = player["archive"]["2"]
        require(slot["data_type"] == 4, "native slot is not a real-time table")
        values = slot["data_value"]
        values = json.loads(values) if isinstance(values,str) else values
        prefix = "A33NT"+token
        require(values["MifaCapacityTestPermit"] == "isolated-slot2-v1", "wrong physical project archive")
        selected = {k:v for k,v in values.items() if prefix in k}
        snapshot.write_text(json.dumps({"slot":2,"namespace":"T"+token,"keys":len(values),"fields":selected}, indent=2),encoding="utf8")
    disk = read_json(snapshot)
    require(disk["slot"] == 2 and disk["namespace"] == "T"+token and disk["keys"] == states["cold_migrated"]["keys"],"disk key count or namespace differs")
    root = "A33NT"+token
    head, chunks, _ = contents(disk["fields"],root+"H")
    require(head["balance"] == 186 and head["rank"] == 2 and head["hunt_unlocked"] and head["revision"] == 5,"final commit mismatch")
    require(head["relic_quests"]["KEEP"] == {"completed":False,"progress":2,"version":2}
            and head["relic_quests"]["SCALE"] == {"completed":False,"progress":4,"version":2}
            and head["relic_unlocks"] == {"RL_001":True,"RL_015":True}, "disk progress or permanent rights mismatch")
    require(head["last_op"]["kind"] == "quest_migration" and not head["last_op"]["receipt"]["granted"], "migration granted an unearned reward")
    awarded, _, _ = contents(disk["fields"], root+"QgoalZd4")
    first, _, _ = contents(disk["fields"], root+"QobjectiveZd1")
    prior, _, _ = contents(disk["fields"], root+"QobjectiveZd2")
    legacy, _, _ = contents(disk["fields"], root+"V1")
    require(awarded["receipt"]["granted"] == ["RL_015"] and first["receipt"]["granted"] == ["RL_001"]
            and set(prior["receipt"]["advanced"]) == {"KEEP","SCALE"} and legacy["paid"] == {"past.r1":True},
            "preexisting or recovered reward receipts differ on disk")
    return {"passed":True,"slot":2,"namespace":"T"+token,"processes":phases,"states":states,"head_chunks":chunks,"disk_receipt_ids":[first["id"],prior["id"],awarded["id"]]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("writer","reader","reopen"):
        parser.add_argument(argument,type=Path)
    args = parser.parse_args()
    log, = args.writer.glob("lua_player01_*.log")
    token = one(load(log,"CAPACITY_ARCHIVE"),"CAPACITY_ARCHIVE_END",phase="write")["token"]
    print(json.dumps(verify(args.writer,args.reader,token,args.reopen),indent=2))

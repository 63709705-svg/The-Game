"""Reconcile four cold Y3 processes against physical, isolated account slot snapshots."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify_account_storage import checksum, contents
from verify_build import load
from verify_imprint import events, one, require


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def canonical(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def read_ledger(fields,root):
    """Expand all old and compact receipts. An interrupted cleanup can leave two exact copies."""
    kinds={"M":"settle","P":"buy","Q":"quest","U":"quest_migration"}
    escapes={"Z":"Z","u":"_","d":".","c":":","h":"-"}
    ops={}
    pages=0

    def add(op):
        key=(op["kind"],op["id"])
        require(key not in ops or ops[key]==op, "conflicting copies of "+str(key))
        ops[key]=op

    for key,raw in fields.items():
        if not key.startswith(root) or key[len(root):len(root)+1] not in kinds:
            continue
        kind=kinds[key[len(root)]]
        owner_id=re.sub(r"Z(.)",lambda m:escapes[m[1]],key[len(root)+1:])
        if not raw.startswith("R3"):
            op,_,_=contents(fields,key)
            require((kind,owner_id)==(op["kind"],op["id"]), "misplaced receipt")
            add(op)
            continue
        pages+=1
        require(len(raw.encode())<=128 and raw[10]==":" and raw[2:10]==checksum(raw[11:]), "bad archive page")
        rows=json.loads(raw[11:])
        for id_,data in [(owner_id,rows[0]),*rows[1:]]:
            sig=data[0]
            if kind=="settle":
                sig=sig.replace("|w|","|win|boss_defeated|").replace("|l|","|loss|all_down|")
                parts=sig.split("|")
                receipt={"match_id":id_,"outcome":parts[1],"seal_success":parts[-1]=="1",
                         "base":data[1],"bonus":data[2],"total":data[3],"unlocked_now":data[4]}
            elif kind=="buy":
                study,rank=sig.split("|")
                receipt={"id":id_,"study":study,"from_rank":int(rank),"cost":data[1],"to_rank":data[2]}
            else:
                receipt={"advanced":data[1],"completed":data[2],"granted":data[3]}
            add({"kind":kind,"id":id_,"signature":sig,"receipt":receipt})
    add(contents(fields,root+"H")[0]["last_op"])
    return ops,pages


def snapshot(folder, token):
    archive = read_json(folder.parents[4] / "archive/archive_storage.json")
    owner, = [v for v in archive.values() if v["role_id"] == 1]
    slot = owner["archive"]["2"]
    require(slot["data_type"] == 4, "not a real-time slot")
    fields = slot["data_value"]
    if isinstance(fields, str):
        fields = json.loads(fields)
    require(fields["MifaCapacityTestPermit"] == "isolated-slot2-v1", "wrong physical project")
    root = "A33NT"+token
    owned = {k:v for k,v in fields.items() if root in k}
    other = {k:v for k,v in fields.items() if k not in owned}
    (folder / "receipt_slot.json").write_text(json.dumps({
        "slot": 2, "namespace": "T"+token, "keys": len(fields), "fields": owned,
        "other_count": len(other), "other_sha256": hashlib.sha256(canonical(other).encode()).hexdigest(),
    }, indent=2), encoding="utf-8")


def verify(phases, token):
    root = "A33NT"+token
    reports, snapshots, foreign = {}, {}, set()
    previous_ops={}
    closed = 0
    for phase,(revision,balance) in zip(("write","interrupt","read","reopen"), ((20,2050),(20,2050),(21,2210),(22,2250))):
        folder = phases[phase]
        log, = folder.glob("lua_player01_*.log")
        rows = load(log, "RECEIPT_ARCHIVE")
        end = one(rows, "RECEIPT_ARCHIVE_END", phase=phase, token=token, failures=0)
        checks = events(rows, "RECEIPT_ARCHIVE_CASE", **{"pass":1})
        require(end["run"] == folder.name and len(checks) == int(end["cases"]) > 0, "missing checks or wrong room")
        clean = read_json(folder/"cleanup.json")
        require(clean["verified_after_supervisor_cleanup"] and clean["remaining"] == 0 and clean["run"] == folder.name
                and clean["qpc_s"] > closed, "serial room cleanup failed")
        closed = clean["qpc_s"]
        disk = read_json(folder/"receipt_slot.json")
        require(disk["slot"] == 2 and disk["namespace"] == "T"+token and
                len(disk["fields"])+disk["other_count"] == disk["keys"] <= 500, "wrong slot snapshot")
        foreign.add((disk["other_sha256"],disk["other_count"]))
        snapshots[phase] = disk
        ops,pages=read_ledger(disk["fields"],root)
        require(len(ops)==revision and all(ops.get(k)==v for k,v in previous_ops.items()), "lost or modified original receipt")
        require((phase=="write") == (pages==0), "archive pages at wrong stage")
        previous_ops=ops
        head, _, _ = contents(disk["fields"],root+"H")
        require(head.pop("checksum") == checksum(canonical(head)), "account checksum")
        require(head["revision"] == revision and head["balance"] == balance and head["rank"] == 2 and head["hunt_unlocked"]
                and head["relic_unlocks"] == {"RL_015":True} and head["relic_quests"]["FIRST"]["completed"], "account assets differ")
        backup, _, _ = contents(disk["fields"],root+"V1")
        require(backup == {"version":1,"balance":400,"rank":1,"hunt_unlocked":True,"paid":{"legacy.r7":True}}, "legacy backup changed")
        names = {r["name"] for r in checks}
        last = int(head["last_op"]["id"].split(".r")[1])
        require(last == revision-2 and head["last"] == head["last_op"]["receipt"], "latest settlement")
        reports[phase] = {"run":folder.name, "pid":clean["pid"], "keys":disk["keys"], "revision":revision,
                          "balance":balance, "cases":len(checks), "last_round":last, "remaining":clean["remaining"],
                          "exact_receipts":len(ops), "compact_pages":pages}
        if phase in ("read","reopen"):
            require({"all_settlements_return_original_receipts","original_purchase","original_quest","legacy_paid_id",
                     "reused_id_conflict","one_new_award"} <= names, "missing a replay check")
            states=events(rows,"RECEIPT_ARCHIVE_STATE")
            require([r["stage"] for r in states] == ["cold_"+phase,"after_"+phase] and int(states[-1]["keys"])==disk["keys"],
                    "runtime and persisted keys disagree")
        if phase == "interrupt":
            cut = one(rows,"RECEIPT_ARCHIVE_CUT")
            require(int(cut["uploads"])>0 and cut["key"] not in disk["fields"] and cut["key"] in snapshots["write"]["fields"],
                    "missing interruption between publication and cleanup")
    require(len({r["pid"] for r in reports.values()}) == len({r["run"] for r in reports.values()}) == 4, "expected four cold clients")
    require(len(foreign)==1 and snapshots["write"]["other_count"] >= 361, "foreign fields changed")
    genesis = snapshots["write"]["fields"]
    for n in range(1,18):
        r, _, _ = contents(genesis,root+"MhistoryZdr"+str(n))
        require(r["id"] == f"history.r{n}" and r["receipt"]["total"] == (160 if n%2 else 40), "invalid old settlement")
    for suffix,kind in (("PoldZdstudy","buy"), ("QoldZdseal","quest")):
        require(contents(genesis,root+suffix)[0]["kind"] == kind,"missing legacy business receipt")
    require(reports["write"]["keys"] == 498 and reports["interrupt"]["keys"] == 497 and
            reports["reopen"]["keys"] < reports["interrupt"]["keys"] and reports["read"]["keys"] < reports["interrupt"]["keys"],
            "automatic archive failed to release capacity for new payouts")
    require(contents(genesis,root+"H")[0] == contents(snapshots["interrupt"]["fields"],root+"H")[0], "interruption changed committed head")
    return {"passed":True,"slot":2,"phases":reports,"unchanged_foreign_fields":snapshots["write"]["other_count"],
            "foreign_sha256":snapshots["write"]["other_sha256"],"legacy_indexed_settlements":17}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for phase in ("write","interrupt","read","reopen"):
        parser.add_argument(phase,type=Path)
    phases=vars(parser.parse_args())
    log,=phases["write"].glob("lua_player01_*.log")
    token=one(load(log,"RECEIPT_ARCHIVE"),"RECEIPT_ARCHIVE_END",phase="write")["token"]
    print(json.dumps(verify(phases, token),indent=2))

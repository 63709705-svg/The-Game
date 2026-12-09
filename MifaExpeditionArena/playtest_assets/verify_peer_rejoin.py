"""Read each rejoined native client's own slot receipt, and the editor's independently flushed snapshot."""
import json

from verify_account_storage import checksum, contents
from verify_orb_mod import events, one, read, require


def inspect_reader(folder, writer, total, epoch, *, returning_owner_only=False):
    run=folder.name
    clean=json.loads((folder/"cleanup.json").read_bytes())
    require(clean["run"]==run and clean["remaining"]==0 and clean["verified_after_supervisor_cleanup"],
            "Reader process cleanup is missing")
    match=writer+".r1"
    owners={}
    if returning_owner_only:
        require(not list(folder.glob("lua_player01_*.log")),
                "Returning-owner-only evidence requires an absent witness log")
    for seat in ((2,) if returning_owner_only else (1,2)):
        log,=folder.glob(f"lua_player0{seat}_*.log")
        rows=read(log)
        require(all(row["client"]==str(seat) and row["run"]==run for row in rows), "Foreign cold-room log")
        initial=one(rows,"REJOIN_INITIAL_OWNER",seat=seat,match=match)
        receipt=one(rows,"REJOIN_OWNER",seat=seat,match=match,status="loaded",total=total,balance=total,revision=1)
        one(rows,"READY",players=2,roster="1,2")
        require(not events(rows,"REJOIN_ERROR") and not events(rows,"TRAINING_PHASE",phase="battle"),
                "Cold room ran a new expedition or failed")
        if not returning_owner_only:
            end=one(rows,"REJOIN_END",cases=2,failures=0,owners=2)
            require(receipt["_index"] < end["_index"], "Owner receipt was read after the verdict")
        recovery = epoch == "recovery" and seat == 2
        expected_balance, expected_revision = (0, 0) if recovery else (total, 1)
        require((int(initial["balance"]), int(initial["revision"])) == (expected_balance, expected_revision),
                "Native owner started with unexpected assets or revision")
        handoffs = events(rows, "ACCOUNT_HANDOFF", action="recover", match=match, seat=seat)
        submissions = [row for row in handoffs if row.get("code") == "submitted"]
        require(len(submissions) == int(recovery), "Unexpected number of owner recovery submissions")
        require(all(row.get("origin") == str(seat) for row in handoffs), "Wrong seat claimed the settlement")
        if recovery:
            require(initial["_index"] < submissions[0]["_index"] <= receipt["_index"],
                    "Recovered payout did not follow the initial empty owner ledger")
            one(rows,"ACCOUNT_HANDOFF",action="ack",match=match,seat=2,origin=2,code="cleared")
            one(rows,"ACCOUNT_HANDOFF",action="ack",match=match,seat=1,origin=2,code="cleared")
        owners[str(seat)]={"balance":total,"revision":1,"match":match,"client_log":log.name,
                           "initial_balance":initial["balance"],"initial_revision":initial["revision"],
                           "handoff":[{k:v for k,v in r.items() if k in {"action","seat","origin","match","code"}}
                                      for r in handoffs]}
    disk={}
    for phase in ("before","after"):
        image=json.loads((folder/f"peer-accounts-{phase}.json").read_bytes())
        require(image["run"]==run and image["namespace"]=="T"+writer and image["slot"]==2,"Wrong cold snapshot")
        durable={}
        for seat in ("1","2"):
            fields=image["seats"][seat]["fields"]
            key="A33NT"+writer+"H"
            if key not in fields:
                durable[seat]=None
                continue
            result,_,_=contents(fields,key)
            digest=result.pop("checksum")
            require(checksum(json.dumps(result, ensure_ascii=False,separators=(",",":"),sort_keys=True))==digest,
                    "Owner head checksum differs")
            require(result["revision"]==1 and result["balance"]==total and result["last"]["match_id"]==match,
                    "Cold file has other assets or match ID")
            durable[seat]={"balance":total,"revision":1,"match":match,"checksum":digest}
        disk[phase]=durable
    require(disk["before"]["1"] is not None and disk["before"]["1"] == disk["after"]["1"],
            "The surviving owner's durable receipt changed")
    require(disk["after"]["2"] is not None, "The returning owner's private receipt was not flushed")
    if epoch == "recovery":
        require(disk["before"]["2"] is None, "A returning owner already had a durable receipt")
    else:
        require(disk["before"]["2"] == disk["after"]["2"], "Repeat login changed the durable receipt")
    return {"passed":True,"both_owner_logs":not returning_owner_only,"owners":owners,"editor_slot_2":disk}

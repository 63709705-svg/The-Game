"""Reconcile all ten real native settlement receipts with the field logs and reloaded camp balances."""
import argparse
import json
from pathlib import Path

from verify_account_storage import checksum, contents, require
from verify_restart_ten import account_fields


def verify(profile, log):
    run=profile["namespace"][1:]
    require(profile["slot"]==2 and profile["seat"]==1 and len(run)==32, "Expected a native P1 test namespace")
    root="A33NT"+run
    fields=profile["fields"]
    expected={root+"M"+run+"Zdr"+str(n) for n in range(1,10)} | {root+"H"}
    require({k for k in fields if k.startswith(root)}==expected, "Incomplete native index or unexpected operation")
    head,_,_=contents(fields, root+"H")
    logical=head.copy()
    digest=logical.pop("checksum")
    encoded=json.dumps(logical,ensure_ascii=False,sort_keys=True,separators=(",",":"))
    require(checksum(encoded)==digest and head["revision"]==10 and head["version"]==2, "Invalid committed account head")
    ops=[contents(fields,root+"M"+run+"Zdr"+str(i))[0] for i in range(1,10)]+[head["last_op"]]
    require(head["last"]==ops[-1]["receipt"], "Published final receipt disagrees with journal")
    payloads, camps={},{}
    with log.open("rb") as f:
        for line in f:
            if b" event=TRAINING_PAYLOAD " not in line and b" event=CAMP_MEMORY_END " not in line: continue
            r=dict(token.split("=",1) for token in line.partition(b"[MIFA] ")[2].decode().split() if "=" in token)
            require(r["run"]==run,"Foreign run in source log")
            if r["event"]=="TRAINING_PAYLOAD":
                n=int(r["round"]); require(n not in payloads, "Duplicate game payload"); payloads[n]=r
            else:
                n=int(r["cycle"]); require(n not in camps, "Duplicate camp"); camps[n]=r
    require(set(payloads)==set(range(1,11)) and set(camps)==set(range(11)) and camps[0]["balance"]=="0", "Expected all camp returns")
    records=[]
    total=0
    for n,op in enumerate(ops,1):
        rev=op["receipt"]; p=payloads[n]; camp=camps[n]
        match=f"{run}.r{n}"
        signature="|".join([*(p[k] for k in ("player","outcome","reason","ticks","kills","personal_kills","level","xp","total_xp")),
                              str(int(rev["seal_success"]))])
        amount=int(p["reward"])
        total+=amount
        require(op["id"]==rev["match_id"]==p["match"]==match and op["kind"]=="settle" and op["signature"]==signature, "Wrong persisted transaction identity")
        require(rev["outcome"]==p["outcome"] and rev["base"]==(100 if p["outcome"]=="win" else 40) and rev["bonus"]==(60 if rev["seal_success"] else 0) and
                rev["base"]+rev["bonus"]==rev["total"]==amount and total==int(camp["balance"]) and n==int(camp["revision"]), "Ledger amount differs")
        records.append({"cycle":n,"match":match,"outcome":p["outcome"],"base":rev["base"],"bonus":rev["bonus"],"credit":amount,
                        "reloaded_balance":total,"revision":n})
    require(head["balance"]==total,"Final persistent head balance disagrees")
    return {"run":run,"seat":1,"slot":2,"native_field_count":len(fields),"native_logical_records":len(expected),"head_checksum":digest,
            "committed_balance":total,"rounds":records}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("storage",type=Path);parser.add_argument("logdir",type=Path);parser.add_argument("dest",type=Path)
    args=parser.parse_args()
    profile=account_fields(args.logdir.name,args.storage)
    log,=args.logdir.glob("lua_player01_*.log")
    result=verify(profile,log)
    for name,obj in (("最终十局隔离档.json",profile),("十笔原生交易核验.json",result)):
        with (args.dest/name).open("x",encoding="utf-8") as f:json.dump(obj,f,ensure_ascii=False,indent=2)
    print(f"{result['native_field_count']} P1 slot-2 fields, ten persisted receipts, cumulative={result['committed_balance']}")

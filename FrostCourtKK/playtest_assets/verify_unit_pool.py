"""Audit the optional native-unit pooling experiment, including fresh actor identity and process windows."""
import argparse
import json
from pathlib import Path
from statistics import median

from verify_memory_attribution import difference, points, read_json, require, unique
from verify_resource_memory import evidence


def verify(log, perf, partial_return=False):
    identity=read_json(perf/"target.json")
    require(identity["image"].lower()=="game_x64h.exe" and identity["pid"]>0 and identity["creation_filetime"]>0,"Missing native PID")
    ev=evidence(log,identity)
    unique(ev["RESOURCE_END"],failures="1" if partial_return else "0",owners="1")
    if partial_return:
        failure=unique(ev["RESOURCE_ERROR"])
        require("normal_return_failed" in failure["detail"] and not ev["RESOURCE_POOL_SEMANTICS"],
                "Unexpected incomplete run; partial mode applies only to the known result-button failure")
        semantic={"returned_to_camp":False,"error":failure["detail"]}
    else:
        unique(ev["RESOURCE_CASE"],name="pool_probe_complete",blocks="8",units="1152",**{"pass":"1"})
        semantic=unique(ev["RESOURCE_POOL_SEMANTICS"],lives="2",total_xp="8",round="2")
        require(int(semantic["reward"])==int(semantic["balance"]),"Reward and saved balance differ")
    lives=[unique(ev["RESOURCE_POOL_LIFE"],life=str(n),hits="1",deaths="1",total=str(n*4),stale_alias="0") for n in (1,2)]
    require(len({x["actor"] for x in lives})==2 and len({x["drop"] for x in lives})==2 and
            len({x["spell"] for x in lives})==2, "Reused gameplay identity or duplicate transaction")
    native={}
    for line in log.read_text(encoding="utf-8-sig").splitlines():
        if "[MIFA] " not in line:
            continue
        r=dict(p.split("=",1) for p in line.split("[MIFA] ",1)[1].split() if "=" in p)
        native.setdefault(r["event"],[]).append(r)
    for life in lives:
        orb,actor=life["drop"],life["actor"]
        require(len([r for r in native["XP_ORB_DROP"] if r["id"]==orb and r["source"]==actor])==1 and
                len([r for r in native["XP_TEAM"] if r["id"]==orb and r["gained"]=="4"])==1 and
                len([r for r in native["XP_PICKUP"] if r["id"]==orb and r["amount"]=="4"])==1 and
                len([r for r in native["DAMAGE_APPLIED"] if r["target"]==actor and r["key"]==life["spell"]])==1 and
                len([r for r in native["UNIT_DIED"] if r["target"]==actor and r["team"]=="enemy"])==1,
                "Native damage, drop or payout does not match semantic target")
    if partial_return:
        receipt=unique(native["TRAINING_SAVE"],round="1",player="1",status="saved")
        require(not any(r["round"]=="2" for r in native.get("TRAINING_PHASE",[])),"Partial run did reach round 2")
        semantic["save_receipt"]=receipt
    require(any(r.get("key")=="pool_old_life" and r["reason"]=="stale_actor" for r in native["HIT_REJECTED"]),
            "Stale hit was not rejected")
    stages=("resource_before","resource_after","idle_before","idle_after","engine_gc_after")
    rows=points(ev,perf,identity,stages)
    require(len(rows) in (18,19) and all(r["round"]==1 and r["cycle"]==0 and r["native"]["phase"]=="prepare" for r in rows),
            "Count or identity of controlled memory windows differs")
    metrics=("process_private_B","private_commit_B","process_ws_B","lua_heap_B")
    blocks,groups=[],[]
    for group,first in enumerate(("plain","pool","pool","plain"),1):
        arms={}
        for i,arm in enumerate((first,"plain" if first=="pool" else "pool"),1):
            n=(group-1)*2+i
            a,b=rows[2*n-2:2*n]
            raw=unique(ev["RESOURCE_POOL_BLOCK"],block=str(n),sink=arm,counts="144")
            require(a["stage"]=="resource_before" and b["stage"]=="resource_after" and all(
                r["snapshot"]["block"]==n and r["snapshot"]["sink"]==arm for r in (a,b)),"Mismatched native arm")
            require(all(int(raw[k])==0 for k in ("aliases","stale_wrappers","future_callbacks","unexpected_deaths")) and
                int(raw["native_returned"])+int(raw["native_removed"])==144 and
                ((int(raw["native_returned"])==0) if arm=="plain" else (int(raw["native_returned"])>0)),
                "Native objects did not follow the enrolled lifetime or safety checks")
            delta=difference(a,b)
            arms[arm]={k:delta[k] for k in metrics}
            blocks.append({"block":n,"arm":arm,"delta":arms[arm],"after":{k:b["values"][k] for k in metrics},
                           "runtime":{k:int(raw[k]) for k in ("counts","dirty","raw_alive_checks","raw_live_at_retire",
                               "aliases","stale_wrappers","future_callbacks","native_returned","native_removed")}})
        groups.append(arms)
    require([r["stage"] for r in rows[16:]]==list(stages[2:len(rows)-14]),"Incorrect post-work cleanup sequence")
    contrasts={}
    for k in metrics:
        vals=[g["plain"][k]-g["pool"][k] for g in groups]
        contrasts[k]={"values":vals,"median":median(vals),"mean":sum(vals)/len(vals),"positive":sum(v>0 for v in vals)}
    return {"process":identity,"blocks":blocks,"paired_plain_minus_pool":contrasts,
            "post_cleanup":[{"stage":r["stage"],**{k:r["values"][k] for k in metrics}} for r in rows[16:]],
            "actual_lives":lives,"settled":semantic,
            "old_native_handle_live_checks":sum(b["runtime"]["raw_alive_checks"] for b in blocks if b["arm"]=="pool"),
            "residual_custom_state_before_explicit_reset":sum(b["runtime"]["dirty"] for b in blocks if b["arm"]=="pool")}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log",type=Path)
    parser.add_argument("--performance",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--partial-return",action="store_true",
                        help="Verify the measured blocks and deaths in the run whose return button failed")
    args=parser.parse_args()
    report=verify(args.log,args.performance,args.partial_return)
    args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("Verified 1152 native unit lifecycles and two main-game deaths; "
          +("camp return failed." if args.partial_return else "XP, save and camp return passed."))


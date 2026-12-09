"""Compare equal ordinary-unit lifetimes in one supervised Y3 camp."""
import argparse
import json
from pathlib import Path
from statistics import median
import sys

ASSETS=Path(__file__).resolve().parent
sys.path[:0]=[str(ASSETS),str(ASSETS.parent)]
from verify_choices import events, one, read_native, require
from verify_soak30 import qpc, read_csv


def read_point(rows, samples, block, arm, stage):
    key=dict(block=block,arm=arm,stage=stage)
    first=qpc(one(rows, "LIFETIME_WINDOW", **key))
    last=qpc(one(rows, "LIFETIME_WINDOW_END", **key))
    tail=[s for s in samples if last-4 <= float(s["qpc_s"]) <= last]
    require(last-first>=6.5 and len(tail)>=3, f"Short memory window at {key}")
    return {"samples":len(tail),"start_qpc_s":first,"end_qpc_s":last,
            "private_MiB":median(int(s["private_B"]) for s in tail)/1048576,
            "working_set_MiB":median(int(s["working_set_B"]) for s in tail)/1048576}


def verify(folder):
    log,=folder.glob("lua_player01_*.log")
    rows=read_native(log)
    one(rows, "LIFETIME_END", failures=0, owners=1)
    run=rows[0]["run"]
    identity=json.loads((folder/"performance"/"target.json").read_text(encoding="utf-8"))
    cleanup=json.loads((folder/"cleanup.json").read_text(encoding="utf-8"))
    samples=read_csv(folder/"performance"/"process.csv")
    require(identity["run"]==cleanup["run"]==run and identity["pid"]==cleanup["pid"] and
            identity["creation_filetime"]>0 and cleanup["remaining"]==0 and
            {int(s["pid"]) for s in samples}=={identity["pid"]},"Process identity or exit receipt mismatch")
    blocks=events(rows,"LIFETIME_BLOCK")
    measured=[b for b in blocks if int(b["block"])>0]
    require([int(b["block"]) for b in measured]==list(range(1,19)),"Missing, duplicate or unordered blocks")
    trials=[]
    permutations=set()
    diffs={"fresh_minus_reborn":[],"fresh_minus_idle":[],"reborn_minus_idle":[]}
    for offset in range(0,len(measured),3):
        group=measured[offset:offset+3]
        order=tuple(b["arm"] for b in group)
        require(set(order)=={"fresh","reborn","idle"} and order not in permutations,"Missing crossover treatment")
        permutations.add(order)
        deltas={}
        for b in group:
            block,arm=int(b["block"]),b["arm"]
            expected={"fresh":(192,0,192,192),"reborn":(12,180,12,192),"idle":(0,0,0,0)}[arm]
            require(int(b["waves"])==16 and tuple(int(b[k]) for k in ("made","revived","removed","deaths"))==expected,
                    f"Unexpected treatment workload in block {block}")
            before=read_point(rows,samples,block,arm,"before")
            after=read_point(rows,samples,block,arm,"after")
            delta=after["private_MiB"]-before["private_MiB"]
            deltas[arm]=delta
            trials.append({"block":block,"treatment":arm,"native_created":expected[0],"revivals":expected[1],
                           "deaths":expected[3],"before_window":before,"after_window":after,
                           "private_delta_MiB":delta,"working_set_delta_MiB":after["working_set_MiB"]-before["working_set_MiB"]})
        for pair,values in diffs.items():
            a,b=pair.split("_minus_")
            values.append(deltas[a]-deltas[b])
    return {"run":run,"process":identity,"cleanup":cleanup,"blocks":trials,
            "private_paired_MiB":{k:{"values":v,"median":median(v)} for k,v in diffs.items()}}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    report=verify(args.folder)
    args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report["private_paired_MiB"]))

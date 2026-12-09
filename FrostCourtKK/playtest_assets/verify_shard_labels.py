"""Compare native shard-control creation with bounded reuse in the same Y3 process."""
import argparse
import json
from pathlib import Path
from statistics import mean, median

from verify_memory_attribution import difference, points, read_json, require, unique
from verify_resource_memory import evidence


def verify(log, perf):
    target=read_json(perf / "target.json")
    require(target["image"].lower()=="game_x64h.exe" and target["pid"]>0 and target["creation_filetime"]>0,
            "Missing game process identity")
    ev=evidence(log, target)
    begin=unique(ev["RESOURCE_BEGIN"], shard_label_probe="1", blocks="8", pairs="4")
    case=unique(ev["RESOURCE_CASE"], name="isolated_camp_unchanged", blocks="8", **{"pass":"1"})
    complete=unique(ev["RESOURCE_END"], cases="1", failures="0", owners="1")
    rows=points(ev, perf, target, ("resource_before","resource_after"))
    require(len(rows)==16 and len(ev["RESOURCE_BLOCK"])==8 and len(ev["RESOURCE_GC"])==16 and
            begin["sequence"]<rows[0]["native"]["sequence"] and
            ev["MEMDIAG_POINT_END"][-1]["sequence"]<case["sequence"]<complete["sequence"] and
            all(begin[k]==case[k] for k in ("hero","hp","balance","revision")), "Incomplete or different camp session")
    metrics=("process_private_B","private_commit_B","process_ws_B","lua_heap_B")
    groups,blocks=[],[]
    for pair,first in enumerate(("create","reuse","reuse","create"),1):
        group={}
        for side,arm in enumerate((first,"reuse" if first=="create" else "create"),1):
            block=2*(pair-1)+side
            pre,post=rows[2*block-2:2*block]
            ids=dict(block=str(block), pair=str(pair), rep=str(side), sink=arm)
            receipt=unique(ev["RESOURCE_BLOCK"], **ids)
            markers=(unique(ev["RESOURCE_GC"], side="before", **ids),pre["native"],ev["MEMDIAG_POINT_END"][pre["point"]-1],
                     unique(ev["RESOURCE_LOAD_BEGIN"], **ids),receipt,unique(ev["RESOURCE_GC"],side="after",**ids),
                     post["native"],ev["MEMDIAG_POINT_END"][post["point"]-1])
            require(all(a["sequence"]<b["sequence"] for a,b in zip(markers,markers[1:])), "GC/load timing mismatch")
            for r,stage in ((pre,"resource_before"),(post,"resource_after")):
                require(r["stage"]==stage and r["native"]["phase"]=="prepare" and r["round"]==1 and
                        all(r["native"][k]==v for k,v in ids.items()), "Incorrect Windows memory window")
            widgets=480 if arm=="create" else 30
            counts=dict(attempts=240, schedule_updates=240, scheduled_peak=15, created=240, updated=240, released=240,
                        work_ticks=160, ttl_ticks=10, peak=15, scoped_after=0, alive_after=0,
                        native_widgets_created=widgets, native_widgets_gone=widgets,
                        pairs_hidden=0 if arm=="create" else 240, peak_free_limit=32)
            require(receipt["family"]=="labels" and all(int(receipt[k])==v for k,v in counts.items()),
                    f"Real shard controls or schedule do not match in {block}")
            delta=difference(pre,post)
            group[arm]={k:delta[k] for k in metrics}
            blocks.append(dict(block=block, pair=pair, arm=arm, native=counts, change=group[arm],
                               before={k:pre["values"][k] for k in metrics},after={k:post["values"][k] for k in metrics},
                               window_samples=[pre["window_samples"],post["window_samples"]]))
        groups.append(group)
    effects={}
    for k in metrics:
        vals=[group["create"][k]-group["reuse"][k] for group in groups]
        effects[k]=dict(paired_values=vals,mean=mean(vals),median=median(vals),
                        median_excluding_first_group=median(vals[1:]), positive=sum(v>0 for v in vals),
                        negative=sum(v<0 for v in vals))
    return dict(target=target,duration_seconds=(int(case["counter_ns"])-int(begin["counter_ns"]))/1e9,
                checked_blocks=8,checked_windows=16,blocks=blocks,create_minus_reuse=effects)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log",type=Path)
    parser.add_argument("--performance",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    result=verify(args.log,args.performance)
    args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("Verified 8 shard-control blocks and all 16 process memory windows.")

"""Compare reapplying ordinary-enemy appearance settings with one setup per physical unit."""
import argparse
import json
from pathlib import Path
from statistics import median
import sys
HERE = Path(__file__).resolve().parent
PROJECT=Path.cwd()/'MifaExpeditionArena'
sys.path[:0]=[str(HERE),str(HERE.parent),str(PROJECT/'playtest_assets'),str(PROJECT)]
from verify_unit_lifetime import read_point
from verify_choices import events, one, read_native, require
from verify_soak30 import read_csv


def verify(folder):
    log, = folder.glob("lua_player01_*.log")
    rows = read_native(log)
    done = one(rows, "LIFETIME_END", owners=1, failures=0)
    target = json.loads((folder / "performance" / "target.json").read_text(encoding="utf-8"))
    cleanup = json.loads((folder / "cleanup.json").read_text(encoding="utf-8"))
    samples = read_csv(folder / "performance" / "process.csv")
    require(done["run"] == target["run"] == cleanup["run"] and target["creation_filetime"] > 0 and
            target["pid"] == cleanup["pid"] and cleanup["remaining"] == 0 and cleanup["verified_after_supervisor_cleanup"]
            and {int(s["pid"]) for s in samples} == {target["pid"]}, "Unexpected process identity or exit receipt")
    blocks = events(rows, "APPEARANCE_BLOCK")
    expected = [(-2, "repeat"), (-1, "birth"), *enumerate(
        ("repeat", "birth", "birth", "repeat", "repeat", "birth", "birth", "repeat", "birth", "repeat", "repeat", "birth"), 1)]
    require([(int(b["block"]), b["arm"]) for b in blocks] == expected, "Incomplete or out-of-order treatment")
    templates = {int(r["model"]): r for r in events(rows,"APPEARANCE_TEMPLATE")}
    require(set(templates)=={203042,101479},"Missing native template summaries")
    pictures=events(rows,"APPEARANCE_SNAPSHOT")
    require([(r["arm"],int(r["wave"])) for r in pictures]==[("repeat",1),("repeat",2),("birth",1),("birth",2)],"Missing warm-up camera records")
    all_ids, output, wave_records = set(), [], []
    for b in blocks:
        key, arm = int(b["block"]), b["arm"]
        waves = 2 if key < 0 else 16
        lives = waves * 12
        require(tuple(int(b[k]) for k in ("made", "removed", "revived", "deaths", "drops", "cleared", "binds", "unbinds")) ==
                (12, 12, lives-12, lives, lives, lives, lives, lives),
                f"Native/drop count mismatch in block {key}")
        require(int(b["writes"]) == (lives if arm == "repeat" else 12) and int(b["name_reads"]) == lives and
                int(b["tint_writes"]) == (waves*10 if arm == "repeat" else 10), f"Unequal native appearance reads in block {key}")
        low = one(rows, "LIFETIME_WINDOW_END", stage="before", block=key, arm=arm)["_index"]
        drops = [r for r in events(rows, "XP_ORB_DROP") if low < r["_index"] < b["_index"]]
        ids = {r["id"] for r in drops}
        expected_ids = {f'r1.e{100000+(key+3)*192+n}.l1' for n in range(1,lives+1)}
        require(ids == expected_ids and len(drops) == lives and not all_ids.intersection(ids) and
                sum(int(r["amount"]) for r in drops) == waves * 52, f"Actual unique XP drops do not match block {key}")
        all_ids.update(ids)
        wave_events=[r for r in events(rows,"APPEARANCE_WAVE") if int(r["block"])==key and r["arm"]==arm]
        require([int(r["wave"]) for r in wave_events]==list(range(1,waves+1)),f"Missing physical unit snapshots in block {key}")
        before_mismatches,after_mismatches,visible_reads = 0,0,0
        first_ids=None
        for wave,record in enumerate(wave_events,1):
            live_ids=[]
            raw=record["snapshots"].split(",")
            require(len(raw)==12,f"Missing physical unit receipts at {key}/{wave}")
            for seat,snapshot in enumerate(raw,1):
                physical,template,model,old,new,visible=snapshot.split(":")
                decode=lambda x: "" if x=="-" else bytes.fromhex(x).decode("utf-8")
                old,new=decode(old),decode(new)
                expected_model=101479 if seat%6==0 else 203042
                expected_name="蚀液喷兽" if seat%6==0 else "灰壳爬兽"
                require(int(model)==expected_model and int(template)==int(templates[expected_model]["key"]) and
                        int(physical)>0 and visible in ("0","1"), f"Wrong physical unit {key}/{wave}/{seat}")
                live_ids.append(int(physical))
                before_mismatches+=wave>1 and old!=expected_name
                after_mismatches+=new!=expected_name
                visible_reads+=int(visible)
                wave_records.append(dict(block=key,arm=arm,wave=wave,seat=seat,physical_id=int(physical),template=int(template),model=int(model),
                                         before_name=old,after_name=new,expected_name=expected_name,visible_to_player1=int(visible)))
            require(len(set(live_ids))==12 and (first_ids is None or first_ids==live_ids),f"Physical IDs changed on rebirth at {key}/{wave}")
            first_ids=live_ids
        before = read_point(rows, samples, key, arm, "before")
        after = read_point(rows, samples, key, arm, "after")
        for stage,window in (("before",before),("after",after)):
            window["lua_KiB"]=float(one(rows,"APPEARANCE_LUA",block=key,arm=arm,stage=stage)["heap_KiB"])
        if key > 0:
            output.append({"block": key, "arm": arm, "deaths": lives, "unique_drops": len(ids), "binds": int(b["binds"]), "appearance_writes": int(b["writes"]), "native_name_reads": int(b["name_reads"]),
                           "name_mismatch_before_rebirth_writes":before_mismatches,"name_mismatch_after_treatment":after_mismatches,
                           "visible_to_player1":visible_reads,"before": before, "after": after,
                           "lua_delta_KiB":after["lua_KiB"]-before["lua_KiB"],
                           "private_delta_MiB": after["private_MiB"] - before["private_MiB"],
                           "working_set_delta_MiB": after["working_set_MiB"] - before["working_set_MiB"]})
    pairs = []
    for index in range(0, len(output), 2):
        values = {b["arm"]: b["private_delta_MiB"] for b in output[index:index+2]}
        pairs.append(values["repeat"]-values["birth"])
    return {"templates":templates,"native_warmup_images":[r["file"] for r in pictures],"life_receipts":wave_records,"run": done["run"], "pid": target["pid"], "blocks": output, "exit": cleanup,
            "repeat_minus_birth_MiB": pairs, "paired_median_MiB": median(pairs)}


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    report=verify(args.folder)
    args.out.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    print(report["repeat_minus_birth_MiB"], report["paired_median_MiB"])

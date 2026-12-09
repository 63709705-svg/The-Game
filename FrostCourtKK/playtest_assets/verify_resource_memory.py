"""Cross-check matched native-resource and empty scheduling blocks against same-PID memory samples."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import mean, median

from verify_memory_attribution import difference, points, read_json, require, unique


# Ordinals are the original block order, including the two independent idle references.
PAIRS = {"audio":((2,3),(12,13),(14,15)),
         "particles":((4,5),(10,11),(18,19)),
         "units":((6,7),(8,9),(16,17))}
EXPECTED = ("idle","audio","idle","idle","particles","units","idle","idle","units","particles",
            "idle","idle","audio","audio","idle","idle","units","idle","particles","idle")
REQUESTED = {"audio":480,"particles":640,"units":80}
PACED = {"audio":90,"particles":120,"units":12}
LIFETIMES = {"audio":(1,8),"particles":(3,18),"units":(10,120)}
LIMIT = {"audio":3,"particles":12,"units":5}


def evidence(log, identity):
    native = defaultdict(list)
    owners = set()
    with log.open(encoding="utf-8-sig") as stream:
        for line_number,line in enumerate(stream,1):
            require("[error]" not in line.lower() and "stack traceback:" not in line.lower(), "Native error in resource run")
            if "[MIFA] " not in line:
                continue
            fields = dict(part.split("=",1) for part in line.split("[MIFA] ",1)[1].split() if "=" in part)
            owners.add((fields["run"],fields["client"]))
            if fields["event"].startswith(("RESOURCE_", "MEMDIAG_")):
                fields["sequence"] = line_number
                native[fields["event"]].append(fields)
    require(owners=={(identity["run"],"1")}, "Mixed or missing native game identity")
    return native


def compare(seq, families):
    result = {}
    for family, pairs in families.items():
        comparisons = []
        for ia,ib in pairs:
            x,y = seq[ia-1],seq[ib-1]
            require({x["sink"],y["sink"]}=={"idle",family}, "Resource arms are not matched")
            active,idle = (x,y) if x["sink"]==family else (y,x)
            for key in ("work_ticks","ttl_ticks","requested","schedule_updates"):
                require(active["counts"][key]==idle["counts"][key],f"Different {key} in paired {family} schedules")
            require(active["native"]["family"]==idle["native"]["family"]==family and
                    active["native"]["rep"]==idle["native"]["rep"] and active["native"]["pair"]==idle["native"]["pair"],
                    "Control and real resource blocks do not share native experiment identity")
            measures = {k:active["change"][k]-idle["change"][k] for k in active["change"] if k in idle["change"]}
            comparisons.append({"resource_block":active["block"],"idle_block":idle["block"],"mode":active["native"]["mode"],
                                "requested":active["counts"]["requested"],"work_ticks":active["counts"]["work_ticks"],
                                "resource_first":active["block"]<idle["block"], "resource_minus_idle":measures})
        bursts = [c for c in comparisons if c["mode"]=="burst"]
        paced = [c for c in comparisons if c["mode"]=="paced"]
        require(len(bursts)==2 and len(paced)==1 and {p["resource_first"] for p in bursts}=={True,False},
                "Expected reverse-order burst controls and one representative-rate pair")
        metrics = {}
        for key in sorted(set.intersection(*(set(c["resource_minus_idle"]) for c in bursts))):
            vals = [c["resource_minus_idle"][key] for c in bursts]
            first = [c["resource_minus_idle"][key] for c in bursts if c["resource_first"]]
            last = [c["resource_minus_idle"][key] for c in bursts if not c["resource_first"]]
            metrics[key] = {"pair_differences":vals,"median":median(vals),"mean":mean(vals),
                            "resource_first_mean":mean(first),"resource_second_mean":mean(last),
                            "both_positive":min(vals)>0,"both_negative":max(vals)<0}
        result[family] = {"burst_pairs":bursts,"burst_effects":metrics,"paced_pair":paced[0]}
    return result


def schedule(family, requested, ticks, life):
    # Rebuild the same integer-rate schedule with separate per-frame birth/death counts.
    births = [0]+[(i*requested//ticks)-(i-1)*requested//ticks for i in range(1,ticks+1)]
    peak = max(sum(births[max(1,i-life+1):i+1]) for i in range(1,ticks+1))
    updates = requested*(life-1) if family=="particles" else requested if family=="units" and life>1 else 0
    return peak, updates


def verify(log, folder):
    identity = read_json(folder/"target.json")
    require(identity["image"].lower()=="game_x64h.exe" and identity["pid"]>0 and identity["creation_filetime"]>0,
            "Missing exact game process identity")
    native = evidence(log,identity)
    start = unique(native["RESOURCE_BEGIN"],blocks="20",pairs="9",balance="0",revision="0",tick_hz="20")
    camp = unique(native["RESOURCE_CASE"],name="isolated_camp_unchanged",blocks="20",balance="0",revision="0",**{"pass":"1"})
    end = unique(native["RESOURCE_END"])
    require(int(end["failures"])==0 and int(end["owners"])==1 and int(end["cases"])==len(native["RESOURCE_CASE"]) and
            camp["hero"]==start["hero"] and camp["hp"]==start["hp"], "Native resource run failed or camp changed")
    rows = points(native,folder,identity,("resource_before","resource_after"))
    require([(r["stage"],r["snapshot"]["block"],r["snapshot"]["sink"]) for r in rows] ==
            [(stage,n,sink) for n,sink in enumerate(EXPECTED,1) for stage in ("resource_before","resource_after")],
            "Missing or reordered Windows resource sample")
    require(all(r["cycle"]==0 and r["round"]==1 and r["native"]["phase"]=="prepare" for r in rows),
            "Resource experiment changed game state or round")
    require(start["sequence"]<rows[0]["native"]["sequence"] and
            native["MEMDIAG_POINT_END"][-1]["sequence"]<camp["sequence"]<end["sequence"],
            "Native session does not bracket the resource observations")
    require(len(native["RESOURCE_GC"])==2*len(EXPECTED) and len(native["RESOURCE_BLOCK"])==len(EXPECTED),
            "Wrong number of GC receipts or native resource blocks")
    blocks = []
    for n,sink in enumerate(EXPECTED,1):
        pre,post = rows[2*n-2:2*n]
        receipt = unique(native["RESOURCE_BLOCK"],block=str(n))
        load = unique(native["RESOURCE_LOAD_BEGIN"],block=str(n))
        require(receipt["sink"]==sink, f"Resource receipt disagrees with Windows block {n}")
        counts = {k:int(receipt[k]) for k in ("requested","created","updated","released","peak","scoped_after",
                     "alive_after","attempts","schedule_updates","scheduled_peak","work_ticks","ttl_ticks","elapsed_ns",
                     "observed_dead","audio_3d","audio_2d")}
        immutable = ("family","mode","pair","rep","sink","keys","unit_type","work_ticks","ttl_ticks","requested")
        require(all(receipt[k]==load[k]==pre["native"][k]==post["native"][k] for k in immutable) and
                all(int(post["native"][k])==v for k,v in counts.items()),f"Resource evidence changed within block {n}")
        expected_peak,expected_updates = schedule(receipt["family"],counts["requested"],counts["work_ticks"],counts["ttl_ticks"])
        require(counts["attempts"]==counts["requested"] and counts["scheduled_peak"]==expected_peak and
                counts["schedule_updates"]==expected_updates and int(receipt["counter_ns"])-int(load["counter_ns"])==
                counts["elapsed_ns"]>0, f"Independent schedule/elapsed reconciliation failed in block {n}")
        require(all(val>=0 for key,val in counts.items() if key!="alive_after") and counts["scoped_after"]==0 and
                (counts["alive_after"]==-1 if sink=="audio" else counts["alive_after"] in (0,-1)),
                f"Invalid cleanup counts for block {n}")
        if sink=="idle":
            require(counts["created"]==counts["updated"]==counts["released"]==counts["peak"]==counts["alive_after"]==0,
                    f"Native resource found in empty block {n}")
            if n in (1,20):
                require((receipt["family"],receipt["mode"],receipt["rep"],receipt["pair"])==("reference","idle","0","0")
                        and counts["requested"]==0, "First and last idle references must have an empty schedule")
        else:
            paced = receipt["mode"]=="paced"
            require(receipt["mode"] in ("burst","paced") and
                    counts["requested"]==counts["created"]==counts["released"]==(PACED if paced else REQUESTED)[sink] and
                    counts["work_ticks"]==(800 if paced else 160) and counts["ttl_ticks"]==LIFETIMES[sink][int(paced)] and
                    0<counts["peak"]==expected_peak<=LIMIT[sink] and counts["updated"]==expected_updates and
                    (sink=="audio" or counts["alive_after"]==0),
                    f"Unexpected lifecycle, schedule or native survivors in block {n}")
        require((counts["observed_dead"]==0 if sink=="audio" else counts["observed_dead"]==counts["created"]) and
                counts["audio_3d"]+counts["audio_2d"]==(counts["created"] if sink=="audio" else 0),
                f"Native destruction or audio receipts differ in block {n}")
        gc = []
        for side,point in (("before",pre),("after",post)):
            raw = unique(native["RESOURCE_GC"],block=str(n),side=side)
            t0,t1 = int(raw["start_ns"]),int(raw["end_ns"])
            require(t0<=t1<=point["snapshot"]["native_counter_ns"],f"Invalid {side} GC timing in block {n}")
            if side=="after":
                require(t0>=int(native["MEMDIAG_POINT_END"][pre["point"]-1]["counter_ns"]),
                        f"GC overlaps baseline measurements for block {n}")
            gc.append({"side":side,"duration_ms":(t1-t0)/1e6, "lua_before_B":float(raw["before_kib"])*1024,
                       "lua_after_B":float(raw["after_kib"])*1024})
        chain = [unique(native["RESOURCE_GC"],block=str(n),side="before"),pre["native"],
                 native["MEMDIAG_POINT_END"][pre["point"]-1],load,receipt,
                 unique(native["RESOURCE_GC"],block=str(n),side="after"),post["native"],native["MEMDIAG_POINT_END"][post["point"]-1]]
        require(all(a["sequence"]<b["sequence"] for a,b in zip(chain,chain[1:])), f"Resource evidence order in block {n}")
        blocks.append({"block":n,"sink":sink,"native":receipt,"counts":counts,"both_gc":gc,
                       "before_point":pre["point"],"after_point":post["point"],"change":difference(pre,post)})
    effects = compare(blocks,PAIRS)
    totals = {}
    for family in PAIRS:
        included = [b["counts"] for b in blocks if b["sink"]==family]
        totals[family] = {k:sum(r[k] for r in included) for k in
                          ("requested","created","released","observed_dead","updated","audio_3d","audio_2d")}
        totals[family]["maximum_concurrent"] = max(r["peak"] for r in included)
    return {"run":identity["run"],"game":identity,"point_count":len(rows),"block_count":len(blocks),
            "duration_s":(int(camp["counter_ns"])-int(start["counter_ns"]))/1e9,"resource_totals":totals,
            "min_regular_samples":min(r["window_samples"] for r in rows),
            "max_scan_duration_s":max(r["scan_duration_s"] for r in rows),
            "first_last_idle_reference":{"first_block":blocks[0]["change"],"last_block":blocks[-1]["change"],
                "full_span_change":difference(rows[0],rows[-1])},
            "families":effects,"blocks":blocks,"points":rows,
            "interpretation":"各组比较完整 Lua GC 之后的进程内存与虚拟区域分类。资源减空组的差值按实际先后成对列出。"
                "两组等量突发负载按相反顺序比较。接近实战速率的独立配对单列。观测范围不足以确定具体引擎分配器或每个对象的占用。"
                "单位实组执行单位创建、状态设置、模型替换、一次待机动画及移除；资源对比覆盖这些调用的合计影响。"
                "音频的回收依据是原生播放、停止回执，当前 SDK 未提供活跃原声道枚举。"}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log",type=Path)
    parser.add_argument("--performance",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    args=parser.parse_args()
    try:
        report=verify(args.log,args.performance)
        args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(f"Verified {report['block_count']} controlled blocks and {report['point_count']} phase snapshots.")
    except (OSError,ValueError,KeyError,IndexError,TypeError) as exc:
        parser.exit(1,f"FAIL: {exc}\n")

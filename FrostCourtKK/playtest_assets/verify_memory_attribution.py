"""Check a Y3 memory diagnostic run and reproduce the within-process workload comparisons."""
import argparse
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean, median


KINDS = ("private", "image", "mapped", "unclassified")
ARMS = ["default", "file", "file", "default", "file", "default", "default", "file"]
STAGES = ("prepare", "result_pre_gc", "result_post_gc", "log_before", "log_after",
          "idle_before", "idle_after", "engine_post_gc")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def markers(log):
    data = defaultdict(list)
    workloads, blocks = {}, {}
    active = block = None
    with log.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if "[MIFA_MEMDIAG_LOG] " in line:
                require(block is not None, "Control payload outside its native block")
                message = line[line.index("[MIFA_MEMDIAG_LOG] "):].rstrip("\r\n").encode("utf-8")
                block["lines"] += 1
                require(int(message.split(maxsplit=2)[1]) == block["lines"], "Missing or repeated control payload line")
                block["bytes"] += len(message)
                block["digest"].update(message+b"\n")
                continue
            if "[MIFA] " not in line:
                continue
            message = line[line.index("[MIFA] "):].rstrip("\r\n")
            fields = dict(word.split("=",1) for word in message.split() if "=" in word)
            event = fields["event"]
            if active is not None:
                active["messages"] += 1
                active["bytes"] += len(message.encode("utf-8"))
                if event == "DAMAGE_APPLIED":
                    active["damage_events"] += 1
                    active["damage_amount"] += float(fields.get("amount",0))
                if event in ("CAST_COMMITTED","AREA_CAST"):
                    active["casts"] += 1
                if event == "PACE_CHOICE":
                    active["choices"] += 1
            if event == "SOAK30_CASE" and fields.get("name") == "camp_balance_reloaded":
                active = {"messages":0,"bytes":0,"damage_events":0,"damage_amount":0,"casts":0,"choices":0}
            if event == "SOAK30_CLEAN" and fields["stage"] == "result":
                workloads[int(fields["round"])] = active
                active = None
            if event == "MEMDIAG_POINT" and fields["stage"] == "log_before":
                block = {"lines":0,"bytes":0,"digest":hashlib.sha256()}
                blocks[int(fields["block"])] = block
            if event == "MEMDIAG_POINT" and fields["stage"] == "log_after":
                block = None
            if event.startswith("MEMDIAG_") or event in ("SOAK30_BEGIN","SOAK30_END","SOAK30_FINISH"):
                data[event].append(fields)
    for b in blocks.values():
        b["sha256"] = b.pop("digest").hexdigest()
    return data,workloads,blocks


def memory_values(snapshot):
    result = {}
    for kind in KINDS:
        z, w = snapshot["regions"][kind], snapshot["resident"][kind]
        require(min(z.values()) >= 0 and min(w.values()) >= 0, "Negative memory classification")
        require(w["resident_B"] == w["nonshareable_resident_B"]+w["shareable_resident_B"] and
                w["shared_by_multiple_processes_B"] <= w["shareable_resident_B"], "Non-reconciling working set")
        result[kind+"_commit_B"] = z["committed_B"]
        result[kind+"_reserved_uncommitted_B"] = z["reserved_uncommitted_B"]
        result[kind+"_resident_B"] = w["resident_B"]
        result[kind+"_nonshareable_resident_B"] = w["nonshareable_resident_B"]
    require(sum(snapshot["private_commit_by_protection_B"].values()) == result["private_commit_B"],
            "Private commit protection breakdown differs")
    for protection,size in snapshot["private_commit_by_protection_B"].items():
        result["private_commit_"+protection+"_B"] = size
    result["classified_ws_total_B"] = sum(snapshot["resident"][k]["resident_B"] for k in KINDS)
    result["private_allocation_base_count"] = snapshot["private_committed_allocations"]
    result["process_ws_at_scan_B"] = snapshot["after"]["working_set_B"]
    result["process_private_at_scan_B"] = snapshot["after"]["private_B"]
    result["resident_minus_process_ws_at_scan_B"] = result["classified_ws_total_B"]-result["process_ws_at_scan_B"]
    result["private_usage_minus_mem_private_commit_B"] = result["process_private_at_scan_B"]-result["private_commit_B"]
    for key in ("handle_count","gdi_count","user_object_count"):
        if snapshot["after"].get(key) is not None:
            result[key] = snapshot["after"][key]
    return result


def difference(a, b, field="values"):
    return {k:b[field][k]-a[field][k] for k in a[field] if k in b[field]}


def check_transitions(rows):
    last = {}
    for row in rows:
        s = row["snapshot"]
        pred = last.get(s["stage"])
        interval = s["since_previous_same_stage"]
        if pred is None:
            require(interval is None, "Unexpected predecessor at first phase snapshot")
        else:
            require(interval["previous_point"] == pred["snapshot"]["point"] and interval["previous_round"] == pred["round"],
                    "Mismatched predecessor for resident or allocation comparison")
            common = interval["retained_resident_addresses_B"]
            require(common+interval["new_resident_addresses_B"] == row["values"]["classified_ws_total_B"] and
                    common+interval["no_longer_resident_addresses_B"] == pred["values"]["classified_ws_total_B"],
                    "Retained, entered and departed resident-page membership does not reconcile")
            allocation_delta = (interval["private_commit_new_base_B"]-interval["private_commit_gone_base_B"]
                                +interval["private_commit_change_at_existing_bases_B"])
            require(allocation_delta == difference(pred,row)["private_commit_B"], "Private allocation deltas do not reconcile")
        last[s["stage"]] = row


def points(native, root, identity, allowed_stages=STAGES):
    start, stop = native["MEMDIAG_POINT"], native["MEMDIAG_POINT_END"]
    snapshots = [json.loads(line) for line in (root/"memory_attribution.jsonl").read_text(encoding="utf-8").splitlines()]
    require(len(start) == len(stop) == len(snapshots) > 0, "Native and OS marker counts differ")
    with (root/"process.csv").open(encoding="utf-8-sig",newline="") as stream:
        counters = list(csv.DictReader(stream))
    require(all(int(r["pid"]) == identity["pid"] for r in counters), "Regular samples contain another PID")
    out = []
    previous_end = 0
    for index,(a,b,s) in enumerate(zip(start,stop,snapshots),1):
        for key in ("run","client","stage","cycle","round","phase","block","sink"):
            require(a.get(key) == b.get(key), f"Different {key} across native snapshot window {index}")
        require(a["run"] == s["run"] == identity["run"] and a["client"] == "1" and
                (s["pid"],s["creation_filetime"]) == (identity["pid"],identity["creation_filetime"]),
                f"Wrong owner in snapshot {index}")
        require(s["point"] == index and s["stage"] == a["stage"] and s["stage"] in allowed_stages and s["phase"] == a["phase"] and
                s["cycle"] == int(a["cycle"]) and s["round"] == int(a["round"]) and s["native_counter_ns"] == int(a["counter_ns"]),
                f"Inconsistent stage or QPC identity in snapshot {index}")
        require(s.get("block") == (int(a["block"]) if a.get("block") else None) and s.get("sink") == a.get("sink"),
                f"Wrong experimental arm in snapshot {index}")
        t0, t1 = int(a["counter_ns"])/1e9, int(b["counter_ns"])/1e9
        require(previous_end <= t0 <= s["qpc_start_s"] <= s["qpc_end_s"] <= t1 and t1-t0 >= 3.99,
                f"Windows measurement outside the native four-second hold, point {index}")
        previous_end = t1
        selected = [r for r in counters if t0 <= float(r["qpc_s"]) <= t1]
        require(selected, f"No regular counters inside window {index}")
        values = memory_values(s)
        window = {}
        for source,name in (("working_set_B","process_ws_B"),("private_B","process_private_B")):
            vals = [int(r[source]) for r in selected]
            require(min(vals)>0, "Invalid process counter")
            window[name] = {"median":median(vals),"min":min(vals),"max":max(vals)}
            values[name] = median(vals)
        values["lua_heap_B"] = float(a["lua_kib"])*1024
        if "log_bytes" in a:
            values["sdk_log_file_bytes"] = int(a["log_bytes"])
        for key,value in a.items():
            if key.startswith(("sdk_","probe_")) or key in ("choice_panels","choice_nodes"):
                values[key] = int(value)
        out.append({"point":index,"stage":s["stage"],"cycle":s["cycle"],"round":s["round"],
                    "native":a,"snapshot":s,"window_samples":len(selected),"window_memory":window,"values":values,
                    "sample_lag_s":round(s["qpc_start_s"]-t0,5),"scan_duration_s":round(s["qpc_end_s"]-s["qpc_start_s"],5)})
    check_transitions(out)
    return out


def unique(seq, **fields):
    matches = [r for r in seq if all(r.get(k) == v for k,v in fields.items())]
    require(len(matches)==1, f"Expected one diagnostic point for {fields}, found {len(matches)}")
    return matches[0]


def trend(rows):
    changes = [r["snapshot"]["since_previous_same_stage"] for r in rows[1:]]
    delta = difference(rows[0],rows[-1])
    allocations = {k:sum(c[k] for c in changes) for k in
                   ("private_commit_new_base_B","private_commit_gone_base_B","private_commit_change_at_existing_bases_B")}
    allocations["private_commit_new_minus_gone_base_B"] = (
        allocations["private_commit_new_base_B"] - allocations["private_commit_gone_base_B"])
    allocations["private_commit_total_change_B"] = delta["private_commit_B"]
    require(allocations["private_commit_new_minus_gone_base_B"]+
            allocations["private_commit_change_at_existing_bases_B"]==delta["private_commit_B"],
            "Cumulative private commit classification does not reconcile")
    return {"rounds":[r["round"] for r in rows],"first_point":rows[0]["point"],"last_point":rows[-1]["point"],
            "first_to_last_change":delta, "private_commit_allocation_components":allocations,
            "step_changes":[difference(a,b) for a,b in zip(rows,rows[1:])]}


def group_effect(arms, pairs):
    # Within-pair default minus file; order within adjacent pairs is counterbalanced.
    comparisons = []
    for left,right in pairs:
        x,y = arms[left],arms[right]
        require(x["sink"] != y["sink"], "Expected contrasting adjacent arms")
        default,file = (x,y) if x["sink"] == "default" else (y,x)
        keys = default["change"].keys() & file["change"].keys()
        comparisons.append({"default":default["index"],"file":file["index"],
                            "difference":{k:default["change"][k]-file["change"][k] for k in sorted(keys)}})
    all_keys = set.intersection(*(set(c["difference"]) for c in comparisons))
    effects = {}
    for k in sorted(all_keys):
        ds = [c["difference"][k] for c in comparisons]
        effects[k] = {"default_minus_file_mean":mean(ds),"pair_differences":ds,
                      "default_minus_file_median":median(ds),
                      "signs_concordant":all(v>0 for v in ds) or all(v<0 for v in ds)}
        if len(ds)>2:
            effects[k]["mean_excluding_initial_pair"] = mean(ds[1:])
    return {"matched_pairs":comparisons,"effects":effects}


def battle_arms(all_points, workloads, count):
    rounds, gc = [], []
    for n in range(1,count+1):
        camp = unique(all_points,stage="prepare",cycle=n-1)
        result = unique(all_points,stage="result_pre_gc",cycle=n)
        reclaimed = unique(all_points,stage="result_post_gc",cycle=n)
        returned = unique(all_points,stage="prepare",cycle=n)
        require(camp["point"]<result["point"]<reclaimed["point"]<returned["point"], "Incomplete expedition lifecycle")
        sink = result["native"]["sink"]
        require(sink == reclaimed["native"]["sink"] == returned["native"]["sink"] ==
                (ARMS[n-1] if n<=len(ARMS) else "default"), "Incorrect battle logging arm")
        load = workloads[n]
        require(load is not None and load["messages"] == int(result["native"]["cycle_messages"]) and
                load["bytes"] == int(result["native"]["cycle_bytes"]), f"Native log byte or line count differs in cycle {n}")
        require(all(load[k] == int(result["native"][k]) for k in ("damage_events","casts","choices")) and
                abs(load["damage_amount"]-float(result["native"]["damage_amount"])) < .011,
                f"Workload counters differ in cycle {n}")
        previous_result = unique(all_points,stage="result_post_gc",cycle=n-1) if n>1 else None
        rounds.append({"index":n,"sink":sink,"workload":load,"change":difference(camp,returned),
                       "previous_post_gc_to_this_post_gc":difference(previous_result,reclaimed) if previous_result else None,
                       "camp_before_point":camp["point"],"camp_after_point":returned["point"]})
        lua_pre, lua_post = (float(reclaimed["native"][k])*1024 for k in ("gc_before_kib","gc_after_kib"))
        gc.append({"cycle":n,"start_point":result["point"],"stop_point":reclaimed["point"],
                   "lua_heap_immediately_before_B":lua_pre,"lua_heap_immediately_after_B":lua_post,
                   "lua_reclaimed_B":lua_pre-lua_post,"change":difference(result,reclaimed)})
    effects = group_effect(rounds[:8],[(0,1),(2,3),(4,5),(6,7)])
    return rounds,gc,effects


def controlled_arms(samples, raw_blocks, config):
    blocks = []
    require(len(raw_blocks)==4 and len({b["sha256"] for b in raw_blocks.values()})==1,
            "Fixed log control blocks did not contain identical numbered payloads")
    for n,sink in enumerate(("default","file","file","default"),1):
        a = unique([r for r in samples if r["snapshot"]["block"]==n],stage="log_before")
        b = unique([r for r in samples if r["snapshot"]["block"]==n],stage="log_after")
        actual = raw_blocks[n]
        require(a["point"]<b["point"] and a["native"]["sink"]==b["native"]["sink"]==sink and
                a["native"]["phase"]==b["native"]["phase"]=="prepare","Invalid fixed log control transition")
        require(int(a["native"]["lines"])==int(a["native"]["bytes"])==0 and
                actual["lines"]==int(b["native"]["lines"])==int(config["lines"])>0 and
                actual["bytes"]==int(b["native"]["bytes"])>0,"File evidence disagrees with control payload accounting")
        blocks.append({"index":n,"sink":sink,"payload":actual,"start_point":a["point"],"stop_point":b["point"],
                       "change":difference(a,b)})
    return blocks,group_effect(blocks,[(0,1),(2,3)])


def cache_summary(records):
    rows = [r for r in records if r["stage"]=="result_post_gc"]
    keys = sorted(k for k in rows[0]["values"] if
                  (k.startswith(("sdk_","probe_")) and k!="sdk_log_file_bytes") or k in ("choice_panels","choice_nodes"))
    ranges = {}
    for k in keys:
        vals = [r["values"][k] for r in rows]
        ranges[k] = {"first":vals[0],"last":vals[-1],"min":min(vals),"max":max(vals)}
    layout = ("sdk_ui","choice_panels","choice_nodes")
    if not all(k in rows[-1]["values"] for k in layout):
        return {"counter_ranges":ranges}
    first = len(rows)-1
    while first>0 and all(rows[first-1]["values"][k]==rows[-1]["values"][k] for k in layout):
        first -= 1
    return {"counter_ranges":ranges,"constant_ui_count_suffix":{
        "first_cycle":rows[first]["cycle"],"last_cycle":rows[-1]["cycle"],"points":len(rows)-first,
        "counts":{k:rows[-1]["values"][k] for k in layout},"change":difference(rows[first],rows[-1])}}


def verify(log, directory, reference=None):
    native, loads, raw_blocks = markers(log)
    identity = read_json(directory/"target.json")
    run = identity["run"]
    require(identity["image"].lower()=="game_x64h.exe" and identity["pid"]>0 and identity["creation_filetime"]>0,
            "Missing supervised game identity")
    require(all(r.get("run")==run and r.get("client")=="1" for records in native.values() for r in records),
            "Native diagnostic streams refer to different runs or seats")
    begin, finish, end, config = (unique(native[name]) for name in ("SOAK30_BEGIN","SOAK30_FINISH","SOAK30_END","MEMDIAG_CONFIG"))
    count = int(finish["rounds"])
    require(int(end["failures"])==0 and int(end["owners"])==1 and int(begin["speed"])==1 and
            int(finish["elapsed_ns"])==int(finish["counter_ns"])-int(begin["counter_ns"])>=1800_000_000_000
            and count>=8, "Incomplete or accelerated scenario")
    records = points(native,directory,identity)
    sequence = ["prepare"]
    for _ in range(count):
        sequence.extend(("result_pre_gc","result_post_gc","prepare"))
    sequence.extend(("log_before","log_after")*4)
    sequence.extend(("idle_before","idle_after","engine_post_gc"))
    require([r["stage"] for r in records]==sequence, "Missing or unordered diagnostic stages")
    rounds,gc,battle_effect = battle_arms(records,loads,count)
    blocks,fixed_effect = controlled_arms(records,raw_blocks,config)
    pre,post,engine = (unique(records,stage=s) for s in ("idle_before","idle_after","engine_post_gc"))
    holds = native["MEMDIAG_POINT_END"]
    idle_ns = post["snapshot"]["native_counter_ns"]-int(holds[pre["point"]-1]["counter_ns"])
    require(idle_ns>=30_000_000_000 and int(holds[post["point"]-1]["counter_ns"])<=int(engine["native"]["engine_gc_start_ns"])<=
            int(engine["native"]["engine_gc_end_ns"])<=engine["snapshot"]["native_counter_ns"], "Idle or engine GC timing differs")
    stage_trends = {key:trend([r for r in records if r["stage"]==key])
                    for key in ("prepare","result_pre_gc","result_post_gc")}
    main_wall_s = int(finish["elapsed_ns"])/1e9
    main_hold_s = sum((int(b["counter_ns"])-int(a["counter_ns"]))/1e9 for a,b in
                      zip(native["MEMDIAG_POINT"],holds) if a["stage"] in ("prepare","result_pre_gc","result_post_gc"))
    report = {"run":run,"game":identity,"main_wall_s":main_wall_s,"main_marked_hold_s":main_hold_s,
              "wall_less_marked_holds_s":main_wall_s-main_hold_s,"rounds":count,
              "point_count":len(records),"minimum_regular_samples_per_hold":min(r["window_samples"] for r in records),
              "largest_scan_s":max(r["scan_duration_s"] for r in records),
              "max_unclassified_resident_B":max(r["values"]["unclassified_resident_B"] for r in records),
              "max_abs_resident_minus_ws_at_scan_B":max(abs(r["values"]["resident_minus_process_ws_at_scan_B"]) for r in records),
              "stage_trends":stage_trends,"cycles":rounds,"gc_per_cycle":gc,"post_lua_gc_caches":cache_summary(records),
              "battle_first_eight_paired_effects":battle_effect,"fixed_logging_configuration":config,
              "fixed_logging_blocks":blocks,"fixed_logging_paired_effects":fixed_effect,
              "idle":{"elapsed_s":idle_ns/1e9,"change":difference(pre,post)},
              "engine_gc":{"duration_ms":(int(engine["native"]["engine_gc_end_ns"])-int(engine["native"]["engine_gc_start_ns"]))/1e6,
                           "change":difference(post,engine)},"points":records,
              "interpretation":{"process_ws_B":"每个稳定窗口内同一游戏 PID 工作集的中位数。",
                   "process_private_B":"每个稳定窗口内同一游戏 PID 私有提交量的中位数。",
                   "regions":"VirtualQueryEx 报告 MEM_COMMIT 所属的虚拟区域类型。进程私有提交还受写时复制等机制影响。",
                   "resident":"QueryWorkingSet 采样当刻驻留页，按同时期虚拟区域分组。留存按两次都驻留的虚拟地址计，地址可以重用。访问频率及未驻留页温度无法由此确定。",
                   "allocator":"MEM_PRIVATE 可归于多个原生分配器。观测范围内未取得堆栈、具体堆名或引擎对象分配器的标签。",
                   "allocation_bases":"每两个相邻同阶段扫描按有私有已提交页的虚拟分配基址归组，分别累加两次皆见基址的提交变化、新见基址的提交量与消失基址的提交量。新见与消失也可由既有预留区在零提交与正提交之间切换而产生。基址可重用，两次扫描之间无法确认持续存活或同一逻辑对象。",
                   "logging":"default 使用本机 SDK 配置的原生输出，file 抑制同组消息的原生转发，两路均写入文件。战斗臂工作量随局况变化。静止ABBA固定消息数、有效字节和正文摘要。",
                   "aggregation":"每组效应用同组 default 的末减初变化减去 file 的末减初变化；两组静止重复的样本量不足以估计置信区间。",
                   "timing":"主段墙钟含新增稳定窗口。墙钟减去逐点标记时长仍含调用 Lua GC 等窗口间开销；末营日志与静置控制在主段结束以后。",
                   "documentation":["https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-virtualqueryex",
                                    "https://learn.microsoft.com/en-us/windows/win32/api/psapi/nf-psapi-queryworkingset",
                                    "https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-psapi_working_set_block",
                                    "https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-process_memory_counters_ex"]}}
    if reference:
        base = read_json(reference)
        require(base["run"]!=run and base["native"]["native_elapsed_ns"]>=1800_000_000_000,
                "Invalid historical comparison")
        report["reference"] = {"run":base["run"],"rounds":base["native"]["rounds"],
            "result_first_to_last_change_B":{k:base["memory_trends"]["result"][k]["first_to_last_B"]
                                              for k in ("working_set_B","private_B")},
            "method":"旧轮清理期采用原生标记附近同阶段中位；新轮另设4秒静置、Lua GC和交错日志路径。两轮差异仅作背景对照。"}
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log",type=Path)
    parser.add_argument("--performance",required=True,type=Path)
    parser.add_argument("--reference",type=Path)
    parser.add_argument("--out",required=True,type=Path)
    args=parser.parse_args()
    try:
        result=verify(args.log,args.performance,args.reference)
        args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        print(f"Verified {result['point_count']} Windows snapshots, {result['rounds']} expeditions, 4 identical logging workloads.")
    except (ValueError,TypeError,KeyError,IndexError,OSError) as exc:
        parser.exit(1,f"FAIL: {exc}\n")

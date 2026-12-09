"""Summarize the verified P1 page lifecycles, source coverage, and call overlap across expeditions."""
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path


MIB=1048576
SIZES=(16580608,33554432)
PHASE={"field":"野外","boss":"首领","selection":"本席选卡","team_selection_without_P1":"仅同伴选卡",
       "camp":"营地","settlement_to_camp":"结算至回营","departure_or_outside_phase_marks":"出发或时段标记外"}
UNCHANGED="same_position_without_observed_reversal"
PRESENT_AGAIN="same_position_later_commit_without_observed_release"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def report(room,path):
    doc=read(path)
    folder=room/"performance/party-camp-source"
    source=read(folder/"matched.json")
    hz=source["frequency_hz"]
    scope=doc["project_span_quality"]
    shots=[read(folder/f"camp{i}.json") for i in source["camps"]]
    lines=["# 暖局新增提交页的来源与下一营状态","",
        f"房号 `{doc['run']}`，只关联 P1 进程 {doc['pid']}。原 VM 流共收下 P1 {source['p1_rows']:,} 条事件，P1 匹配缓冲省略 {source['buffer_dropped']} 条，四席原采集回执留存。SDK 批次连续且条数与尾记相符为 {scope['verified_batch_sequence']}，另有 {scope['pickup_spans']:,} 条拾取字体调用区间。",""]
    if source["earliest_omitted_native_qpc"] is not None and shots:
        delta=(source["earliest_omitted_native_qpc"]-shots[-1]["end_qpc"])/hz
        lines.extend([f"进程退出后舍弃的 P1 尾批有 {source['after_exit_omitted_p1']} 条，其最早原生事件时刻与末营扫描结束的差为 {delta:+.3f} 秒。每个相邻扫描区间的遗漏数已分开复核。",""])
    else:
        lines.extend(["没有 P1 退出尾批事件。",""])
    lines.extend(["## 逐营观测","",
        "| 营 | 追加扫描耗时 ms | 与四席常规扫描的间隔 ms | 15.8125 MiB 组合计变化 MiB | 32 MiB 组合计变化 MiB |",
        "|---:|---:|---:|---:|---:|"])
    for shot in shots:
        delta=[(shot["extra_scan_committed_B"][str(s)]-shot["regular_scan_committed_B"][str(s)])/MIB for s in SIZES]
        lines.append(f"| {shot['cycle']} | {(shot['end_qpc']-shot['start_qpc'])*1000/hz:.1f} | {(shot['start_qpc']-shot['regular_scan_end_qpc'])*1000/hz:.1f} | {delta[0]:+.3f} | {delta[1]:+.3f} |")
    lines.extend(["","## 新增页及来源覆盖","",
        "每个营间的新增页按相邻静止扫描差分。严格命中要求真实 P1 事件头、所有者和时序都符合该页最后一次可见提交。下表后两栏只计算来源严格命中且下一营仍提交的页。末营缺后继，以空线表示。","",
        "| 营 | 容量 MiB | 新增 MiB | 严格命中 MiB | 未能严格归属 MiB | 下一营同址、期间未见再次操作 MiB | 下一营同址、期间另有再次提交 MiB |",
        "|---|---:|---:|---:|---:|---:|---:|"])
    group=defaultdict(Counter); ph=defaultdict(Counter); calls=defaultdict(Counter)
    form=defaultdict(Counter);unique=defaultdict(set)
    baseline=defaultdict(Counter); baseline_bytes=defaultdict(Counter); retained=Counter()
    uncertain=defaultdict(Counter); thread_names={}
    for tr,overview in zip(doc["transitions"],doc["summaries"],strict=True):
        a,b=tr["camps"]
        for r in tr["rows"]:
            size=r["capacity_B"];n=r["bytes"];key=(a,b,size)
            group[key]["all"]+=n
            if r["status"]!="last_observed_commit":
                uncertain[size,a>0][r["status"]]+=n
                continue
            group[key]["strict"]+=n
            fate=r["following_checkpoint"];group[key][fate]+=n
            ctx=r["context"]
            label=ctx["named_thread_if_recorded"] or ""
            if ctx["tid_observed_presenting_P1_primary_chain"]:label+=("、" if label else "")+"曾提交 P1 主呈现链"
            if label:thread_names[r["tid"]]=label
            if a==0 or fate!=UNCHANGED:continue
            retained[size,a,b]+=n
            ph[size,ctx["phase"],r["tid"]][(a,b)]+=n
            extent=r.get("primary_vm_request_extent_B")
            form[size,r["tid"],extent][(a,b)]+=n
            unique[size,r["tid"],extent,a,b].add((r["commit_qpc"],r["flags"]))
            kind=tuple(ctx["overlapping_project_call_intervals"])
            calls[size,kind][(a,b)]+=n
        for r in overview["all_P1_commit_request_comparison"]:
            if a>0 and r["within_instrumented_warm_window"]:
                baseline[a,b][tuple(r["overlapping_project_calls"])]+=r["all_owned_commit_requests"]
                baseline_bytes[a,b][tuple(r["overlapping_project_calls"])]+=r["all_owned_requested_B"]
        for size in SIZES:
            c=group[a,b,size]
            later=tr["following_camp"]
            def fmt(n):return f"{n/MIB:.3f}"
            values=[fmt(c["all"]),fmt(c["strict"]),fmt(c["all"]-c["strict"]),
                fmt(c[UNCHANGED]) if later is not None else "—",fmt(c[PRESENT_AGAIN]) if later is not None else "—"]
            lines.append(f"| {a}→{b} | {size/MIB:g} | "+" | ".join(values)+" |")
    lines.extend(["","暖局未能严格归属的页按原因汇总；最末一段也计入。","",
          "| 容量 MiB | 记录的原因 | MiB |","|---:|---|---:|"])
    for size in SIZES:
        if not uncertain[size,True]:lines.append(f"| {size/MIB:g} | 全部严格归属 | 0 |")
        for status,n in uncertain[size,True].most_common():
            lines.append(f"| {size/MIB:g} | `{status}` | {n/MIB:.3f} |")
    windows=[tuple(tr["camps"]) for tr in doc["transitions"] if tr["camps"][0]>0 and tr["following_camp"] is not None]
    heads=" | ".join(f"{a}→{b} MiB" for a,b in windows)
    lines.extend(["","## 来源线程与发生时段","",
        "以下两表取最严格的可追踪增量：本营间新出现、最后一次提交来源严格命中、下一营仍见同址，而且两营间没有观测到再次提交、撤销或重建。每种容量分别列累计量最大的八种线程与时段组合。完整清单随 JSON 保存。","",
        "| 容量 MiB | 时段 | 原生 TID | 线程已知信息 | "+heads+" |",
        "|---:|---|---:|---|"+"---:|"*len(windows)])
    for size in SIZES:
        for (_,phase,tid),c in sorted(((k,v) for k,v in ph.items() if k[0]==size),key=lambda x:-sum(x[1].values()))[:8]:
            lines.append(f"| {size/MIB:g} | {PHASE[phase]} | {tid} | {thread_names.get(tid,'未记录名称')} | "+" | ".join(f"{c[w]/MIB:.3f}" for w in windows)+" |")
    lines.extend(["","对同一批严格留存位置，按原四席 VM CSV 的整次提交请求大小与原生线程分组。每格先列涉及的不同 QPC、线程和标志组合数量，再列实际相交并符合留存条件的页 MiB。原始请求可能覆盖更多页。每种容量展示累计八个最大组合。","",
        "| 容量 MiB | 原生 TID | 整次 VM 请求 KiB | "+" | ".join(f"{a}→{b} 次 / MiB" for a,b in windows)+" |",
        "|---:|---:|---:|"+"---:|"*len(windows)])
    for size in SIZES:
        ordered=sorted(((k,v) for k,v in form.items() if k[0]==size),key=lambda pair:-sum(pair[1].values()))
        for (_,tid,extent),cc in ordered[:8]:
            size_label=f"{extent/1024:g}" if extent is not None else "无法唯一确证"
            columns=[f"{len(unique[size,tid,extent,a,b])} / {cc[a,b]/MIB:.3f}" for a,b in windows]
            lines.append(f"| {size/MIB:g} | {tid} | {size_label} | "+" | ".join(columns)+" |")
    lines.extend(["","各类工程调用按交集组合互斥统计，同一页不会因嵌套调用重复计量。","",
        "| 容量 MiB | 提交时正在进行的已观测调用 | "+heads+" |","|---:|---|"+"---:|"*len(windows)])
    for (size,kind),c in sorted(calls.items(),key=lambda kv:(kv[0][0],-sum(kv[1].values()))):
        lines.append(f"| {size/MIB:g} | {', '.join(kind) if kind else '无'} | "+" | ".join(f"{c[w]/MIB:.3f}" for w in windows)+" |")
    lines.extend(["","作为同房参照，下列分母是同一暖局、同两次扫描之间、SDK 探针启用时 P1 的全部提交请求次数。它含其他容量和稍后释放的页，与按页分摊的字节数有不同分母。","",
        "| 营 | 全部 P1 提交请求 | 至少与一项工程调用同窗 | 同窗请求全部字节合计 MiB |","|---|---:|---:|---:|"])
    for w,c in sorted(baseline.items()):
        amount=sum(v for k,v in baseline_bytes[w].items() if k)
        lines.append(f"| {w[0]}→{w[1]} | {sum(c.values()):,} | {sum(v for k,v in c.items() if k):,} | {amount/MIB:.3f} |")
    lines+=["","即便把所有同窗提交的每一个请求字节全部计入某一个容量组，该组可由已记录同步调用同窗请求解释的严格匹配页量，上限仍为表中同窗请求的全部字节合计。真实空间交集留存量通常更小。"]
    post=doc.get("final_camp_warm_positions",{})
    lines.extend(["","## 末营 P1 回收动作与暖局来源的空间交集",""])
    if post.get("status")=="closed" and post["scope"]["verified_P1_vm"]:
        late=defaultdict(Counter)
        specific=Counter()
        for row in post["positions"]:
            a=row["first_observed_post_camp_action"]; stage=row.get("stage","无可归属动作时段")
            late[row["capacity_B"]][a,stage]+=row["bytes"]
            if a in ("decommit","release_entire_reservation") and (stage.startswith("odd_engine") or stage.startswith("lua_lua")):
                ctx=row.get("source_context",{})
                calls=tuple(ctx.get("overlapping_project_call_intervals",()))
                specific[row["capacity_B"],row["source_status"],ctx.get("phase"),calls,row.get("source_tid"),stage]+=row["bytes"]
        lines.extend(["筛选暖局两营差分中新见、之后各营持续可见且末营仍在的匿名页。下表用了同一实名 P1 采集器保存的空间关系，逐页匹配末营后首次原生撤销提交、整预约释放，以及该操作之前是否曾出现新的提交。可据此区分引擎调用内、调用后的静置期、同伴主动回收时的本席等待以及单独 Lua 回收。","",
            "| 容量 MiB | 末营后原生操作 | 时段 | 按页 MiB |","|---:|---|---|---:|"])
        for size in SIZES:
            for (event,stage),n in late[size].most_common():
                lines.append(f"| {size/MIB:g} | `{event}` | `{stage}` | {n/MIB:.3f} |")
        if specific:
            lines+=["","在引擎或 Lua 回收区间内确有明确撤销、此前未见再次提交的页，其原始暖局提交及所处工程调用如下。列出字节数最大的八组。","",
                "| 容量 MiB | 暖局来源状态 | 暖局时段 | 暖局 TID | 当时同步调用 | 末营回收时段 | MiB |","|---:|---|---|---:|---|---|---:|"]
            for (size,k,phase,methods,tid,stage),v in specific.most_common(8):
                lines.append(f"| {size/MIB:g} | `{k}` | {PHASE.get(phase,'来源未确定')} | {tid or '—'} | {', '.join(methods) or '无可见重合'} | `{stage}` | {v/MIB:.3f} |")
        else:
            lines+=["","以上暖局新见页中，引擎或 Lua 回收调用及其静置段内，没有匹配到此前未见再次提交的明确撤销或整预约释放。"]
    else:
        lines.append(f"末营 P1 专项 VM 完整性没有达到逐页归属条件，专项状态为 `{post.get('status','missing')}`。")
    lines.extend(["","每个 SDK 区间使用 P1 导出的同机 QPC 纳秒。工程调用缺少原生线程标志，因此共同落在一个时段仅能缩小候选范围。异步排队、未包装的原生工作、原有堆内页复用均可能影响对应关系。同一个原生 TID 的多次提交也可能服务不同子系统。","",
        "[逐页空间和时间复核](P1暖局提交来源.json) · [P1 原始匹配](performance/party-camp-source/matched.json) · [末营原生去向](performance/party-camp-source/final_gc.json) · [四席 VM 完整性](performance/party-soak-vm/receipt.json) · [采集及复算说明](../暖局提交来源/跨营提交观测与复算.md)",""])
    if (room/"重复开牌提交的声画对照.md").exists():
        lines+=["[520 KiB 重复提交、同卡对照与历史延音房](重复开牌提交的声画对照.md)",""]
    return "\n".join(lines)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("room",type=Path);ap.add_argument("json",type=Path);ap.add_argument("output",type=Path)
    args=ap.parse_args()
    args.output.write_text(report(args.room,args.json),encoding="utf-8")

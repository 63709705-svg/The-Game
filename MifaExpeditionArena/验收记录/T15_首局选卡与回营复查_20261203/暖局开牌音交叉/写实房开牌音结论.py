"""Render the observed native sound crossover without assigning ownership to an unnamed engine thread."""
import argparse
from collections import Counter
import json
from pathlib import Path


def render(doc):
    cases=doc["cases"];tid=doc["source_tid_selected_before_warm_comparison"]
    lines=["# 暖局开牌音与原生提交交叉实测","",
        f"房号 `{doc['run']}`，P1 进程 {doc['pid']}。第二局以后从 16 级起按预定局号和等级拆分，两组分别有 "
        f"{doc['eligible_counts'].get('normal',0)} 次即时、{doc['eligible_counts'].get('delayed',0)} 次延后。"
        f"发声、点击及未入组菜单检查发现 {len(doc['receipt_issues'])} 项差异。","",
        f"首局普通开牌预先选出的本房原生 TID 为 {tid}。粗大小筛选限于每次 520 或 524 KiB 的本席真实 VirtualAlloc 提交。"
        "近窗计数取锚点返回后 0–80 ms。即时臂两个近窗在时间上大幅重叠，延后臂的两个近窗分离。","",
        "| 预定分组 | 菜单数 | 重建到实际音效返回范围 ms | 冷局所选 TID 请求数 | 仅近重建 | 仅近声音 | 两者均近 | 两者均远 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for arm,name in (("normal","即时"),("delayed","延后")):
        selected=[r for r in cases if r["arm"]==arm]
        c=doc["selected_signature_counts_by_arm"].get(arm,{})
        delay=[r["rebuild_to_native_end_ms"] for r in selected]
        label=f"{min(delay):.2f} 至 {max(delay):.2f}" if delay else "—"
        lines.append(f"| {name} | {len(selected)} | {label} | {sum(c.values())} | {c.get('rebuild',0)} | {c.get('audio',0)} | {c.get('both',0)} | {c.get('neither',0)} |")
    delayed=doc["selected_signature_counts_by_arm"].get("delayed",{})
    audio,card=delayed.get("audio",0),delayed.get("rebuild",0);total=sum(delayed.values())
    if not doc["all_selected_menu_receipts_valid"] or not doc["complete_VM"] or tid is None:
        conclusion="发声、VM 或本房线程选择条件不完整，当前观察不足以分离声画。"
    elif not total:
        conclusion="音效时序已分离，但延后菜单中没有目标线程的同尺寸请求，当前观察不能判断请求跟随哪一项。"
    elif card==total:
        conclusion=f"延后菜单中出现的 {total} 次目标提交全部仍靠近原卡面重建，均早于延后的实际音效调用或远离其返回。单独把这次同音量播放后移，没有把这些提交一同后移。"
    elif audio==total:
        conclusion=f"延后菜单中出现的 {total} 次目标提交全部移到真实音效返回附近，均远离原卡面重建。这支持开牌音处理参与这组重复提交的时序。"
    else:
        conclusion=f"延后菜单的 {total} 次目标请求中有 {card} 次独立靠近重建、{audio} 次独立靠近实际声音。时序需要按单次动作解读。"
    lines.extend(["",conclusion,"","## 实际请求与去向","",
        "表内只列为同一线程且位于本席重建至首次点卡间的请求。严格留存指本营新增后下一营仍见同位置，期间原生记录未见再次提交、撤销或重建。最后一局没有后继营，另列其本营末新增位置。","",
        "| 局 / 级 | 分组 | 请求 KiB | 重建返回后 ms | 实际音效返回后 ms | 首点前 ms | 严格留存 KiB | 缺后继营的新页 KiB |",
        "|---|---|---:|---:|---:|---:|---:|---:|"])
    sums=Counter()
    for c in cases:
        for e in c["signature_requests"]:
            if not e["selected_by_cold"]:continue
            p=e["matching_15_8125_B_by_following_checkpoint"]
            held=p.get("same_position_without_observed_reversal",0);last=p.get("no_following_camp",0)
            sums["held"]+=held;sums["last"]+=last
            lines.append(f"| {c['cycle']} / {c['level']} | {'延后' if c['arm']=='delayed' else '即时'} | {e['extent_B']/1024:g} | {e['after_rebuild_ms']:+.2f} | {e['after_actual_audio_return_ms']:+.2f} | {e['ms_before_first_click']:.2f} | {held/1024:g} | {last/1024:g} |")
    lines+=["",f"这些实际请求在 15.8125 MiB 匿名容量组对应 {sums['held']/1048576:.3f} MiB 可验证到下一营的严格留存页，及 {sums['last']/1048576:.3f} MiB 缺后继营的末局新增位置。进程级公开事件提供时序与空间关联，不能单独给未命名引擎线程或页内的业务对象命名。","",
        "[全部菜单、实际原生播音、点击与页段](实际开牌音交叉.json) · [预先分组与校准](../暖局开牌音交叉/实房诊断说明.md)",""]
    return "\n".join(lines)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("json",type=Path);p.add_argument("output",type=Path)
    args=p.parse_args()
    doc=json.loads(args.json.read_text(encoding="utf-8"))
    body=render(doc)
    paired=args.json.with_name("同等级及同组三卡交叉.json")
    if paired.is_file():
        match=json.loads(paired.read_text(encoding="utf-8"))
        assert match["run"]==doc["run"] and match["eligible"]==len(doc["cases"])
        c=match["comparisons"]
        body+=f"\n同一等级在即时和延迟两组都实际出现的有 {len(c['same_level'])} 个等级，按完全相同卡序计有 {len(c['same_ordered_offers'])} 组三卡分别出现在两组，同时满足等级、卡序一致的有 {len(c['same_level_and_ordered_offers'])} 组。[实际等级、三卡顺序与声音时间](同等级及同组三卡交叉.json)\n"
    tail=args.json.with_name("开牌与弹幕页的末营去向.json")
    if tail.is_file():
        v=json.loads(tail.read_text(encoding="utf-8"))
        assert v["run"]==doc["run"] and v["terminal_scopes"]["verified_P1_vm"]
        audio=sum(r["bytes"] for r in v["totals"] if r["source"]!="barrage" and r["first_action"]=="no_observed_decommit_or_release")
        body+=f"\n这些请求中来源可一路对应到末营且在引擎回收、Lua 回收及静置里未见撤回的页为 {audio/1024:g} KiB。[末营精确匿名页、调用和实际操作](开牌与弹幕页的末营去向.json)\n"
    body+="\n旧单人晚潮进程记录过开牌后 532,480 B 的 MicroSE 真实扩堆及 530,432 B 的采样申请，与本房属于不同 PID。当前相同原始 Ogg 有 132,608 个双声道帧，44,100 Hz 的 16 位解码样本为 518 KiB，按整页上取整为 520 KiB。其中 131,868 帧左右声道不同，首尾没有整帧静音。转为同 PCM 的容器仍要容纳相同的采样字节，已有 Sound 句柄的公开接口提供停止和调音量。现有证据支持保存原有声道、时长和音量。 [单人晚潮实栈](../../T15-06_选卡与回营内存复测_20261129/回营内存/13_已有堆栈与分配来源/单局自然晚潮分配/自然晚潮两次选卡的实际扩堆.md) · [原音频完整解码](../../T15-06_选卡与回营内存复测_20261129/回营内存/13_已有堆栈与分配来源/单局自然晚潮分配/两份音源完整解码与声道实测.json)\n"
    args.output.write_text(body,encoding="utf-8")

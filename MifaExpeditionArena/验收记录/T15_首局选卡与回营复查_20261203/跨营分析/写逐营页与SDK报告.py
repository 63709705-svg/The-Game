"""Write the four-seat camp page and SDK report from the reconciled room evidence."""
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path


def report(data):
    seats=data["seats"]
    mib=1048576
    rows=[]
    for seat,entry in sorted(seats.items()):
        secondary=entry["additional_capacity_groups"]["33554432"]
        for index,(first,other,project) in enumerate(zip(entry["steps"],secondary["steps"],entry["project_deltas_by_cycle"],strict=True)):
            rows.append((seat,index,first,other,project))
    warm=[r for r in rows if r[1]>0]
    def number(value):
        return f"{value/mib:.2f}"
    def span(values):
        return f"{number(min(values))}–{number(max(values))}"
    def seq(values):
        return "、".join(number(v) for v in values)
    def stable_keys(keys):
        return sum(all(r[4]["handle_deltas"].get(k)==0 for k in keys) for r in warm)
    def bodyline(row):
        seat,i,a,b,d=row
        v=d["handle_deltas"]
        cols=[f"P{seat}",f"{i}→{i+1}",number(a["added_B"]),number(a["removed_B"]),
              number(b["added_B"]),number(b["removed_B"]),number(b["reappeared_after_absent_checkpoint_B"]),
              number(b["net_B"]),f'{d["lua_delta_KiB"]:+.1f}',str(v["sdk_unit_weak"]),str(v["sdk_triggers"])]
        return "| "+" | ".join(cols)+" |"
    total=len(warm)
    cold=[r for r in rows if r[1]==0]
    sums=[sum(r[2]["net_B"] for r in warm if r[0]==s) for s in sorted(seats)]
    returned=[sum(r[3]["reappeared_after_absent_checkpoint_B"] for r in warm if r[0]==s) for s in sorted(seats)]
    seen_again=sum(r[3]["reappeared_after_absent_checkpoint_B"] for r in warm)
    stable_reservation=sum(r[3]["reappeared_while_capacity_tag_present_at_intervening_checkpoints_B"] for r in warm)
    layout_steps=[]
    for seat,i,a,b,project in warm:
        values=project["handle_deltas"]
        if any(values.get(k,0) for k in ("sdk_ui","choice_panels","choice_nodes")):
            layout_steps.append(f"P{seat} 营{i}→{i+1} 的 UI {values['sdk_ui']:+d}、面板 {values['choice_panels']:+d}、节点 {values['choice_nodes']:+d}")
    lines=["# 四席连续回营的提交页与工程计数","",
      f"房号 `{data['room']}`。四席各完成 {len(seats['1']['scans'])} 次安静回营采样。以营0为首局出发前，营1为首次回营。下表的暖局从营1起算。两个容量标记均指私有虚拟地址预约区域的总容量，表内量为 4 KiB 已提交页的 MiB。","",
      "## 逐营结果","",
      f"首局冷启动后，15.8125 MiB 组各席新出现 {span([r[2]['added_B'] for r in cold])} MiB，32 MiB 组为 {span([r[3]['added_B'] for r in cold])} MiB。进入暖局后，15.8125 MiB 组在 {sum(r[2]['net_B']>0 for r in warm)}/{total} 个席位与营间组合仍上升，P1 到 P4 的累计净增依次为 {seq(sums)} MiB。经逐页核对，{sum(r[2]['removed_B']==0 for r in warm)}/{total} 个组合保留前营所有已提交位置。","",
      f"32 MiB 组在 {sum(r[3]['removed_B']>0 and r[3]['added_B']>0 for r in warm)}/{total} 个暖局组合同时出现新提交位置和消失位置。先前曾提交、曾在一营消失、之后又出现的页，按 P1 到 P4 各暖局出现次数累加为 {seq(returned)} MiB，其中四席合计 {number(stable_reservation)} / {number(seen_again)} MiB 在相同容量的区域标识连续可见期间重新出现。跨步相加可能多次统计一个位置。","",
      "| 席位 | 营 | 15.8125 新增 | 15.8125 消失 | 32 新增 | 32 消失 | 32 重现 | 32 净变 | Lua Δ KiB | SDK 弱单位 Δ | SDK 登记触发 Δ |",
      "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
      *[bodyline(r) for r in sorted(rows,key=lambda r:(r[1],r[0]))],"",
      "## 工程层核对","",
      f"{stable_keys(('sdk_ui','choice_panels','choice_nodes'))}/{total} 个暖局组合的 SDK UI 及选卡面板、节点数量均保持相同。SDK 包装器强引用总数在 {stable_keys(('sdk_strong',))}/{total} 个组合中稳定，活跃触发器及三类活跃计时器在 {stable_keys(('sdk_triggers_alive','sdk_timer_alive','sdk_ctimer_alive','sdk_ltimer_alive'))}/{total} 个组合中稳定。Lua 采样值在 {sum(r[4]['lua_delta_KiB']<0 for r in warm)}/{total} 个组合下降，弱单位引用在 {sum(r[4]['handle_deltas']['sdk_unit_weak']<0 for r in warm)}/{total} 个组合下降。登记数量包含仍能在弱表中遍历到的包装器，活跃计数按 SDK 各自的活动状态另行记录。","",
      *(["暖局 UI 或选卡缓存发生变化的记录为"+"，".join(layout_steps)+"。",""] if layout_steps else []),
      "每席依据本房绑定 PID、进程创建时间及本席营地时钟核验。页位置相同表示多个采样时刻的同一匿名区域与页偏移均处于提交状态。区域或页可能在两次采样之间被释放、重用，页内对象也可能更替。工程引用和 Lua KiB 是回营准备完毕时的单点计数，无法给页直接分配业务对象名称。","",
      "[逐营匿名页段和工程计数](逐营匿名页和工程计数.json) · [原始采样收据](performance/party-soak-camp-regions/receipt.json) · [全房回营时钟](performance/party_soak.json) · [逐页复算程序](../跨营分析/核对连续营地匿名页.py)",""]
    return "\n".join(lines)


def post_trial(data,main):
    if data["room"]!=main["room"]:raise ValueError("Post-trial room does not match normal camps")
    region=data["capacity_scan_available"]
    lines=["","## 末营主动回收与同段等待","",
        "正常长压结束后四席先等待取基线，随后奇席、偶席依次主动调用引擎公开回收接口，同段的另两席等待。最后四席分别执行 Lua 完整回收。各段进程读数取调用返回 1 秒后到就绪标记前 0.5 秒之间的中位数，差值与本席上一段比较。耗时取本席开始及返回日志标记的单调时钟差。","",
        "| 阶段 | 席位 | 本席动作 | 调用标记 ms | 私有量 MiB | 私有量 Δ MiB | Lua 调用前后 Δ KiB |",
        "|---|---|---|---:|---:|---:|---:|"]
    action={"engine":"引擎回收","lua":"Lua 回收","idle":"等待"}
    stage_names={"idle":"基线","odd":"奇席回收","even":"偶席回收","lua":"Lua 回收"}
    for i,stage in enumerate(stage_names):
        for seat,rows in sorted(data["seats"].items()):
            v=rows[i]
            if v["stage"]!=stage or not v["ok"]:raise ValueError("Unexpected post-trial sequence")
            d=f"{v['private_B_delta']/1048576:+.3f}" if i else "—"
            lines.append(f"| {stage_names[stage]} | P{seat} | {action[v['action']]} | {v['call_marker_ms']:.2f} | "
                f"{v['private_B']/1048576:.2f} | {d} | {v['lua_after_KiB']-v['lua_before_KiB']:+.1f} |")
    engine=[v for rows in data["seats"].values() for v in rows if v["action"]=="engine"]
    idle=[v for rows in data["seats"].values() for v in rows if v["action"]=="idle" and v["stage"]!="idle"]
    def span(values):
        return f"{min(values):.3f} 至 {max(values):.3f}"
    lines+=["",f"引擎回收标记耗时 {span([v['call_marker_ms'] for v in engine])} ms，同段等待耗时 {span([v['call_marker_ms'] for v in idle])} ms。主动回收席的进程私有量变化为 {span([v['private_B_delta']/1048576 for v in engine])} MiB，同段等待席为 {span([v['private_B_delta']/1048576 for v in idle])} MiB。引擎回收时 Lua 读数下降 {span([(v['lua_before_KiB']-v['lua_after_KiB'])/1024 for v in engine])} MiB。进程私有量可以同时受多个容量组和其他私有分配的变化影响。",""]
    if not region:
        lines+=["本房独立末营容量采集器首次查询目标进程权限不足，16 个动作窗口均缺容量组快照。常规五营的 20 个四席容量快照完整。引擎回收动作具体撤销了多少 15.8125 或 32 MiB 组的页，单靠本房进程读数无法判定。",""]
    else:
        lines+=["各位置与上一阶段本席扫描比较。下表分别给出两组先前提交、现已消失的位置，上阶段与本阶段都提交的位置，以及新出现的位置。","",
            "| 阶段 | 席 | 动作 | 15.8125 消失 / 仍在 / 新见 MiB | 32 消失 / 仍在 / 新见 MiB |",
            "|---|---|---|---|---|"]
        for i in range(1,4):
            for seat,rows in sorted(data["seats"].items()):
                v=rows[i];parts=[]
                for size in ("16580608","33554432"):
                    before=rows[i-1]["capacity_groups"][size];g=v["capacity_groups"][size]
                    kept,added,gone=(g[k] for k in ("persisting_position_B","newly_committed_B","no_longer_committed_B"))
                    if kept+added!=g["committed_B"] or kept+gone!=before["committed_B"]:raise ValueError("GC page reconciliation failed")
                    parts.append(" / ".join(f"{n/1048576:.3f}" for n in (gone,kept,added)))
                lines.append(f"| {stage_names[v['stage']]} | P{seat} | {action[v['action']]} | {parts[0]} | {parts[1]} |")
        lines+=[""]
    lines+=["[分席回收原始过程和计时](末营分席回收.json)",""]
    return "\n".join(lines)


def source_crosscheck(origin,stages,main):
    if origin["run"]!=main["room"] or origin["pid"]!=main["seats"]["1"]["pid"]:
        raise ValueError("Warm source report does not belong to the normal P1 client")
    post=origin["final_camp_warm_positions"]
    lines=["","## P1 暖局新增页与末营实际撤销的交叉结果",""]
    if post.get("status")!="closed" or not post["scope"]["verified_P1_vm"]:
        return "\n".join(lines+["末营单席事件没有达到同页去向的完整性条件。","",
            "[P1 逐页来源](P1暖局提交来源.md)",""])
    for r in stages["seats"]["1"]:
        markers=post["stages_ns"][r["stage"]]
        if any(abs(v-t/1e9)>1e-6 for v,t in zip((r["start_qpc"],r["return_qpc"],r["settled_qpc"]),markers,strict=True)):
            raise ValueError("P1 native source and four-seat terminal clock disagree")
    stats=defaultdict(Counter)
    for row in post["positions"]:
        c=stats[row["capacity_B"]];b=row["bytes"]
        c["all"]+=b
        status=row["first_observed_post_camp_action"]
        stage=row.get("stage","")
        if status in ("decommit","release_entire_reservation"):
            if stage.startswith("odd_engine_call"):c["engine_call"]+=b
            elif stage.startswith("odd_engine_settling"):c["engine_settling"]+=b
            elif stage.startswith("lua_lua"):c["lua"]+=b
            else:c["other"]+=b
        elif status=="no_observed_decommit_or_release":c["unwound_absent"]+=b
        else:c["other_or_recommitted"]+=b
    lines+=["P1 的暖局新增与末营动作共用同一匿名区域及地址偏移。下表范围是暖局曾新出现、之后静止采样持续可见且末营仍提交的页位置。动作阶段时钟已逐一对上四席末营记录。","",
        "| 容量 MiB | 暖局新增且末营可见 | 引擎调用内首次撤销 | 引擎静置期首次撤销 | Lua 段首次撤销 | 其他时段首次撤销 | 再提交或归属待定 | 末营未见撤销或再提交 |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for size in (16580608,33554432):
        c=stats[size]
        if sum(v for k,v in c.items() if k!="all")!=c["all"]:raise ValueError("Terminal source groups do not reconcile")
        lines.append(f"| {size/1048576:g} | "+" | ".join(f"{c[k]/1048576:.3f}" for k in (
            "all","engine_call","engine_settling","lua","other","other_or_recommitted","unwound_absent"))+" |")
    totals=defaultdict(Counter)
    for tr in origin["transitions"]:
        if tr["camps"][0]<1 or tr["following_camp"] is None:continue
        for r in tr["rows"]:
            if r["status"]=="last_observed_commit" and r["following_checkpoint"]=="same_position_without_observed_reversal":
                cols=totals[r["capacity_B"]];n=r["bytes"];cols["all"]+=n
                if r["context"]["overlapping_project_call_intervals"]:cols["in_sdk"]+=n
    lines+=["","暖局严格留存子集另外要求最后一次提交来源明确、下一营仍在且途中没见再提交或状态逆转。"+
        "，".join(f"{size/1048576:g} MiB 组有 {totals[size]['in_sdk']/1048576:.3f} / {totals[size]['all']/1048576:.3f} MiB 在已计时工程调用中提交" for size in (16580608,33554432))+
        "。同一时钟可以把较大的提交缩小到线程、请求大小、游戏时段及工程调用的时间交集；当前工程区间未记录原生调用线程与业务对象，时间交集本身不足以指定可修复的调用。","",
        "[P1 暖局提交、时段及末营逐页去向](P1暖局提交来源.md)",""]
    return "\n".join(lines)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("json",type=Path)
    ap.add_argument("output",type=Path)
    args=ap.parse_args()
    data=json.loads(args.json.read_text(encoding="utf-8"))
    result=report(data)
    end=args.json.parent/"末营分席回收.json"
    if end.exists():
        terminal=json.loads(end.read_text(encoding="utf-8"))
        result+=post_trial(terminal,data)
        src=args.json.parent/"P1暖局提交来源.json"
        if src.exists():
            result+=source_crosscheck(json.loads(src.read_text(encoding="utf-8")),terminal,data)
    args.output.write_text(result,encoding="utf-8")

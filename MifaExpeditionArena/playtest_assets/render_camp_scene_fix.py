"""Render the final paired scene change from archived, validated measurements."""
import json
from pathlib import Path

from archive_camp_scene_fix import MIB


def render(folder):
    def read(name):
        return json.loads((folder/name).read_text(encoding="utf-8-sig"))

    comparison, evidence = read("四组同条件对照.json"), read("预放单位前后复核.json")
    labels = list(comparison["totals"])
    rows = {(r["label"],r["cycle"]):r for r in comparison["measurements"]}
    before, after = evidence["before"], evidence["after"]
    episodes = [(before,labels[-2]),(after,labels[-1])]
    def fmt_step(step):
        return f"{step['private_change_B']/MIB:+.3f} MiB" if step else "缺少连续同阶段读数"
    def region_delta(group,a,b):
        return next((r for r in group["camp_regions"]["intervals"]+group["camp_regions"]["segments"]
                     if r["from"]==a and r["to"]==b), {})
    def change(label,a,b,key="private"):
        return rows[label,b][key+"_MiB"] - rows[label,a][key+"_MiB"]
    old_window = fmt_step(before["fifth_field"]["largest_nearby_step"])
    new_window = fmt_step(after["fifth_field"]["largest_nearby_step"])
    latest = labels[-1]
    result = comparison["totals"][latest]
    settings = after["combat"]["placement_receipts"][0]
    lines = ["# 预放单位修正后的同进程十局", "",
             f"第5局原先发生大幅跳升的第7290至7360拍，修正前后测到的最大相邻进程私有字节增量分别为 **{old_window}** 和 **{new_window}**。"
             f"第6至第10次回营的私有字节净变化为 **{change(labels[-2],6,10):+.3f} → {change(latest,6,10):+.3f} MiB**。",
             "", f"现场回读预放编号{settings['placement']}、原生编号{settings['native']}、模板{settings['template']}、P{settings['owner']}，"
             f"禁止普攻状态从{settings['was_banned']}变为{settings['attack_banned']}。玩家英雄继续自动施放术式、造成伤害、拾取经验和自然结算。"
             f"十局取得{result['wins']}胜{10-result['wins']}负，通过{result['cases']}项检查，最终到账{result['final_balance']}铸辉币。"
             f"原生客户端 PID {result['pid']}，主管在结束后核实剩余0。",
             "", "四组各用一个独立的单人正式镜头客户端，以1倍速完成十局。游戏内均设定并回读随机种子150628。"
             "营地专项保持原选卡入口和未预建卡面的条件，普通随机四席房未指定数值种子。每次结算、回营、重载后清理 Lua 垃圾并静置10秒，"
             "取末4秒内普通 Windows 计数的中位数。区域表在营地前2秒单独采样。"
             "第四组首次尝试在第4局遇到原生槽2的500键容量上限，使用Y3原生API备份、实证恢复并回收本次两份临时测试档后，"
             "从新的第1局重新取满十局。见[中断原件](首轮中断_槽2容量/中断记录.md)与[可逆恢复回执](存档容量修复/测试存档容量与恢复回执.md)。",
             "", "## 第5局及末四次回营", "", "| 窗口 / 指标 | 修正前 | 修正后 |", "|---|---:|---:|"]
    for name, a,b,key in (("第4→5次营地私有字节",4,5,"private"),("第4→5次营地工作集",4,5,"working_set"),
                         ("第6→10次营地私有字节",6,10,"private"),("第6→10次营地工作集",6,10,"working_set")):
        lines.append(f"| {name} | "+" | ".join(f"{change(label,a,b,key):+.3f} MiB" for _,label in episodes)+" |")
    for name,pick in (("第5局整段野外最大正步长","largest_field_step"),("第7290至7360拍最大正步长","largest_nearby_step")):
        values=[]
        for arm,_ in episodes:
            step=arm["fifth_field"][pick]
            values.append(f"{fmt_step(step)}（约{step['interpolated_tick_start']:.0f}–{step['interpolated_tick_end']:.0f}拍）" if step else "缺样本")
        lines.append(f"| {name} | "+" | ".join(values)+" |")
    measures=(("玩家在西北单位1000厘米内的位置采样","hero_position_samples_within_1000_cm"),
              ("同范围内的普通怪死亡位置","ordinary_death_positions_within_1000_cm"),
              ("第5局原生来源为0且无脚本命中的死亡","native_source_zero_no_hit_deaths"),
              ("第5局玩家施法 / 拾取经验","hero_casts"))
    for title,key in measures:
        values=[]
        for arm,_ in episodes:
            c=arm["combat"]["rounds"]["5"]; value=str(c.get(key,0))
            if key=="hero_casts": value+=f" / {c.get('picked_xp',0)}"
            values.append(value)
        lines.append(f"| {title} | "+" | ".join(values)+" |")
    lines.extend(["", "游戏拍范围按同一客户端的 QPC 与原生日志插值。分段最大值排除了跨阶段和缺少相邻时间标记的样本。"
                  "两次运行真实遭遇、走位和选卡可有差异。原始阶跃及独立近景对照见 [前一组十局](../08_宿主修正后同条件十局/三组十局回营.md) 和 "
                  "[预放单位五组实机](../10_西北预放单位原生普攻/西北预放单位普攻对照.md)。",
                  "", "## 第5局和暖态的私有区域", "",
                  "匿名地址仅在每个进程内部有意义。两次运行按营地、容量和提交历程对照。以下数值是主窗前段的 MEM_PRIVATE 已提交量。", "",
                  "| 取样与区域 | 修正前 | 修正后 |","|---|---:|---:|"])
    for name,a,b in (("第4→5营",4,5),("第6→10营",6,10)):
        for description,key in (("私有区域净增", "change_in_private_commit_B"),("原有基址净增","same_base_commit_change_B"),
                                ("新增基址已提交","new_base_commit_B"),("消失基址已提交","gone_base_commit_B")):
            values=[]
            for arm,_ in episodes:
                stat=region_delta(arm,a,b)
                values.append(f"{stat[key]/MIB:+.3f} MiB" if key in stat else "缺少有效快照")
            lines.append(f"| {name}{description} | "+" | ".join(values)+" |")
    for description,key in (("第5营最大新增区域的提交量","cycle_5_largest_new_bases"),
                            ("第7营新见、容量不变且连续四营增交的最大区域","late_new_constant_capacity_monotonic_commit")):
        values=[]
        for arm,_ in episodes:
            shapes=arm["region_shapes"]
            matches=shapes.get(key)
            if matches is None:
                values.append("缺少有效快照")
            elif not matches:
                values.append("无相符区域")
            else:
                selected=matches[0]
                if key.startswith("cycle"):
                    values.append(f"{selected['series'][0]['committed_B']/MIB:.3f} MiB")
                else:
                    changes=" / ".join(f"{r['committed_B']/MIB:.3f}" for r in selected["series"])
                    values.append(f"容量{selected['region_capacity_B']/MIB:.3f} MiB，提交{changes} MiB")
        lines.append(f"| {description} | "+" | ".join(values)+" |")
    shapes=after["region_shapes"]
    if "old_fifth_region_size_B" in shapes:
        lines.extend(["", f"修正前第5营新见一块完全提交的 {shapes['old_fifth_region_size_B']/MIB:.3f} MiB 区域。"
                      f"修正后第4至第5营新见且字节数完全相同、无剩余预约的区域有 {len(shapes['fifth_matching_full_commit_new_bases'])} 块。"
                      "这些比较不提供不同进程之间的分配身份。"])
    lines.extend(["", "## 四组营地读数", "", "每格为进程私有字节 / 工作集，单位为 MiB。", "",
                  "| 营地 | "+" | ".join(labels)+" |","|---|---:|---:|---:|---:|"])
    for i in range(11):
        values=[f"{rows[label,i]['private_MiB']:.3f} / {rows[label,i]['working_set_MiB']:.3f}" for label in labels]
        lines.append("| "+(f"第{i}次回营" if i else "初始营地")+" | "+" | ".join(values)+" |")
    for a,b in ((1,10),(6,10),(6,7),(7,8),(8,9),(9,10)):
        lines.append(f"| 第{a}→{b}次变化 | "+" | ".join(f"{change(label,a,b):+.3f} / {change(label,a,b,'working_set'):+.3f}" for label in labels)+" |")
    lines.extend(["","## 两个版本的实际战斗","","各格均按修正前 / 修正后列出。普通怪新建、复用和所有营地样本数详见逐局 CSV。","",
                  "| 局 | 普通怪生成 | 普通怪死亡 | 玩家造成伤害次数¹ | 拾取经验值 | 胜负 | 到账余额 |",
                  "|---:|---:|---:|---:|---:|---|---:|"])
    for i in range(1,11):
        values=[]
        for key in ("ordinary_spawns","ordinary_deaths","hero_damage_events","picked_xp","outcome","balance"):
            pair=[]
            for arm,label in episodes:
                if key in ("hero_damage_events","picked_xp"): value=arm["combat"]["rounds"][str(i)].get(key,0)
                else: value=rows[label,i][key]
                pair.append({"win":"胜","loss":"负"}.get(value,value))
            values.append(" / ".join(map(str,pair)))
        lines.append(f"| {i} | "+" | ".join(values)+" |")
    lines.extend(["","¹统计原生日志中玩家编号1作为伤害来源、目标实际扣血的次数。术式施放、唯一伤害和结算存档分别从原生日志复核。"
                  "十局波次、胜负及到账均以各自原生结算为准。","",
                  "[四组逐局实测](四组逐局实测.csv) · [十局终版玩法复核](十局复核.json) · [区域、施法和结算原始复算](预放单位前后复核.json) · "
                  "[两房玩法首次差异](修正前后玩法分叉.json) · [十笔原生存档与逐局回读](十笔原生交易核验.json) · [进程原件校验](原件SHA256.json) · [退出回执](cleanup.json)。"])
    (folder/"终版十局与第五局阶跃.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__=="__main__":
    import sys
    render(Path(sys.argv[1]))

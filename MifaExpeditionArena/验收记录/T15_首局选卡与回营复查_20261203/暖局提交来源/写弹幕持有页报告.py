"""Render per-group verified page amounts for an archived completed expedition."""
from pathlib import Path
import json
import sys
from collections import Counter


def render(v):
    rows=v['barrage_matched_positions']
    strong=sum(r['stable_B'] for r in rows)
    keys={(r['qpc'],r['tid']) for r in rows}
    all_warm=sum(r['stable_B'] for r in v['warm_stable_B_by_thread_phase'])
    chosen=v['cold_selected_tid']
    subset=sum(r['stable_B'] for r in v['warm_stable_B_by_thread_phase'] if r['tid']==chosen)
    scope=(f"首局纯弹幕后 7–32 ms 的实际请求独立选定 TID {chosen}，该线程合计 {subset/1048576:.3f} MiB。"
           if chosen is not None else "首局纯弹幕后未能选定唯一 TID，下文纳入 P1 全部线程。")
    lines=['# 弹幕预警与后继回营的新增页','',
        f"房号 `{v['room']}`，P1 的 PID 为 {v['pid']}。第二、三局新增且严格匹配原生提交、下一营仍在同一位置且无再次操作的 15.8125 MiB 容量组共有 {all_warm/1048576:.3f} MiB。"+scope, '',
        f"其中 {len(keys)} 笔 24 KiB 请求在下列预警后命中，共 {strong/1048576:.3f} MiB。这些页的位置、成批时标和新提交操作可逐项复算。", '',
        '| 局 | 弹幕组 | 拍 | 本席最后一条预警后 ms | 命中请求数 | 后继营稳定 KiB |',
        '|---:|---:|---:|---:|---:|---:|']
    for g in v['groups']:
        lines.append(f"| {g['round']} | {g['group']} | {g['tick']} | {g['min_ms']:.2f}–{g['max_ms']:.2f} | {g['distinct_commits']} | {g['stable_B']/1024:g} |")
    outside=v['other_24k_positions']
    lines.extend(['',f"按同一线程范围，另有 {len({(r['qpc'],r['tid']) for r in outside})} 笔 24 KiB 请求产生的 {sum(r['stable_B'] for r in outside)/1024:g} KiB 严格留存页在上述预警窗以外。分组同时安排箭头、边线、音效与首领动作。历史 C 的同页真实扩堆栈给出 Cocos UI 呈现路径，当前房自身保留了该房的原生 TID、请求、页和预警时序。", '',
        '## 结算阶段及其他提交',''])
    sett=v['settlement_positions']
    for round_n in sorted({z['round'] for z in sett}):
        z=[r for r in sett if r['round']==round_n]
        after=[r for r in z if r['ms_after_result'] is not None and 0<=r['ms_after_result']<=400]
        late='' if not after else f" 其中 {len({r['qpc'] for r in after})} 笔位于实际 NATURAL_RESULT 后 {min(r['ms_after_result'] for r in after):.1f} 至 {max(r['ms_after_result'] for r in after):.1f} ms。"
        lines.append(f"第 {round_n} 局从结算开始至回营，所选线程产生 {sum(r['stable_B'] for r in z)/1024:g} KiB 跨后继营持有页。"+late)
        lines.append('')
    phases=Counter()
    for row in v['warm_stable_B_by_thread_phase']:
        phases[row['phase']]+=row['stable_B']
    phases_cn={'field':'野外','boss':'首领','selection':'P1 选卡','settlement_to_camp':'结算至营地','camp':'营地',
               'team_selection_without_P1':'同伴选卡','departure_or_outside_phase_marks':'出营或时标外'}
    lines+=['按实际发生阶段，两个暖局的全部严格留存页分布如下。','',
        '| 阶段 | 全部 P1 线程 MiB |','|---|---:|']
    for k,b in phases.most_common():
        lines.append(f"| {phases_cn.get(k,k)} | {b/1048576:.3f} |")
    lines+=['','这些原生页记录不能定位页内对象的寿命。野外、结算和未命中预警的容量另行计量，单一首领窗口无法说明其余来源。','',
        '[同房逐笔页段、线程、时标](弹幕预警与结算留存页.json) · [C 房逐笔真实扩堆栈](../暖局提交来源/实名栈与暖页证据边界.md) · [本房全量页来源](P1暖局提交来源.md)','']
    return '\n'.join(lines)


if __name__=='__main__':
    src,out=map(Path,sys.argv[1:])
    out.write_text(render(json.loads(src.read_text(encoding='utf-8'))),encoding='utf-8')


"""Compare the original and narrowed native request/Commit/lifetime receipts after both rooms end."""
from pathlib import Path
import json
import sys

load=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))


def compare(rooms):
    arms=[]
    for room in rooms:
        measured=load(room/'回营控件申请顺序与寿命.json')
        totals=load(room/'同次合成各尺寸扩堆与下一营页.json')
        all_tids=load(room/'短堆窗所有线程的跨营提交.json')
        assert measured['room']==totals['room']==all_tids['room']==room.name and measured['source_order_exact']
        rows={r['field']:r for r in measured['matched_allocations']}
        arms.append((room,measured,totals,all_tids,rows))
    k,l=arms
    assert list(k[4])==list(l[4]) and len(k[4])==len(l[4])
    changed={n for n in k[4] if k[4][n]['bytes']!=l[4][n]['bytes']}
    verdict='、'.join(n for n in k[4] if n in changed) or '无'
    out=['# 四人第三次回营的合成请求与下一营页','',
         f"两房均为正常四席、1920×1080、无角色选择的单席准备页。按不随改动变化的面板至密度文字五笔原始请求，分别找到各自唯一的 P1 合成线程。两间房都按顺序吻合 {len(k[4])} 个控件。实测改变的请求为 {verdict}。",'',
         '| 控件 | K 布局宽×取整高 | L 布局宽×取整高 | K / L 申请 B | 差值 B | K / L HeapFree 前寿命 ms |',
         '|---|---|---|---:|---:|---:|']
    for field in ('heading','first','second','third','status','start'):
        a,b=k[4][field],l[4][field]
        out.append(f"| {field} | {a['width']}×{a['floor_height']} | {b['width']}×{b['floor_height']} | {a['bytes']:,} / {b['bytes']:,} | {b['bytes']-a['bytes']:+,} | {a['lifetime_ms']} / {b['lifetime_ms']} |")
    out+=['','| P1 / 第三次回营 | K | L |','|---|---:|---:|']
    for label,key in [('22 个主序列请求字节','ordered_draw_request_B'),('合成线程后 250 ms 全部私有直接提交字节','compositor_all_post_direct_commit_B'),
                      ('紧随扩堆、与新页有交叠且栈和 VM 唯一的主序列请求次数','source_draws_with_positive_overlap_and_unique_stack_and_VM'),
                      ('这些请求对应的直接提交字节','source_draw_direct_extent_B'),
                      ('其中能连续跟至下一营的字节','source_draw_strict_next_camp_B'),
                      ('请求实际与新页交叠的字节','source_draw_requested_ranges_intersection_with_new_extents_B')]:
        out.append(f"| {label} | {k[2][key]:,} | {l[2][key]:,} |")
    counts=[]
    for i,(room,measured,totals,all_tids,rows) in enumerate(arms):
        letter='KL'[i]
        allocs=[f"{r['ordered_control'] or '另一个请求'} {r['extent_B']//1024} KiB" for r in totals['post_250ms_heap_extends']]
        if allocs:counts.append(f"{letter} 为 "+'、'.join(allocs))
        else:counts.append(f"{letter} 没有观察到合成线程扩堆")
    out+=['','给出的下一营字节逐页要求空间、线程、提交时间和后续未撤销均吻合。它们只覆盖两个选定容量组。请求字节是对象大小，直接提交表示系统为堆增加的页，释放后整段仍可供后续申请复用。'+'。'.join(counts)+'。','',
          '四人长压该配置下第一行是锋研数据，第二行是珠猎状态，第三行是封像条件。仅角色选择版的第一行为空。本对照只量无角色分支，实际功能截面需另看角色和账户专项。','',
          f"[K 逐笔原始申请与释放](../{k[0].name}/回营控件申请顺序与寿命.json) · [L 逐笔原始申请与释放](../{l[0].name}/回营控件申请顺序与寿命.json) · [K 各尺寸扩堆与次营](../{k[0].name}/同次合成各尺寸扩堆与下一营页.json) · [L 各尺寸扩堆与次营](../{l[0].name}/同次合成各尺寸扩堆与下一营页.json)",'',
          f"[K 全部线程与跨营页](../{k[0].name}/短堆窗所有线程的跨营提交.json) · [L 全部线程与跨营页](../{l[0].name}/短堆窗所有线程的跨营提交.json)"]
    return '\n'.join(out)+'\n'


if __name__=='__main__':
    rooms=[Path(a) for a in sys.argv[1:]]
    out=Path(__file__).with_name('KL两房合成请求与次营页.md')
    out.write_text(compare(rooms),encoding='utf8')

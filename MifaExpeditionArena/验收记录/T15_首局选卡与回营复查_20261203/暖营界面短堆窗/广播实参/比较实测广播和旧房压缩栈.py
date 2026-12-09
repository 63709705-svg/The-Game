"""Compare the prior K expansion path with this room's measured send intervals without applying new labels to old packets."""
from collections import Counter, defaultdict
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
BASE=HERE.parent.parent
K=BASE/'945eeafd288c4ea194c3a1e6347ccff3'
load=lambda path:json.loads(path.read_text(encoding='utf-8-sig'))


def suffix(stack,lo,hi):
    frames=[s for s in stack if s.startswith('Game_x64h.exe+')]
    for i,frame in enumerate(frames):
        pc=int(frame.split('+')[1],16)-1
        if lo<=pc<hi:return frames[i+1:]
    return []


def compare(room):
    result=load(room/'真实广播与有名压缩栈.json')
    ks=load(K/'短堆窗所有线程的跨营提交.json')
    current=result['all_native_allocations_and_expansions']
    assert ks['engine_sha256']==current['same_engine_sha256']==result['engine_sha256']
    lo,hi=map(lambda v:int(v,16),current['registered_compress_unwind_range_rva'])
    old=[]
    for row in ks['strict_rows']:
        if row.get('first_same_heap_request_B')!=65536 or row.get('stack_coverage')!='exact':continue
        s=suffix(row['stack'],lo,hi)
        if not s:continue
        old.append((row,s))
    assert len(old)==3 and len({tuple(s) for _,s in old})==1
    prior=old[0][1]
    bounds={}
    for folder in (K,BASE/'41221381f1a2427881b1641e54fcbbf6'):
        trace=load(folder/'短堆窗所有线程的跨营提交.json')
        tids={g['tid'] for g in trace['repeatable_allocation_groups']}
        hits=defaultdict(int)
        totals=Counter()
        for tr in load(folder/'P1暖局提交来源.json')['transitions']:
            if tr['camps'][0] not in (1,2):continue
            for row in tr['rows']:
                if row.get('tid') in tids and row.get('primary_vm_request_extent_B')==69632 and row['status']=='last_observed_commit' and row['following_checkpoint']=='same_position_without_observed_reversal':
                    hits[row['tid'],row['commit_qpc']]+=row['bytes']
                    totals[row['context']['phase']]+=row['bytes']
        bounds[folder.name]=dict(TIDs_with_short_window_allocation_family=sorted(tids),same_size_same_thread_strict_commit_count=len(hits),
            same_size_same_thread_strict_bytes_by_game_phase=dict(totals),sum_B=sum(hits.values()))
    calls={r['index']:r for r in result['all_broadcasts']}
    detail=[]
    for obj in current['all_uniquely_named_compress_alloc_and_expand']:
        if obj['op']!=33 or obj['bytes']!=65536:continue
        s=suffix(current['named_game_stacks_by_hash'][obj['game_stack_sha256']],lo,hi)
        common=0
        for a,b in zip(s,prior):
            if a!=b:break
            common+=1
        detail.append(dict(qpc=obj['q'],tid=obj['tid'],call_index=obj['call_index'],tag=calls[obj['call_index']]['tag'] if obj['call_index'] else None,
            exact_full_engine_suffix=s==prior,common_innermost_caller_prefix=common,
            recorded_current_caller_frames=len(s),recorded_K_caller_frames=len(prior)))
    verdict=load(room/'performance/single-round-verified.json')
    out=dict(room=room.name,K_room=K.name,engine_sha256=result['engine_sha256'],K_same_caller_chain_length=len(prior),
             native_case_count_by_seat=[len(verdict['seats'][str(i)]['native_cases']) for i in range(1,5)],
             K_independently_signed_strict_next_camp_B=sum(r['strict_next_camp_B'] for r,_ in old),
             K_observed_lifetimes_ms=[r['first_request_lifetime_ms'] for r,_ in old],
             K_project_timestamps=ks['native_probe_timestamps'],new_room_known_64KiB_calls=detail,
             full_warm_room_68KiB_size_and_TID_upper_bounds=bounds,
             new_room_has_later_camp_for_retention_measurement=False,K_has_direct_broadcast_boundaries=False)
    return out


def report(compare,measured):
    calls=measured['all_broadcasts']
    groups=measured['all_allocation_groups']
    info=measured['all_native_allocations_and_expansions']
    objects=info['all_uniquely_named_compress_alloc_and_expand']
    hdr=measured['ETW_header']
    hz=hdr['qpc_frequency_hz']
    totals=info['all_P1_alloc_expand_by_call']
    start,end=measured['heap_span_qpc']
    cap=lambda n:n/1024
    zero=measured['coverage']['markers']['prepare']
    same=sum(r['exact_full_engine_suffix'] for r in compare['new_room_known_64KiB_calls'])
    inside=sum(1 for o in objects if o['op']==33 and o['call_index'])
    outside=sum(1 for o in objects if o['op']==33 and not o['call_index'])
    summary=['# 首局回营的实际广播和原生压缩申请','',
        f"四个新进程正常打完一局，P1–P4 各通过 {'、'.join(map(str,compare['native_case_count_by_seat']))} 项检查，完成结算、返回营地和账户到账，并以 0 退出。受监管的 P1 进程是 {measured['owner']}，Windows 堆原始可用时段为新营前 {(zero-start/hz)*1000:.1f} ms 到新营后 {(end/hz-zero)*1000:.1f} ms。堆事件和日志缓冲丢失均为 0。P1 在确认结算至回营核验结束之间实际广播 {len(calls)} 次。",'',
        '| 消息序号 / 标签 | 载荷 B | 进入至返回 ms | 堆窗完整覆盖 | 同窗具名 compress 申请 / 扩堆 | 完全包含的四块 64 KiB 组 | 原生堆线程 |',
        '|---|---:|---:|---|---:|---:|---|']
    for r in calls:
        rec=totals.get(str(r['index']),{})
        visible=[g for g in groups if g['fully_covered_by_call']==[r['index']]]
        ts=sorted({o['tid'] for o in objects if o['call_index']==r['index']})
        counts=f"{rec.get('alloc_unique_compress_stack',0)} / {rec.get('expand_unique_compress_stack',0)}" if r['within_observed_heap_interval'] else '未覆盖'
        summary.append(f"| {r['index']} / {r['tag']} | {r['payload_B']} | {r['duration_ms']:.4f} | {'是' if r['within_observed_heap_interval'] else '否'} | "
            f"{counts} | {len(visible) if r['within_observed_heap_interval'] else '—'} | {', '.join(map(str,ts)) or '—'} |")
    for r in calls:
        if r['end_q']<start:
            summary+=['',f"第 {r['index']} 次 {r['tag']} 在堆采样开始前 {(start-r['end_q'])*1000/hz:.3f} ms 已返回，该笔只能验证标签、载荷和耗时。"]
    allocs=sum(v.get('alloc_events',0) for v in totals.values())
    unique=sum(v.get('alloc_unique_stack',0) for v in totals.values())
    all_exp=sum(v.get('expand_events',0) for v in totals.values())
    unique_exp=sum(v.get('expand_unique_stack',0) for v in totals.values())
    summary+=['',f"全部 P1 原生 HeapAlloc 中有 {unique:,}/{allocs:,} 笔具有唯一栈，HeapExpand 为 {unique_exp}/{all_exp} 笔。在有唯一栈并经过已登记 compress 函数的所有 HeapAlloc 中，{inside} 笔落在实际广播的进入和返回之间，{outside} 笔位于这些区间之外。逐笔文件还列出每窗全部 HeapAlloc 和 HeapExpand、无栈或歧义数及原生 TID。Lua 时钟没有单独提供调用者的操作系统线程号，表中线程号属于 Windows 堆事件。",'']
    for i,g in enumerate(groups,1):
        g_objs=[o for o in objects if o['op']==33 and o['tid']==g['tid'] and g['start_q']<=o['q']<=g['end_q'] and o['bytes']==65536]
        life=[o.get('lifetime_ms') for o in g_objs if o.get('ended_by')=='HeapFree']
        c=g['fully_covered_by_call']
        label='第 '+str(c[0])+' 次广播' if c else '未落入单一广播完整区间'
        summary.append(f"- 第 {i} 组位于新营 {(g['start_q']/hz-zero)*1000:+.3f} ms，{label}。四个 65536 B 申请中有 {len(g_objs)} 个以实际栈命名为 compress，"
            f"{len(life)} 个追到同堆同地址的 HeapFree"+(f"，寿命 {min(life):.4f}–{max(life):.4f} ms。" if life else '。'))
    summaries=[]
    for r in calls:
        detail=[v for v in compare['new_room_known_64KiB_calls'] if v['call_index']==r['index']]
        if detail:
            exact=sum(v['exact_full_engine_suffix'] for v in detail)
            prefixes=sorted({v['common_innermost_caller_prefix'] for v in detail})
            summaries.append(f"第 {r['index']} 次 {r['tag']} 有 {exact}/{len(detail)} 笔全栈相同，连续相同的内部父帧数为 {'、'.join(map(str,prefixes))}")
    bounds=compare['full_warm_room_68KiB_size_and_TID_upper_bounds']
    size_ranges=[]
    for name,folder in [('K',K.name),('L','41221381f1a2427881b1641e54fcbbf6')]:
        scope=bounds[folder]
        by_phase=scope['same_size_same_thread_strict_bytes_by_game_phase']
        size_ranges.append(f"{name} 共 {scope['same_size_same_thread_strict_commit_count']} 笔、{scope['sum_B']//1024} KiB，其中外场 {by_phase.get('field',0)//1024} KiB，结算回营 {by_phase.get('settlement_to_camp',0)//1024} KiB")
    summary+=['',f"K 房第三次回营另有 3 笔 68 KiB 扩堆，共 {cap(compare['K_independently_signed_strict_next_camp_B']):.0f} KiB 的页留至下一营。三笔均为已登记 compress，其首块 65536 B 的寿命分别为 "+'、'.join(map(str,compare['K_observed_lifetimes_ms']))+
        f" ms。取压缩注册函数之后的原生引擎调用帧顺序，本次有 {same} 个 65536 B 请求和 K 房所记的全部 {compare['K_same_caller_chain_length']} 个后续帧完全相同。部分相同的前缀亦逐笔另列。",'',
        '。'.join(summaries)+'。','',
        '按各房独立出现该申请组的 P1 原生线程，另将两段有后继营地的暖局 68 KiB 提交逐页重算。'+'。'.join(size_ranges)+'。这是范围上限，外场部分缺少对应堆栈来确定来源。','',
        'K 房只记录到验收探针文字时标，两次邻近分配发生在探针文字后 0.138、0.227 ms。此次单局有真实标签、载荷大小和前后时标，可以归属该房的实际消息。K 缺少同样的广播边界，包级归属仍以该房已有信息为限。此次单局在第一营返回后收场，尚无后继营地可直接衡量这些页的跨营寿命。','',
        '[全量标签、堆事件覆盖和具名申请](真实广播与有名压缩栈.json) · [与 K 的逐栈对照](实际广播与K房压缩栈对比.json) · [原始 ETL](performance/solo-heap.etl) · [原生日志](lua_player01_test_account1.log) · [四席逐项收场](performance/single-round-verified.json) · [封存文件指纹](原件指纹.json)']
    return '\n'.join(summary)+'\n'


if __name__=='__main__':
    room=Path(sys.argv[1])
    d=compare(room)
    (room/'实际广播与K房压缩栈对比.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    (room/'广播实参与压缩分配回放.md').write_text(report(d,load(room/'真实广播与有名压缩栈.json')),encoding='utf8')

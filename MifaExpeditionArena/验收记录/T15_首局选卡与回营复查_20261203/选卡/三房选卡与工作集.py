"""Summarize the J/K/L process counters only for actually accepted first-round offers."""
from collections import Counter
import json
from pathlib import Path

ROOMS={'J':'79f0af8cec194bdfa8c86f373baadc0c','K':'945eeafd288c4ea194c3a1e6347ccff3',
       'L':'41221381f1a2427881b1641e54fcbbf6'}
ROOT=Path(__file__).resolve().parents[1]
MIB=1<<20


def read(path):
    return json.loads(path.read_text('utf8'))


def show(value,digits=4):
    return '—' if value is None else f'{value:.{digits}f}'


def report():
    md=['# 三次四人长压的首局选卡、工作集与回调','',
        '| 房 | 本席实选窗 / 至少两读窗 | 窗内工作集下降 ≥100 MiB | 完整慢帧 / 总间隔 | 首局最大 ms | 暖局完整慢帧 / 总间隔 | 暖局最大 ms |',
        '|---|---:|---:|---:|---:|---:|---:|']
    details=[];bands=[]
    for tag,rid in ROOMS.items():
        room=ROOT/rid
        metrics=read(room/'真实选卡工作集硬缺页与20Hz回调.json')
        native=read(room/'选卡长帧取栈与内存原生对时.json')
        offers=read(room/'逐局逐席原生帧时.json')
        assert rid==metrics['room']==native['run']==offers['room'] and native['vm_complete']
        rows=[[w for cycle in offers['cycles'] if (cycle['cycle']==1)==cold
               for w in cycle['local_windows'] if not w['diagnostic_overlap']] for cold in (True,False)]
        def totals(windows):
            return sum(len(w['inside_over_150']) for w in windows),sum(w['frames'] for w in windows),max(w['max_ms'] for w in windows if w['frames'])
        cold,warm=map(totals,rows)
        assert len(rows[0])==metrics['eligible_first_windows'] and cold[0]==len(metrics['slow_frames'])
        md.append(f"| [{tag}](../{rid}/真实选卡的进程与20Hz回调.md) | {len(rows[0])} / {metrics['windows_with_two_interior_memory_reads']} | "
                  f"{len(metrics['working_set_drop_at_least_100MiB'])} | {cold[0]} / {cold[1]:,} | {cold[2]:.4f} | {warm[0]} / {warm[1]:,} | {warm[2]:.4f} |")
        menus={(v['seat'],v['tick'],v['batch']):v for v in native['all_menus'] if v['round']==1}
        for f in metrics['slow_frames']:
            own=f['by_seat'][f['seat']]
            m,h,c=own['working_set_private_and_all_faults'],own['hard_faults'],own['game_callback']
            wdelta=m.get('inside_delta',{}).get('working_set_B')
            hdelta=h.get('inside_delta',{}).get('hard_faults')
            peak=menus[f['seat'],f['tick'],f['batch']]
            start,end=f['physical_qpc']
            hits=[v for v in native['unique_frames'].values() if v['seat']==f['seat'] and abs(v['start']-start)<1e-6 and abs(v['end']-end)<1e-6]
            assert len(hits)==1 and hits[0]['frame_fully_before_touch'] and own['fully_in_own_offer']
            peers=' / '.join(f"P{s} {n}" for s,n in sorted(hits[0]['peers'].items()))
            compare_file=('G与J' if tag=='J' else 'J与K' if tag=='K' else 'K与L')+'同卡真实窗口.json'
            comparison=read(room/compare_file)
            inside_reads=[v for v in comparison['double_sampled_clear'][tag] if v['seat']==f['seat'] and
                          abs(v['frame_start']-start)<1e-6 and abs(v['frame_end']-end)<1e-6 and v['fully_before_touch']]
            counts=Counter(v['requested_B'] for v in inside_reads)
            nearby=Counter()
            for v in peak['reserves_ge_1MiB_in_own_window']:
                for mb in (4,8):
                    if mb*MIB<=v['requested_B']<=mb*MIB+131072 and start<=v['qpc']<=end:
                        nearby[mb]+=1
            title=f'{tag} P{f["seat"]} {f["batch"]} · {f["picked"]}'
            details.append(f"| {title} | {f['duration_ms']:.4f} | {show(wdelta/MIB if wdelta is not None else None,3)} / "
                  f"{show(m['outer_delta']['working_set_B']/MIB,3)} | {hdelta if hdelta is not None else '—'} / {h['outer_delta']['hard_faults']} | "
                  f"{h['outer_full_span_ms']:.2f} | {c['ms']['game_body']:.4f} / {c['ms']['before_entry']:.4f} | {c['unknown_ms']:.4f} |")
            bands.append(f"| {title} | {peers} | {nearby[4]} / {nearby[8]} | "
                         +('、'.join(f'{size/MIB:g} MiB × {n}' for size,n in sorted(counts.items())) or '未取得')+' |')
    md.extend(['','## 慢帧所在客户端','',
        '| 本席已选奖励 | 帧长 ms | 工作集内窗 / 包围帧 MiB | 硬缺页内窗 / 包围帧 | 硬缺页包围跨度 ms | 20 Hz 本体 / 进入前间隔 ms | 无边界覆盖 ms |',
        '|---|---:|---:|---:|---:|---:|---:|',*details,'',
        '工作集内窗取完全在该帧内的首末进程快照，包围帧取帧前最后一次结束与帧后首次开始的两次读取。'
        '硬缺页还计入每次采样开销；横杠表示帧内不足两次完整读取，包围差额包含帧外时间。'
        '全窗下降以实选期间先出现的工作集峰值减后续谷值，故可能与慢帧内的首末工作集差额不同。各房链接给出四个客户端对同一物理间隔的完整读数。','',
        '| 本席已选奖励 | 同时段其他席成功呈现次数 | 帧内近似 4 / 8 MiB 预留提交次数 | 同席同帧动态纹理清零双读 |',
        '|---|---|---:|---|',*bands,'',
        '20 Hz 本体与进入前间隔按同席回调戳和真实帧取交集。评估系统内存回收、磁盘 I/O 或具体 UI 控件触发关系，还需要相应来源的调度或调用记录。'])
    (ROOT/ROOMS['L']/'三房真实慢帧与工作集对照.md').write_text('\n'.join(md)+'\n',encoding='utf8')


if __name__=='__main__':
    report()

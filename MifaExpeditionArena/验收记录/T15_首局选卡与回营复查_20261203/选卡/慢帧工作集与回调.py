"""Join genuine local choices and native Present intervals to bounded OS counters and the 20 Hz game callback."""
from bisect import bisect_left,bisect_right
from pathlib import Path
import argparse
import csv
import json
import re

MIB=1<<20
FEAT=('private_B','working_set_B','page_faults')
READ=lambda p: json.loads(p.read_text('utf8'))


class Counters:
    def __init__(self,rows,fields):
        self.rows=rows
        self.fields=fields
        self.begins=[v['a'] for v in rows]
        self.ends=[v['b'] for v in rows]
        assert all(a<=b for a,b in zip(self.begins,self.ends))
        assert all(a<=b for a,b in zip(self.ends,self.begins[1:]))

    def delta(self,first,last):
        return {key:last[key]-first[key] for key in self.fields}

    def describe(self,a,b):
        rows=self.rows
        before=bisect_right(self.ends,a)-1
        after=bisect_left(self.begins,b)
        inner=rows[bisect_left(self.begins,a):bisect_right(self.ends,b)]
        out={'inside_samples':len(inner)}
        if len(inner)>=2:
            out.update(inside_delta=self.delta(inner[0],inner[-1]),first_inside=inner[0],last_inside=inner[-1])
            if 'working_set_B' in self.fields:
                peak=inner[0]
                best=(0,peak,peak)
                for v in inner:
                    if peak['working_set_B']-v['working_set_B']>best[0]:
                        best=peak['working_set_B']-v['working_set_B'],peak,v
                    if v['working_set_B']>peak['working_set_B']:peak=v
                out.update(peak_to_later_trough_B=best[0],ordered_peak=best[1],ordered_trough=best[2])
        if before>=0 and after<len(rows):
            left,right=rows[before],rows[after]
            assert left['b']<=a<=b<=right['a']
            out.update(outer_delta=self.delta(left,right),last_fully_before=left,first_fully_after=right,
                       pre_gap_ms=(a-left['b'])*1e3,post_gap_ms=(right['a']-b)*1e3,
                       outer_full_span_ms=(right['b']-left['a'])*1e3)
        return out


def load_counters(perf,owners):
    memory={s:[] for s in owners}
    hard={s:[] for s in owners}
    with (perf/'party-soak-stacks/menu-process.csv').open(encoding='utf8',newline='') as f:
        for row in csv.DictReader(f):
            seat=row['seat'];assert int(row['pid'])==owners[seat]['pid']
            memory[seat].append(dict(a=float(row['qpc_begin']),b=float(row['qpc_end']),**{k:int(row[k]) for k in FEAT}))
    rc=READ(perf/'choice-cpu/receipt.json')
    assert rc['run']==perf.parent.name and set(rc['pids'])=={v['pid'] for v in owners.values()} and rc['period_s']==.25
    with (perf/'choice-cpu/cpu.csv').open(encoding='utf8',newline='') as f:
        for row in csv.DictReader(f):
            seat=row['seat'];assert int(row['pid'])==owners[seat]['pid']
            q=float(row['qpc_s']);cost=float(row['sample_cost_ms'])
            # Timestamps are stored to 7 decimal places and cost to 3 decimal milliseconds.
            hard[seat].append(dict(a=q-5.1e-8,b=q+(cost+.0005)/1000+5.1e-8,
                                   hard_faults=int(row['hard_faults_cumulative']),reported_cost_ms=cost))
    for values in hard.values():
        assert all(a['hard_faults']<=b['hard_faults'] for a,b in zip(values,values[1:]))
    return ({s:Counters(v,FEAT) for s,v in memory.items()},{s:Counters(v,('hard_faults',)) for s,v in hard.items()})


def read_callbacks(path,rid,seat):
    by_seq={}
    pattern=re.compile(rb'\bsamples=([^\s]+)')
    for line in path.open('rb'):
        if b' event=CHOICE_GAME_BOUNDARY ' not in line:continue
        assert f'client={seat} '.encode() in line and rid.encode() in line
        for sample in pattern.search(line)[1].split(b';'):
            seq,prev,entered,begin,end,paused_before,paused_after=map(int,sample.split(b','))
            assert 0<=prev<=entered<=begin<=end and seq not in by_seq
            by_seq[seq]=(prev,entered,begin,end,paused_before,paused_after)
    lanes=[]
    for seq,(prev,entered,begin,end,*_) in sorted(by_seq.items()):
        if prev:lanes.append(('before_entry',prev,entered,seq))
        lanes+= [('before_body',entered,begin,seq),('game_body',begin,end,seq)]
        if seq+1 in by_seq:
            tail=by_seq[seq+1][0];assert end<=tail
            lanes.append(('after_body',end,tail,seq))
    lanes.sort(key=lambda v:(v[1],v[2]))
    assert all(prev[2]<=nxt[1] for prev,nxt in zip(lanes,lanes[1:]))
    return lanes,[v[2] for v in lanes]


def callbacks(dataset,a,b):
    lanes,ends=dataset
    left,right=round(a*1e9),round(b*1e9)
    groups={key:0 for key in ('before_entry','before_body','game_body','after_body')}
    longest={}
    for lane,start,finish,seq in lanes[bisect_right(ends,left):]:
        if start>=right:break
        overlap=min(right,finish)-max(left,start)
        if overlap<=0:continue
        groups[lane]+=overlap
        if lane not in longest or longest[lane]['inside_ns']<overlap:
            longest[lane]={'seq':seq,'range_qpc_ns':[start,finish],'inside_ns':overlap}
    known=sum(groups.values())
    assert known<=right-left
    return {'ms':{k:v/1e6 for k,v in groups.items()},'unknown_ms':(right-left-known)/1e6,
            'game_body_percent':100*groups['game_body']/(right-left),'longest_by_lane':longest}


def comparison_peaks(room,native,owners,windows,sampled,hard,lanes):
    if room.name!='41221381f1a2427881b1641e54fcbbf6':
        return []
    targets={(s,b):w for s,b in [('2','r1.level17'),('1','r1.level19'),('2','r1.level19')]
             for w in windows if (w['seat'],w['batch'])==(s,b)}
    assert len(targets)==3
    by_pid={v['pid']:s for s,v in owners.items()}
    selected={k:[] for k in targets}
    with (room/'DXGI/dxgi_frames.csv').open(encoding='utf8',newline='') as f:
        for row in csv.DictReader(f):
            seat=by_pid[int(row['ProcessId'])]
            if native['chains'][seat]!=row['SwapChainAddress']:continue
            ms=float(row['MsBetweenPresents'])
            end=int(row['QpcTime'])/native['frequency_hz']
            start=end-ms/1000
            for key,w in targets.items():
                if key[0]==seat and w['max_ms']==ms and w['begin']<=start<=end<=w['end']:
                    selected[key].append((start,end,ms))
    results=[]
    for key,values in selected.items():
        assert values
        for start,end,ms in values:
            seat,batch=key
            results.append(dict(seat=seat,batch=batch,picked=targets[key]['picked'],duration_ms=ms,
                       physical_qpc=[start,end],working_set=sampled[seat].describe(start,end),
                       hard_faults=hard[seat].describe(start,end),game_callback=callbacks(lanes[seat],start,end)))
    return results


def inspect(room):
    perf=room/'performance'
    owned=READ(perf/'seat_processes.json')
    assert owned['run']==room.name and set(owned['seats'])==set('1234')
    owners=owned['seats']
    data=READ(room/'逐局逐席原生帧时.json');assert data['room']==room.name
    native=READ(room/'选卡长帧取栈与内存原生对时.json')
    assert native['run']==room.name and not native['trace']['events_lost'] and not native['trace']['log_buffers_lost']
    sampled,hard=load_counters(perf,owners)
    lanes={s:read_callbacks(room/o['log'],room.name,s) for s,o in owners.items()}
    windows=[w for w in data['cycles'][0]['local_windows'] if not w['diagnostic_overlap']]
    source={(w['seat'],w['tick'],w['batch']):w for w in native['all_menus'] if w['round']==1}
    large=[];slow=[];edges=0;usable=0;wholewindows=[]
    for w in windows:
        s=w['seat'];key=(s,w['tick'],w['batch'])
        n=source[key]
        assert n['selected']==w['picked'] and w['picked'] in [c.split(':')[0] for c in w['cards']]
        assert max(abs(a-b) for a,b in zip(n['own_range'],(w['begin'],w['end'])))<1e-6
        mem=sampled[s].describe(w['begin'],w['end'])
        usable+=int(mem['inside_samples']>=2)
        base={k:w[k] for k in ('seat','tick','batch','reward','cards','picked','max_ms','begin','end')}
        window=dict(**base,memory=mem,complete_frames=w['frames'])
        wholewindows.append(window)
        if mem.get('peak_to_later_trough_B',0)>=100*MIB:large.append(window)
        edges+=len(w['edge_over_150'])
        for a,b,ms in w['inside_over_150']:
            detail={}
            for peer in sorted(owners):
                actual=[v for v in windows if v['seat']==peer and v['begin']<=a<=b<=v['end']]
                detail[peer]={'fully_in_own_offer':[(v['batch'],v['picked']) for v in actual],
                              'windows_touching_frame':[(v['batch'],v['picked']) for v in windows if v['seat']==peer and v['begin']<b and a<v['end']],
                              'working_set_private_and_all_faults':sampled[peer].describe(a,b),'hard_faults':hard[peer].describe(a,b),
                              'game_callback':callbacks(lanes[peer],a,b)}
            slow.append(dict(**base,physical_qpc=[a,b],duration_ms=ms,by_seat=detail))
    return dict(room=room.name,eligible_first_windows=len(windows),windows_with_two_interior_memory_reads=usable,
                working_set_drop_at_least_100MiB=large,all_windows=wholewindows,slow_frames=slow,
                crossing_frame_entries=edges,
                matched_earlier_slow_window_peaks=comparison_peaks(room,native,owners,windows,sampled,hard,lanes))


def documentation(room,out):
    def ms(v):
        return '—' if v is None else f'{v:.4f}'
    def mib(v):
        return '—' if v is None else f'{v/MIB:+.3f}'
    def delta(r,key,field):
        return r.get(key,{}).get(field)
    md=['# 真实选卡慢帧的工作集、缺页与 20 Hz 回调','',
        f"首局 {out['eligible_first_windows']} 个已实际点击并接受的本席奖励窗中，{out['windows_with_two_interior_memory_reads']} 个完整容纳至少两次进程内存读取。"
        '工作集下降按可选窗口内的已读峰值到其后的最低值计算；同一读数同时保留 Private Bytes 与累计总缺页。'
        '[逐窗和采样原值](真实选卡工作集硬缺页与20Hz回调.json) · [实测工作集与总缺页](performance/party-soak-stacks/menu-process.csv)','',
        '| 本席实际奖励 | 窗口内工作集下降 ≥100 MiB | 本席最长完整帧 ms |',
        '|---|---:|---:|']
    for w in out['working_set_drop_at_least_100MiB']:
        md.append(f"| P{w['seat']} {w['batch']} · {w['picked']} | {w['memory']['peak_to_later_trough_B']/MIB:.3f} | {ms(w['max_ms'])} |")
    if not out['working_set_drop_at_least_100MiB']:
        md.append('| 有足够读数的窗口中无记录 | — | — |')
    missing=[f"P{w['seat']} {w['batch']}（{w['memory']['inside_samples']} 个内窗读取）" for w in out['all_windows'] if w['memory']['inside_samples']<2]
    if missing:md.extend(['','无法计算窗内降幅的奖励为'+'、'.join(missing)+'。'])
    lesser=sorted((w for w in out['all_windows'] if 0<=w['memory'].get('peak_to_later_trough_B',-1)<100*MIB),
                  key=lambda w:w['memory']['peak_to_later_trough_B'],reverse=True)[:3]
    if lesser:
        md.extend(['','其余窗口的前三个工作集降幅为'+'、'.join(
            f"P{w['seat']} {w['batch']} {w['memory']['peak_to_later_trough_B']/MIB:.3f} MiB（最长完整帧 {ms(w['max_ms'])} ms）" for w in lesser)+'。'])
    md.extend(['','工作集采用包围原生间隔的上下两次采样，同时单列完全处于该帧内的首末读取。'
        '硬缺页来自独立的 250 ms 进程快照，按开始时间和实际采样开销核对；两侧差额可能包含帧外事件。'
        '回调本体取每次 `before_fn` 到 `after_fn`，进入前间隙取前次返回到本次进入，均求与该帧交集的并集；'
        '其余已记录时间属于回调测量包装。工作线程、其他游戏回调和磁盘 I/O 仍由各自证据判定。'
        '[原始硬缺页快照](performance/choice-cpu/cpu.csv) · [DXGI 质量](DXGI/dxgi_capture_quality.json)'])
    if not out['slow_frames']:md.extend(['','本房首局本席实际可选窗里没有完整 ≥150 ms 帧。'])
    if out['matched_earlier_slow_window_peaks']:
        md.extend(['','## 历史三次慢帧的 L 房同席同牌','',
                   '下表取本房相同奖励窗口内的最长完整帧。进程内存和硬缺页两侧读数均完全包围相应间隔。','',
                   '| 本席实际奖励 | 本房最长完整帧 ms | 内窗内存读取次数 | 包围帧工作集 MiB | 包围帧硬缺页 / 采样总跨度 ms | 20 Hz 本体 / 进入前间隙 ms | 未覆盖 ms |',
                   '|---|---:|---:|---:|---:|---:|---:|'])
        for peak in out['matched_earlier_slow_window_peaks']:
            m,h,c=peak['working_set'],peak['hard_faults'],peak['game_callback']
            md.append(f"| P{peak['seat']} {peak['batch']} · {peak['picked']} | {peak['duration_ms']:.4f} | "
                      f"{m['inside_samples']} | {mib(delta(m,'outer_delta','working_set_B'))} | "
                      f"{h['outer_delta']['hard_faults']} / {h['outer_full_span_ms']:.2f} | "
                      f"{c['ms']['game_body']:.4f} / {c['ms']['before_entry']:.4f} | {c['unknown_ms']:.4f} |")
    for f in out['slow_frames']:
        a,b=f['physical_qpc']
        md.extend(['',f"## P{f['seat']} {f['batch']} · {f['picked']} · {f['duration_ms']:.4f} ms",'',
            f'原生帧从 QPC {a:.7f} 到 {b:.7f} 秒。四个进程均使用同一对边界。','',
            '| 观察席 / 是否本席全窗 | 工作集内窗 / 包围帧 MiB | Private Bytes 内窗 MiB | 总缺页内窗 | 硬缺页内窗 / 包围帧 | 硬缺页包围总跨度 ms | 20 Hz 本体 / 进入前间隙 ms | 本体占比 | 未覆盖 ms |',
            '|---|---:|---:|---:|---:|---:|---:|---:|---:|'])
        for s,q in sorted(f['by_seat'].items()):
            m,h,c=q['working_set_private_and_all_faults'],q['hard_faults'],q['game_callback']
            own='是' if q['fully_in_own_offer'] else '否'
            hi=delta(h,'inside_delta','hard_faults');ho=delta(h,'outer_delta','hard_faults')
            both=(str(hi) if hi is not None else '—')+' / '+(str(ho) if ho is not None else '—')
            faults=delta(m,'inside_delta','page_faults')
            md.append(f"| P{s} / {own} | {mib(delta(m,'inside_delta','working_set_B'))} / {mib(delta(m,'outer_delta','working_set_B'))} | "
                f"{mib(delta(m,'inside_delta','private_B'))} | {faults if faults is not None else '—'} | {both} | {h['outer_full_span_ms']:.2f} | "
                f"{c['ms']['game_body']:.4f} / {c['ms']['before_entry']:.4f} | {c['game_body_percent']:.3f}% | {c['unknown_ms']:.4f} |")
        own=f['by_seat'][f['seat']]
        h=own['hard_faults'];left,right=h['last_fully_before'],h['first_fully_after']
        md.extend(['',f"本席硬缺页的前后采样开销为 {left['reported_cost_ms']:.3f} / {right['reported_cost_ms']:.3f} ms，"
            f"累计值 {left['hard_faults']} → {right['hard_faults']}。完全处于帧内的硬缺页读取有 {h['inside_samples']} 个，"
            f"内存读取有 {own['working_set_private_and_all_faults']['inside_samples']} 个。"])
    (room/'真实选卡的进程与20Hz回调.md').write_text('\n'.join(md)+'\n',encoding='utf8')


def main(room):
    out=inspect(room)
    (room/'真实选卡工作集硬缺页与20Hz回调.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    documentation(room,out)
    print('eligible',out['eligible_first_windows'],'100MiB windows',
          [(w['seat'],w['batch'],round(w['memory']['peak_to_later_trough_B']/MIB,1),w['max_ms']) for w in out['working_set_drop_at_least_100MiB']])
    for f in out['slow_frames']:
        q=f['by_seat'][f['seat']]
        print(f['seat'],f['batch'],f['duration_ms'], q['working_set_private_and_all_faults'].get('inside_delta'),
              q['hard_faults'].get('outer_delta'),q['hard_faults'].get('inside_delta'),q['game_callback']['ms'],q['game_callback']['unknown_ms'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('room',type=Path)
    main(parser.parse_args().room.resolve())

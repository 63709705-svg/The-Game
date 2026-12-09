"""Compare accepted local reward windows using each room's shared DXGI decode."""
import argparse
from collections import Counter
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from 复核坐标版四席 import analyze,compare,decode,describe,read,save,study


def summary(output,comparison,before,after,with_warm_sources,label,baseline_label='E'):
    key=label.lower()
    base_key=baseline_label.lower()
    def fmt(x):
        return '—' if x is None else f'{x:.4f}'
    def rows(doc,first,seat):
        return [v for g in doc['cycles'] if (g['cycle']==1)==first for v in g['local_windows']
                if not v['diagnostic_overlap'] and v['seat']==seat]
    md=[f'# {label} 版四席首局与后续局选卡','',
        f"原生房 `{after['room']}` 与 {baseline_label} 房 `{before['room']}` 分别完成 {len(after['cycles'])} 和 {len(before['cycles'])} 局。"
        '统计真实奖励从本席卡面可见到首次触摸开始的成功 DXGI Present 间隔，并校验该席正常提交了实际出现的牌。'
        '跨显现或触摸边界的帧单列。'
        f'[原生逐帧回执](逐局逐席原生帧时.json) · [DXGI 质量](DXGI/dxgi_capture_quality.json) · [严格同卡对照]({baseline_label}与{label}同卡真实窗口.json)','',
        f'| {label} 局次、席位 | 实际窗口 | 完整帧 | 最大 ms | >150 ms 完整 / 跨边界帧 |',
        '|---|---:|---:|---:|---:|']
    for first,period in [(True,'首局'),(False,'后续局')]:
        for seat in '1234':
            v=describe(rows(after,first,seat))
            md.append(f"| {period} P{seat} | {v['windows']} | {v['complete_frames']} | {fmt(v['whole_max'])} | {v['whole_slow']} / {v['crossing_slow']} |")
    md.extend(['',f'## {baseline_label}、{label} 相同奖励','',
        f'| 局次 | 同一席位、同批同奖励、同牌序图标及实际选择 | {baseline_label} / {label} 完整长帧 | {baseline_label} / {label} 最大 ms |',
        '|---|---:|---:|---:|'])
    for first,period in [('first','首局'),('later','后续局')]:
        g=comparison['exact_pairs'][first]
        md.append(f"| {period} | {g['pairs']} | {g[base_key]['whole_slow']} / {g[key]['whole_slow']} | {fmt(g[base_key]['whole_max'])} / {fmt(g[key]['whole_max'])} |")
    md.extend(['',f'| 严格同卡中曾出现完整长帧的窗口 | 所选 | {baseline_label} / {label} 完整最大 ms | {baseline_label} / {label} 同步构建至显现 ms |',
        '|---|---|---:|---:|'])
    for group in comparison['exact_slow_pairs']:
        e,f=group[base_key],group[key]
        md.append(f"| P{f['seat']} {f['batch']} | {f['picked']} | {fmt(e['max_ms'])} / {fmt(f['max_ms'])} | {fmt(e['rebuild_to_visible_ms'])} / {fmt(f['rebuild_to_visible_ms'])} |")
    for tag in [baseline_label,label]:
        extra=[r for r in comparison['all_complete_slow_windows'][tag] if not r['exact_in_other']]
        if extra:
            md.extend(['',tag+' 另有缺少完全一致对照的慢窗，'+'、'.join(f"P{r['seat']} {r['batch']} {fmt(r['max_ms'])} ms" for r in extra)+'。'])
    md.extend(['','## 同席原生现场','',
        f'| {label} 席、批次 | 战斗拍 | 清零量 MiB | 已对齐帧 ms | 显现到该帧起点 ms | 全帧在本席触摸前 | 双读次数 |',
        '|---|---:|---:|---:|---:|---|---:|'])
    grouped=Counter((v['seat'],v['batch'],v['tick'],v['requested_B'],v['ms'],v['since_visible_ms'],v['fully_before_touch'])
                    for v in comparison['double_sampled_clear'][label])
    for (s,batch,tick,b,ms,delay,own),count in grouped.items():
        md.append(f"| P{s} {batch} | {tick} | {b/(1<<20):g} | {fmt(ms)} | {fmt(delay)} | {'是' if own else '否'} | {count} |")
    if not grouped:
        md.append('| 本房没有已对在同帧的双次清零读数 | — | — | — | — | — | 0 |')
    md.extend(['','| 可选期近似规格的 Windows 预留并提交请求 | 4–4.125 MiB | 8–8.125 MiB |',
        '|---|---:|---:|'])
    for tag in (baseline_label,label):
        for first,title in [(True,'首局'),(False,'后续局')]:
            count=Counter(v['band_MiB'] for v in comparison['near_size_reserves_in_selectable'][tag] if (v['round']==1)==first)
            md.append(f"| {tag} {title} | {count[4]} | {count[8]} |")
    md.extend(['','按实际帧和线程核对取栈。相近规格的虚拟内存请求可以来自其他工作，表中保留原始尺寸及线程号供复查。[原生上下文与帧](选卡长帧取栈与内存原生对时.json)'])
    if with_warm_sources:
        md.extend(['',f'{label} 同时打开了暖局提交来源记录。两房的玩法改动与诊断条件见本房启动参数，峰值差异可能含多项影响。'
            '[实际启动参数](supervised_gameplay_launch.json)'])
    if label=='H':
        md.extend(['','H 的 P1 从第二局、16 级起在符合条件的普通升级卡上交叉使用即时与延迟 250 ms 的开牌音效。以上首局维持普通音效。后续局的总体数据涵盖这两个试验分组，界面可选及真实点击的 QPC 均保留在逐窗文件中。'])
    (output/'首局与暖局选卡.md').write_text('\n'.join(md)+'\n',encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--label',choices=['F','G','H','I','J'],default='F')
    args=parser.parse_args()
    room,out=args.room.resolve(),args.output.resolve()
    baselines={'E':'3b6e1edfd0cb465ca826cc75f6f099bc',
               'G':'d0899f7c2233412db82149b098de70d2',
               'H':'669f0b3256474085a6741a72b4408994'}
    base_label='G' if args.label in ('H','I') else 'E'
    if args.label=='J':
        baselines['I']='fa615257bce54dcfa4395d7fc8d9b816'
        base_label='G'
    e=HERE.parent/baselines[base_label]
    assert room.name==out.name and e.name!=room.name
    frames=decode(room,out/'DXGI')
    print('verified shared DXGI',frames,flush=True)
    doc=analyze(room,out,out/'DXGI')
    trace=study(room,frames,out/'DXGI')
    save(out/'选卡长帧取栈与内存原生对时.json',trace)
    before=read(e/'逐局逐席原生帧时.json')
    label=args.label
    pair=compare(doc,trace,before,read(e/'选卡长帧取栈与内存原生对时.json'),room,e,base_label,label)
    save(out/f'{base_label}与{label}同卡真实窗口.json',pair)
    options=read(room/'supervised_gameplay_launch.json')['gameplay_options']
    summary(out,pair,before,doc,'lua_mifa_party_warm_sources@yes' in options,label,base_label)
    if label in ('I','J'):
        lines=['',f"## {'、'.join(baselines)} 与 {label} 的同卡复算",'',
               f'| 两房 | 局次 | 同卡窗口 | 完整长帧（旧房 / {label}） | 完整最大 ms（旧房 / {label}） |',
               '|---|---|---:|---:|---:|']
        for tag,room_id in baselines.items():
            archive=HERE.parent/room_id
            item=pair if tag==base_label else compare(
                doc,trace,read(archive/'逐局逐席原生帧时.json'),
                read(archive/'选卡长帧取栈与内存原生对时.json'),room,archive,tag,label)
            path=f'{tag}与{label}同卡真实窗口.json'
            if tag!=base_label:
                save(out/path,item)
            for phase,title in [('first','首局'),('later','后续局')]:
                g=item['exact_pairs'][phase]
                a,b=g[tag.lower()],g[label.lower()]
                peaks=['—' if v['whole_max'] is None else f"{v['whole_max']:.4f}" for v in (a,b)]
                lines.append(f"| [{tag} / {label}]({path}) | {title} | {g['pairs']} | {a['whole_slow']} / {b['whole_slow']} | {' / '.join(peaks)} |")
        if label=='J':
            old_options=read(e/'supervised_gameplay_launch.json')['gameplay_options']
            def endpoints(values):
                return sorted(v for v in values if not v.startswith('lua_mifa_run@'))
            if endpoints(old_options)==endpoints(options):
                lines.extend(['','G、J 启动回执中的玩法和采样参数逐项相同（房号分别生成）。'
                    '[G 启动回执](../'+e.name+'/supervised_gameplay_launch.json) · [J 启动回执](supervised_gameplay_launch.json)'])
            lines.extend(['','## 每个新客户端实际打开的第一批升级卡','',
                '| 席 | 首次奖励（G / J） | 首次可选窗完整最大 ms（G / J） |',
                '|---|---|---:|'])
            for seat in '1234':
                first=[min((w for w in dataset['cycles'][0]['local_windows'] if w['seat']==seat),key=lambda w:w['begin'])
                       for dataset in (before,doc)]
                badges=[w['batch'] for w in first]
                peaks=['—' if w['max_ms'] is None else f"{w['max_ms']:.4f}" for w in first]
                lines.append(f"| P{seat} | {' / '.join(badges)} | {' / '.join(peaks)} |")
            lines.extend(['','## 本房卡面显隐调用数','',
                '本房沿用 G 的首领代码。按本席已完成选择的每盘牌，逐项数出正式显示代码省去的图标及备用字形写入。'
                '这里的写入数由实际卡位和两版代码计算。','',
                '| 局 | 实际可选窗 | 单卡 / 双卡 / 三卡 | 卡位 | 省去的显隐写入 |',
                '|---|---:|---:|---:|---:|'])
            tally=[]
            for cycle in doc['cycles']:
                counts=Counter(len(w['cards']) for w in cycle['local_windows'] if not w['diagnostic_overlap'])
                assert set(counts)<={1,2,3}
                slots=sum(n*qty for n,qty in counts.items())
                tally.append(dict(cycle=cycle['cycle'],menus=sum(counts.values()),by_number_of_options=dict(counts),
                                  card_slots=slots,removed_native_visibility_writes=slots*2))
                lines.append(f"| {cycle['cycle']} | {sum(counts.values())} | {counts[1]} / {counts[2]} / {counts[3]} | {slots} | {slots*2} |")
            save(out/'实际卡位与显隐写入计数.json',dict(room=room.name,cycles=tally))
            lines.extend(['','[实际卡位与显隐写入计数](实际卡位与显隐写入计数.json) · '
                          '[显隐代码与回放](../选卡/图标与备用字形最终显隐/图标与备用字形的最终显隐.md)'])
        with (out/'首局与暖局选卡.md').open('a',encoding='utf8') as target:
            target.write('\n'.join(lines)+'\n')
    if label in ('F','G'):
        sys.path.insert(0,str(HERE/'营地可见预览候选'))
        from verify_preview_room import main as preview_baseline
        save(out/'首营预览对照底数.json',preview_baseline(room,frames,'none',None))
    print([(k,v['pairs'],v[label.lower()]['whole_slow']) for k,v in pair['exact_pairs'].items()])

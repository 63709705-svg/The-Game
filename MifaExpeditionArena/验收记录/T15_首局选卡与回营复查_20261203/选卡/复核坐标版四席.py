"""Decode one room once, reconcile native present intervals, and compare exact offers to C."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from shutil import copy2
import sys

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
PREVIOUS = PROJECT / '验收记录/T15_四人连续长压_20261202'
C = PREVIOUS / '5707854b1277437ea52c8f065cac29ec'
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PROJECT / 'playtest_assets'))
from analyze_choice_frames import dxgi_frames
from analyze_party_soak_stalls import study
from party_soak_performance import FIELD
from 逐局复核 import analyze


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf8')


def decode(room, dest, early_exit=False):
    perf = room / 'performance'
    identity = read(perf/'seat_processes.json')
    receipt = read(perf/'seat-present.json')
    hz = read(perf/'frame_capture.json')['clock_start']['frequency_hz']
    assert room.name == identity['run'] == receipt['run']
    assert not receipt['events_lost'] and not receipt['log_buffers_lost']
    exits = read(perf/'seat_exits.json')
    assert exits['run']==room.name
    for seat,s in exits['seats'].items():
        assert (identity['seats'][seat]['pid'],identity['seats'][seat]['process_start_filetime'])==(s['pid'],s['process_start_filetime'])
    closed_ok=all(s['code_after_job_cleanup']==0 for s in exits['seats'].values())
    assert early_exit!=closed_ok
    pids = {v['pid'] for v in identity['seats'].values()}
    assert len(pids) == 4 and set(receipt['pids']) == pids
    dest.mkdir(parents=True, exist_ok=True)
    frames, quality = dest/'dxgi_frames.csv', dest/'dxgi_capture_quality.json'
    if not quality.exists():
        assert not frames.exists(), 'Incomplete earlier decode: inspect the CSV before retrying.'
        fallback=perf/'dxgi_fallback'
        if (fallback/quality.name).is_file():
            assert read(fallback/quality.name)['capture']==receipt
            copy2(fallback/frames.name,frames)
            copy2(fallback/quality.name,quality)
        else:
            dxgi_frames(room, dest, hz, pids)
    q = read(quality)
    assert q['capture'] == receipt and frames.stat().st_size > 100
    assert {int(k) for k in q['qpc_matches_by_pid']} == pids
    return frames


def menu_layouts(room):
    lookup = {}
    for seat, owner in read(room/'performance/seat_processes.json')['seats'].items():
        active = None
        layout = None
        for raw in (room/owner['log']).open('rb'):
            if b' event=NATURAL_CARD_TRACE ' not in raw:
                continue
            row = {k.decode():v.decode() for k,v in FIELD.findall(raw)}
            op = row['action']
            if op == 'rebuild_begin':
                cycle, batch, reward = row['token'].split('/')
                active = seat, int(cycle), batch, reward
                layout = dict(rebuild_ns=int(row['counter_ns']),kind=None,layout_begin_ns=None,
                              layout_native_ms=None)
            elif active and op in ('layout_reused','layout_begin'):
                layout['kind'] = op
                if op=='layout_begin':
                    layout['layout_begin_ns']=int(row['counter_ns'])
            elif active and op=='layout_end' and layout['layout_begin_ns'] is not None:
                layout['layout_native_ms']=(int(row['counter_ns'])-layout['layout_begin_ns'])/1e6
            elif active and op == 'cards_visible':
                assert layout['kind']
                layout['rebuild_to_visible_ms']=(int(row['counter_ns'])-layout['rebuild_ns'])/1e6
                lookup.setdefault(active,layout)
                active,layout = None,None
    return lookup


def view(w):
    return {k:w[k] for k in (
        'seat','batch','tick','reward','mode','cards','picked','begin','end','frames','max_ms',
        'inside_over_150','edge_over_150','edge_max_ms','diagnostic_overlap','layout',
        'rebuild_to_visible_ms','layout_native_ms')}


def describe(rows):
    inside, edge = set(), set()
    for row in rows:
        inside.update((row['seat'],*f) for f in row['inside_over_150'])
        edge.update((row['seat'],*f) for f in row['edge_over_150'])
    return dict(windows=len(rows), with_frames=sum(r['frames']>0 for r in rows),
                complete_frames=sum(r['frames'] for r in rows),
                whole_slow=len(inside), crossing_slow=len(edge),
                whole_max=max((r['max_ms'] for r in rows if r['frames']),default=None),
                crossing_max=max((r['edge_max_ms'] for r in rows if r['edge_max_ms'] is not None),default=None))


def index(doc, layout):
    table,groups = {},defaultdict(list)
    for cycle in doc['cycles']:
        for row in cycle['local_windows']:
            if row['diagnostic_overlap']:
                continue
            i = cycle['cycle']
            key = i,row['seat'],row['batch'],row['reward'],row['mode'],tuple(row['cards']),row['picked']
            assert key not in table
            milestones=layout[row['seat'],i,row['batch'],row['reward']]
            row = dict(row,layout=milestones['kind'],rebuild_to_visible_ms=milestones['rebuild_to_visible_ms'],
                       layout_native_ms=milestones['layout_native_ms'])
            table[key] = row
            groups[(i,row['seat'])].append(row)
    return table,groups


def compare(nat, native, other, other_native, room, baseline=C, before_tag='C', after_tag='E'):
    before, bg = index(other,menu_layouts(baseline))
    after, ag = index(nat,menu_layouts(room))
    exact = sorted(before.keys() & after.keys())
    def pair(key):
        return {before_tag.lower():view(before[key]),after_tag.lower():view(after[key])}
    exact_slow = [pair(k) for k in exact
                  if before[k]['inside_over_150'] or after[k]['inside_over_150']]
    slow = {before_tag:[dict(exact_in_other=k in after, **view(w)) for k,w in before.items() if w['inside_over_150']],
            after_tag:[dict(exact_in_other=k in before, **view(w)) for k,w in after.items() if w['inside_over_150']]}
    counts = {}
    for label,group in [(before_tag,bg),(after_tag,ag)]:
        counts[label] = {}
        for cycle,seat in sorted(group):
            rows = group[cycle,seat]
            counts[label].setdefault(cycle,{})[seat] = dict(**describe(rows),
                layout=Counter(r['layout'] or 'not_traced' for r in rows))
    pair_groups = {}
    for period in ('first','later'):
        keys = [k for k in exact if (k[0]==1)==(period=='first')]
        pair_groups[period] = {'pairs':len(keys),before_tag.lower():describe([before[k] for k in keys]),
                               after_tag.lower():describe([after[k] for k in keys])}
    clear,other_reads,nearby_sizes = {},{},{}
    for name, obj in [(before_tag,other_native),(after_tag,native)]:
        assert obj['vm_complete'], 'The VM receipt does not support a cross-cycle reserve census'
        clear[name] = []
        other_reads[name] = []
        allocs={(w['round'],w['seat'],w['tick'],w['batch']):w['reserves_ge_1MiB_in_own_window'] for w in obj['all_menus']}
        nearby_sizes[name] = []
        for w in obj['all_menus']:
            for v in w['reserves_ge_1MiB_in_own_window']:
                band=next((m for m in (4,8) if m*(1<<20)<=v['requested_B']<=m*(1<<20)+131072),None)
                if band:
                    nearby_sizes[name].append(dict(round=w['round'],seat=w['seat'],batch=w['batch'],tick=w['tick'],
                        qpc=v['qpc'],tid=v['tid'],requested_B=v['requested_B'],band_MiB=band,
                        ms_after_visibility=(v['qpc']-w['own_range'][0])*1000,max_whole_ms=w['own_max_ms']))
        for w in obj['windows']:
            for sample in w['samples']:
                for t in sample['capture'].get('threads',[]):
                    c = t['texture_clear']
                    if not c:
                        continue
                    f,s = c.get('first'),c.get('second')
                    if not f or not s or f['al_fill_byte'] or s['al_fill_byte']:
                        continue
                    if f['r8_input_bytes']!=s['r8_input_bytes']:
                        continue
                    if not sample['verified_peak_ids']:
                        nearby=[frame for frame in sample['physical_frames_at_request'] if
                            frame['start']<=sample['capture']['start']<=sample['capture']['end']<=frame['end']]
                        other_reads[name].append(dict(seat=w['seat'],round=w['round'],batch=w['batch'],tick=w['tick'],
                            tid=t['tid'],requested_B=f['r8_input_bytes'],sample_qpc=sample['requested'],
                            native_interval_containing_both=nearby))
                    for peak in sample['verified_peak_ids']:
                        record = obj['unique_frames'][peak]
                        reserves=allocs.get((w['round'],w['seat'],w['tick'],w['batch']),[])
                        clear[name].append(dict(seat=w['seat'],round=w['round'],tick=w['tick'],batch=w['batch'],
                            tid=t['tid'],requested_B=f['r8_input_bytes'],ms=record['ms'],
                            fully_before_touch=any(m['full_in_own_visible'] and m['round']==w['round'] and m['batch']==w['batch']
                                                   and m['tick']==w['tick'] for m in record['related_windows']),
                            since_visible_ms=1000*(record['start']-w['visible']) if w['visible'] else None,
                            sample_qpc=sample['requested'],frame_start=record['start'],frame_end=record['end'],
                            same_worker_frame_reserves=[r for r in reserves if r['tid']==t['tid'] and
                                    record['start']<=r['qpc']<=record['end'] and
                                    f['r8_input_bytes']<=r['requested_B']<=f['r8_input_bytes']+131072]))
    return dict(before=other['room'],after=nat['room'],rounds_and_seats=counts,exact_pairs=pair_groups,
                exact_slow_pairs=exact_slow,all_complete_slow_windows=slow,double_sampled_clear=clear,
                other_double_sampled_clear=other_reads,
                near_size_reserves_in_selectable=nearby_sizes,
                all_exact_pairs=[pair(k) for k in exact])


def report(dest, result, nat, native):
    def f(value):
        return '—' if value is None else f'{value:.4f}'
    def periods(cycles):
        for label, numbers in [('首局',[1]),('后续局',[c['cycle'] for c in cycles if c['cycle']!=1])]:
            ws = [w for c in cycles if c['cycle'] in numbers for w in c['local_windows'] if not w['diagnostic_overlap']]
            for seat in ('1','2','3','4'):
                yield label,seat,describe([w for w in ws if w['seat']==seat])
    md = ['# 坐标复用版四席首局与暖局选卡','',
          f"房间 `{nat['room']}` 完成 {len(nat['cycles'])} 局。使用四个已绑定客户端的成功 DXGI Present 间隔。ETL 报告丢失事件、日志缓冲均为 0。"
          '本席窗口从真实卡面可见到本地按钮触摸开始，按实际奖励 ID 配对，并排除已标识的内存专项扫页窗口。跨可见或点击边界的帧单列。'
          '[原始 ETL](performance/seat-present.etl) · [解码质量](DXGI/dxgi_capture_quality.json) · [逐局逐席](逐局逐席原生帧时.json)','',
          '| 局次 | 席 | 真实奖励窗 | 完整帧 | 完整帧最大 ms | 完整帧 >150 ms | 跨边界帧 >150 ms |',
          '|---|---|---:|---:|---:|---:|---:|']
    for label,seat,v in periods(nat['cycles']):
        md.append(f"| {label} | P{seat} | {v['windows']} | {v['complete_frames']} | {f(v['whole_max'])} | {v['whole_slow']} | {v['crossing_slow']} |")
    md.extend(['','## C 与 E 的同牌对照','',
        '严格配对要求同一局次、席位、批次、奖励、面板模式、图标、三卡次序及最终点选都相同。实机帧时以各席自己的可选区间复算。'
        '[逐窗对照及清零双读](同席同奖励与首局复用.json) · [C 房基线](../../T15_四人连续长压_20261202/5707854b1277437ea52c8f065cac29ec/选卡长帧与同卡复测.md)','',
        '| 局次 | 严格配对数 | C / E 完整长帧 | C / E 完整帧最大 ms |',
        '|---|---:|---:|---:|'])
    for key,title in [('first','首局'),('later','后续局')]:
        p=result['exact_pairs'][key]
        md.append(f"| {title} | {p['pairs']} | {p['c']['whole_slow']} / {p['e']['whole_slow']} | {f(p['c']['whole_max'])} / {f(p['e']['whole_max'])} |")
    md.extend(['','| 曾有完整长帧的严格同卡 | 实际选项 | 实际点击 | C / E 完整帧最大 ms | C / E 同步构建至显现 ms | E 布局 |',
        '|---|---|---|---:|---:|---|'])
    for p in result['exact_slow_pairs']:
        a,b=p['c'],p['e']
        cards='、'.join(x.split(':')[0] for x in b['cards'])
        md.append(f"| P{b['seat']} {b['batch']} | {cards} | {b['picked']} | {f(a['max_ms'])} / {f(b['max_ms'])} | {f(a['rebuild_to_visible_ms'])} / {f(b['rebuild_to_visible_ms'])} | {b['layout']} |")
    for version in ('C','E'):
        unmatched=[w for w in result['all_complete_slow_windows'][version] if not w['exact_in_other']]
        if unmatched:
            details='、'.join(f"P{w['seat']} {w['batch']} {f(w['max_ms'])} ms" for w in unmatched)
            md.extend(['',f'{version} 的完整长帧中，{details} 缺少完全一致的另一房对照。'])
    md.extend(['','## 双次原生采样与布局','',
        '下表一个样本要求两次读取都落在同一已确认原生帧，工作线程的参数两次均表明填入 0 且输入字节数相同。多个样本可来自同一帧。'
        '[栈、线程与原生帧对时](选卡长帧取栈与内存原生对时.json)','',
        '| 席、批次 | 战斗拍 | 清零 MiB | 同帧 ms | 显现至长帧起点 ms | 完整落在可选期 |',
        '|---|---:|---:|---:|---:|---|'])
    for a in result['double_sampled_clear']['E']:
        md.append(f"| P{a['seat']} {a['batch']} | {a['tick']} | {a['requested_B']/(1<<20):g} | {f(a['ms'])} | {f(a['since_visible_ms'])} | {'是' if a['fully_before_touch'] else '跨界'} |")
    for a in result['other_double_sampled_clear']['E']:
        v=a['native_interval_containing_both']
        text=f(v[0]['ms'])+' ms' if len(v)==1 else '双读未完整落在可确认的同一帧'
        md.extend(['',f"另有 P{a['seat']} {a['batch']} 的 {a['requested_B']/(1<<20):g} MiB 原生清零双读，"
            f"不在已确认的同席完整 ≥150 ms 取栈现场内（{text}）。"])
    singles=[]
    for w in native['windows']:
        for s in w['samples']:
            for t in s['capture'].get('threads',[]):
                c=t['texture_clear']
                if not c or not s['verified_peak_ids']:
                    continue
                readings=[v for v in (c['first'],c['second']) if v]
                if len(readings)==1 and readings[0]['al_fill_byte']==0:
                    singles.append(f"P{w['seat']} {w['batch']} 工作线程 {t['tid']} 的单次读数为 {readings[0]['r8_input_bytes']/(1<<20):g} MiB")
    if singles:
        md.extend(['','；'.join(singles)+'。首张牌的这条单次读数单列。'])
    md.extend(['','在每席真实可选窗内，对无丢失 VM 流的 `op=98, flags=0x3000` 请求筛出 4–4.125 和 8–8.125 MiB 两档，保留精确字节。'
               '单有这些大小的申请不足以判定执行了字形清零。','',
               '| 版本和局次 | 4 MiB 档申请数 | 8 MiB 档申请数 |','|---|---:|---:|'])
    for name in ('C','E'):
        for first,label in [(True,'首局'),(False,'后续局')]:
            cnt=Counter((w['band_MiB']) for w in result['near_size_reserves_in_selectable'][name] if (w['round']==1)==first)
            md.append(f"| {name} {label} | {cnt[4]} | {cnt[8]} |")
    tallies = Counter()
    for group in result['rounds_and_seats']['E'].values():
        for row in group.values():
            tallies.update(row['layout'])
    md.extend(['',f"真实可选奖励累计执行完整坐标更新 {tallies['layout_begin']} 次，复用已设置的位置 {tallies['layout_reused']} 次。"
        f"原生清零可对在双次采样的 {len(result['double_sampled_clear']['E'])} 个样本上。"
        '省去重复坐标提交确实缩短部分同卡的同步构建，首局仍在坐标已复用的菜单中出现 4/8 MiB 清零和长帧。此次结果不支持把坐标缓存作为首局卡顿的修复；两房峰值的差异也不足以证明缓存使整体性能变差。'
        '[复核脚本](../选卡/复核坐标版四席.py)'])
    (dest/'首局与暖局选卡.md').write_text('\n'.join(md)+'\n',encoding='utf8')


if __name__=='__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('room',type=Path)
    ap.add_argument('output',type=Path)
    ap.add_argument('--decode-only',action='store_true')
    args = ap.parse_args()
    room,dest = args.room.resolve(),args.output.resolve()
    assert room.name==dest.name
    frames = decode(room,dest/'DXGI')
    print('verified SDK/DXGI',frames,flush=True)
    if not args.decode_only:
        nat = analyze(room,dest,dest/'DXGI')
        native = study(room,frames,dest/'DXGI')
        save(dest/'选卡长帧取栈与内存原生对时.json',native)
        previous_name = '逐局逐席原生帧时.json'
        result = compare(nat,native,read(C/previous_name),read(C/'选卡长帧取栈与内存原生对时.json'),room)
        save(dest/'同席同奖励与首局复用.json',result)
        report(dest,result,nat,native)
        print('exact pairs per period',result['exact_pairs'],flush=True)

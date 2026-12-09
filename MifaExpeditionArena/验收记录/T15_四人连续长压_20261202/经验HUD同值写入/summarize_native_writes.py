"""Reconcile per-field, per-client engine-call counters at every settled camp of one completed room."""
import argparse
import hashlib
import json
from pathlib import Path


FIELDS = ('level_text', 'xp_text', 'build_text', 'damage_title', 'damage_parts_text')


def read_client(path, seat, room):
    camps, data, finishes = {}, {}, []
    paid, settled = {}, {}
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for line in stream:
            digest.update(line)
            if (b'event=PARTY_SOAK_' not in line and b'event=NATURAL_RESULT ' not in line
                    and b'event=NATURAL_ACCOUNT ' not in line):
                continue
            raw = dict(pair.split('=', 1) for pair in line.decode('utf8').split() if '=' in pair)
            assert int(raw['client']) == seat and raw['run'] == room
            event = raw['event']
            if event == 'NATURAL_RESULT':
                cycle = int(raw['round'])
                assert int(raw['seat']) == seat and cycle not in paid and raw['match'] == f'{room}.r{cycle}'
                paid[cycle] = {key: raw[key] for key in ('match', 'outcome', 'reason')}
                paid[cycle].update(reward=int(raw['reward']), balance=int(raw['balance']), result_ns=int(raw['counter_ns']))
            elif event == 'NATURAL_ACCOUNT':
                cycle = int(raw['round']) - 1
                item = paid[cycle]
                assert int(raw['seat']) == seat and cycle not in settled and raw['match'] == item['match']
                assert int(raw['reward']) == item['reward'] and int(raw['balance']) == item['balance']
                settled[cycle] = dict(item, readback_ns=int(raw['counter_ns']))
            elif event == 'PARTY_SOAK_FINISH':
                finishes.append(int(raw['cycles']))
            elif event == 'PARTY_SOAK_CAMP':
                cycle = int(raw['cycle'])
                assert cycle not in camps
                camps[cycle] = int(raw['counter_ns'])
            elif event == 'PARTY_SOAK_HUD_TEXT':
                cycle = int(raw['cycle'])
                stamp = int(raw['counter_ns'])
                assert cycle > 0 and cycle in camps and cycle not in data and int(raw['round']) == cycle + 1
                assert stamp >= camps[cycle] > settled[cycle]['readback_ns'] >= paid[cycle]['result_ns']
                assert settled[cycle]['balance'] == settled[cycle]['reward'] + (settled[cycle-1]['balance'] if cycle > 1 else 0)
                fields = {name: {op: int(raw[f'{name}_{op}']) for op in ('init', 'writes', 'skips')} for name in FIELDS}
                assert all(v >= 0 for counts in fields.values() for v in counts.values())
                actual = sum(v['init'] + v['writes'] for v in fields.values())
                skipped = sum(v['skips'] for v in fields.values())
                assert actual == int(raw['native_writes']) and skipped == int(raw['duplicate_skips'])
                data[cycle] = {'cycle': cycle, 'seat': seat, 'counter_ns': stamp, 'after_camp_ms': (stamp - camps[cycle]) / 1e6,
                               'native_writes': actual, 'duplicate_skips': skipped, 'fields': fields, 'account': settled[cycle]}
    assert len(finishes) == 1 and sorted(data) == list(range(1, finishes[0] + 1)), f'incomplete P{seat} HUD receipts'
    return list(data.values()), digest.hexdigest(), finishes[0]


def rollup(rows):
    actual = sum(r['native_writes'] for r in rows)
    skipped = sum(r['duplicate_skips'] for r in rows)
    return {'native_writes': actual, 'duplicate_skips': skipped, 'native_plus_skips': actual + skipped,
            'avoided_fraction': skipped / (actual + skipped) if actual + skipped else None,
            'fields': {name: {op: sum(r['fields'][name][op] for r in rows) for op in ('init', 'writes', 'skips')}
                       for name in FIELDS}}


def write_report(path, result):
    total = result['all_four_seats']
    lines = ['# C 房四人经验 HUD 原生调用与回营复核', '',
             f"房号 `{result['room']}`。每次真实回营经账户重读和 120 拍稳定期后，四名客户端分别记录五个文字控件。"
             f"合计调用原生 `set_ui_comp_text` {total['native_writes']:,} 次，拦下重复写入 {total['duplicate_skips']:,} 次，"
             f"占同一状态序列原有调用量的 {total['avoided_fraction']:.2%}。", '',
             '每个单元格依次列出原生调用次数与同值跳过次数。原生调用包括创建控件时的空文字与其后的实际填值。', '',
             '| 局次 | P1 | P2 | P3 | P4 | 四席合计 | 省去比例 |',
             '|---|---:|---:|---:|---:|---:|---:|']
    for cycle, stats in result['per_round'].items():
        seats = sorted((row for row in result['rows'] if row['cycle'] == cycle), key=lambda row: row['seat'])
        cells = [f"{row['native_writes']:,} / {row['duplicate_skips']:,}" for row in seats]
        lines.append('| ' + ' | '.join([str(cycle)] + cells + [f"{stats['native_writes']:,} / {stats['duplicate_skips']:,}",
                                                              f"{stats['avoided_fraction']:.2%}"]) + ' |')
    lines += ['', '| 文字控件 | 首次创建 | 内容写入 | 同值跳过 |', '|---|---:|---:|---:|']
    names = ('等级', '经验', '术式构筑', '当前伤害', '永久与本局增幅')
    for field, label in zip(FIELDS, names):
        rec = total['fields'][field]
        lines.append(f"| {label} | {rec['init']:,} | {rec['writes']:,} | {rec['skips']:,} |")
    seats = sorted((row for row in result['rows'] if row['cycle'] == max(result['per_round'])), key=lambda row: row['seat'])
    balances = '、'.join(f"P{row['seat']} 为 {row['account']['balance']}" for row in seats)
    lines += ['', f"共 {len(result['rows'])} 笔本席回营重读，每笔的对局标识、奖励、累计余额与结算相符。"
                  f"末局回营余额{balances}。原始记录保留四个日志摘要、打点时差、各字段计数与账户凭据。[逐局逐席 JSON]({path.name})",
              '', 'B 房缺少这五个控件的逐次原生调用计数。表中的跳过值来自 C 房当次实测，表示同一条状态序列在旧逻辑下会多出的调用。'
                  '短时长帧与内存提交由本轮独立的呈现和堆观测评估。[同一事件回放](回放说明.md)', '']
    path.with_suffix('.md').write_text('\n'.join(lines), 'utf8')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('room', type=Path)
    ap.add_argument('output', type=Path)
    args = ap.parse_args()
    rows, inputs, cycles = [], {}, set()
    for seat in range(1, 5):
        path, = args.room.glob(f'lua_player{seat:02d}_*.log')
        records, digest, completed = read_client(path, seat, args.room.name)
        rows.extend(records)
        cycles.add(completed)
        inputs[path.name] = digest
    assert len(cycles) == 1
    by_round = {i: rollup([r for r in rows if r['cycle'] == i]) for i in range(1, cycles.pop() + 1)}
    by_seat = {i: rollup([r for r in rows if r['seat'] == i]) for i in range(1, 5)}
    result = {'room': args.room.name, 'source_sha256': inputs, 'rows': sorted(rows, key=lambda r: (r['cycle'], r['seat'])),
              'per_round': by_round, 'per_seat': by_seat, 'all_four_seats': rollup(rows)}
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', 'utf8')
    write_report(args.output, result)
    print(result['room'], len(rows), result['all_four_seats'])


if __name__ == '__main__':
    main()

import csv,json,sys
from pathlib import Path

room=Path(sys.argv[1])
out=Path(sys.argv[2])
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
with (room/'开牌音/DXGI/light_audio_offers.csv').open(encoding='utf-8-sig') as f:
    offers=list(csv.DictReader(f))
res=read(room/'开牌音/DXGI/light_audio_results.json')
assert res['run']==room.name
fv=read(room/'开牌音/FrameView/light_audio_results.json')
assert fv['run']==room.name
baseline=read(room/'DXGI/choice_frames.json')['pooled']
receipt=read(room/'performance/seat_exits.json')
assert len(receipt['seats'])==4 and all(v['code_before_job_cleanup']==v['code_after_job_cleanup']==0 for v in receipt['seats'].values())
plays=read(room/'performance/natural_party.json')['players']
row=plays['1']
assert all(p['account_readback']['match']==room.name+'.r1' for p in plays.values())
tick=row['entire_match']['to_tick']; reason=row['outcome']
title='## 中后段自然选卡的轻采样开牌音对照 '+room.name[:4]
result='击败首领' if reason[0]=='win' else ('全员倒地' if reason[1]=='all_down' else reason[1])
lines=[title,'',f'这场使用真实独立走位、旧普通怪建销和当前卡面，队伍在拍 {tick} 以{result}结束。四席回营后均回读了各自存档并正常退出。基础 FrameView 和 DXGI 记录原生提交，另以 0.25 秒间隔读取四个已绑定游戏进程的线程 CPU 和入口模块。未启用 D3D 资源事件、逐控件图形探针或慢回收回调。', '']
if offers:
    first=min(offers,key=lambda r:int(r['tick']))
    good=sum(v['actual_native_success'] for v in res['seats_and_arms'].values())
    late=sum(v['click_deadlines_met'] for v in res['seats_and_arms'].values())
    lines.append(f"开战达到 120 秒，并遇到至少两名幽影或 20 个在场目标后，才在真实奖励中进行交错。首个合格奖励在拍 {first['tick']}，当时 {first['living']}/{first['online']} 人存活，{first['mobs']} 个目标在场。四席共 {len(offers)} 次合格选卡，其中 {good} 次确认原生 2D 开牌音成功，{late} 次满足开牌意图后至少 1.4 秒才实际点按的约定。同席按真实奖励轮换两种播音时点，相同一批有两席正常、两席延后。"+f"全场（含专项开启前）的 DXGI 菜单覆盖 {baseline['menus_with_frames']}/{baseline['menus']}，P95 {baseline['p95_ms']:.3f} ms，最长 {baseline['max_ms']:.3f} ms。")
    lines += ['', '| 席位及开音时点 | 成功/菜单 | 完整播后 130/250/500/750 ms 次数 | 观测覆盖 | P95 ms | 最长 ms | >50/>100/>250/>1000 |',
        '|---|---:|---:|---:|---:|---:|---:|']
    grouped={}
    for key,v in res['seats_and_arms'].items():
        seat,arm=key.split('_')
        grouped.setdefault(arm,[]).extend(r for r in offers if r['seat']==seat and r['arm']==arm)
        label='正常' if arm=='normal' else '延后'
        width='/'.join(str(v['actual_post_native_windows'][str(t)]) for t in (130,250,500,750))
        ct='/'.join(str(v['over_ms'][str(t)]) for t in (50,100,250,1000))
        perf=lambda n:f'{v[n]:.3f}' if v[n] is not None else '—'
        pct=f"{v['edge_coverage_pct']:.2f}%" if v['edge_coverage_pct'] is not None else '—'
        lines.append(f"| P{seat} {label} | {v['actual_native_success']}/{v['offers']} | {width} | {pct} | {perf('p95_ms')} | {perf('max_ms')} | {ct} |")
    delays={}
    for arm,sample in grouped.items():
        vals=[float(r['intent_to_native_ms']) for r in sample if r.get('intent_to_native_ms')]
        delays[arm]=f'{min(vals):.3f}–{max(vals):.3f}' if vals else '缺测'
    lines+=['',f"上表按 DXGI 帧的起点计入开音意图至真实点按的区间，并用与区间重叠的提交间隔核对覆盖。实际正常臂开音延迟 {delays['normal']} ms，延后臂 {delays['delayed']} ms。"]
    if not res['over250_by_onset'] and not fv['over250_by_onset']:
        lines.append('两种采集均未在本次合格开牌窗口内观察到超过 250 ms 的帧起点。这场能验证实际声后观察长度，仍不能判定历史秒峰由发声或世界暂停触发。正式版本继续使用原开牌音和原点按时机。')
else:
    lines.append('本房没有到达原先约定的真实奖励入组条件，无法用来比较两种发声时点。')
lines+=['',f'[DXGI 逐奖励原始时标和双臂观察长度]({room.name}/开牌音/DXGI/light_audio_offers.csv) · [DXGI 逐席计数]({room.name}/开牌音/DXGI/light_audio_results.json) · [FrameView 独立复算]({room.name}/开牌音/FrameView/light_audio_results.json) · [CPU、线程身份及开销原件](系统计数/{room.name}/) · [当房证据与校验值]({room.name}/证据SHA256.json)','']
out.write_text('\n'.join(lines),encoding='utf-8')

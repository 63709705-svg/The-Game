"""Compare the two real cold four-seat arms, optionally adding the unmodified G room's first cycle."""
import argparse
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from compare_preview_rooms import compare,diagnostics,identity,read

def menu_rows(r):
    result=[]
    for m in r['actual_selectable']:
        slow=[f for f in r['phases']['selectable']['slow'] if m['visible']<=f['start'] and f['end']<=m['touch']]
        events=[v['band_MiB'] for v in r['reserve_commit_4_or_8'] if m['visible']<=v['qpc']<=m['touch']]
        result.append(dict(batch=m['batch'],reward=m['reward'],options=m['options'],pick=m['selected'],
                           mode=m['mode'],slow_frames=slow,near_commit_band_MiB=events))
    assert sum(len(m['slow_frames']) for m in result)==len(r['phases']['selectable']['slow'])
    return result

def report(odd,even,baseline):
    assert odd['arm']=='odd' and even['arm']=='even' and odd['room']!=even['room']
    assert not odd['capture_requested'] and not even['capture_requested']
    pairs={};valid=[]
    for s in '1234':
        shown,hidden=(odd['seats'][s],even['seats'][s]) if int(s)%2 else (even['seats'][s],odd['seats'][s])
        def sig(m):return (m['batch'],m['mode'],m['reward'],tuple(m['options']),m['pick'])
        sm,hm=menu_rows(shown),menu_rows(hidden);a,b={sig(v):v for v in sm},{sig(v):v for v in hm}
        common=sorted(a.keys()&b.keys())
        ok=(shown['complete_exposure'] and not hidden['complete_exposure'] and shown['complete_sequence']
            and hidden['complete_sequence'] and shown['armed_before_first_fill'] and hidden['armed_before_first_fill']
            and not shown['screenshots'] and not hidden['screenshots'] and identity(shown)==identity(hidden)
            and shown['first_offer']['options']==hidden['first_offer']['options']
            and shown['first_accepted']==hidden['first_accepted'])
        if ok:valid.append(s)
        pairs[s]=dict(valid=bool(ok),matched_menus=len(common),shown=diagnostics(shown),hidden=diagnostics(hidden),
                      matched=[dict(shown=a[k],hidden=b[k]) for k in common],
                      real_menu_slow_counts={k:sum(len(x['slow_frames']) for x in rows) for k,rows in [('shown',sm),('hidden',hm)]},
                      exposure_hold_s=[v['holding']['seconds'] for v in shown['slots']],
                      first_options=shown['first_offer']['options'],first_pick=shown['first_accepted'])
    data=dict(odd=odd['room'],even=even['room'],eligible_seats=valid,pairs=pairs)
    if baseline:data['ordinary_G_comparison']=compare(odd,even,baseline)
    (HERE/'候选交叉结果.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    rows=['# 营地可见实卡的四席交叉实测','',
          f'两组各用四个冷启动的真实进程。odd 房由 P1/P3 展示，even 房由 P2/P4 展示。同席两次均向真实卡控件填入相同三张牌。满足原生记录、曝光时长、同一奖励及真实点击条件的席位为 {"/".join("P"+s for s in valid) or "0"}。'
          f'[odd 原生记录](../../{odd["room"]}/营地实卡与原生帧.json) · [even 原生记录](../../{even["room"]}/营地实卡与原生帧.json) · [逐席同卡回执](候选交叉结果.json)','',
          '| 席位、营地预览 | 首营完整慢帧数 / 最大 ms | 实际可选完整慢帧数 / 最大 ms | 首营 4 / 8 MiB | 可选 4 / 8 MiB |',
          '|---|---:|---:|---:|---:|']
    for s,m in pairs.items():
        for key,label in [('shown','显示'),('hidden','隐藏')]:
            d=m[key];camp,menu=(d['by_phase'][k] for k in ('camp','selectable'))
            c,u=(d['vmem_by_phase'][k] for k in ('camp','selectable'))
            rows.append(f'| P{s} {label} | {camp["slow"]} / {camp["max_ms"]:.4f} | {menu["slow"]} / {menu["max_ms"]:.4f} | {c[4]} / {c[8]} | {u[4]} / {u[8]} |')
    rows.extend(['','## 严格同席同牌','',
                 '| 席位 | 同奖励、牌序、图标与提交的菜单 | 展示组 / 隐藏组 ≥150 ms 完整间隔 |',
                 '|---|---:|---:|'])
    for s,m in pairs.items():
        count={k:sum(len(v[k]['slow_frames']) for v in m['matched']) for k in ('shown','hidden')}
        rows.append(f'| P{s} | {m["matched_menus"]} | {count["shown"]} / {count["hidden"]} |')
    rows.extend(['','## 同席窗口条件','',
                 '| 席位 | 显示 / 隐藏组首营样本数 | 显示 / 隐藏组首营前台样本 | 显示 / 隐藏组首营最小化样本 |',
                 '|---|---:|---:|---:|'])
    for s,m in pairs.items():
        sh,hi=(m[k]['window_state']['camp'] for k in ('shown','hidden'))
        rows.append(f'| P{s} | {sh["samples"]} / {hi["samples"]} | {sh["foreground"]} / {hi["foreground"]} | {sh["minimized"]} / {hi["minimized"]} |')
    rows.extend(['','预留并提交只取 Windows 实际报告的 4–4.125 MiB 和 8–8.125 MiB 请求，落在可选期按本席原生日志和 QPC 归类。两房中真实可见时长、前后台、尺寸、跨边界帧和虚拟内存的逐次请求保存在原生记录。',
                 ''])
    if all(d['seats'][s]['earliest_log_before_full_trace'] and d['seats'][s]['armed_before_first_fill'] for d in (odd,even) for s in '1234'):
        rows.extend(['两房八个客户端的最早游戏日志均早于完整观测起点。DXGI 与虚拟内存采集均在第一张真实预览开始填值之前就绪，故首营数字涵盖三张牌的填值、显示或隐藏及随后出发前的时段。',''])
    showed=sum(m['shown']['by_phase']['selectable']['slow'] for m in pairs.values())
    hid=sum(m['hidden']['by_phase']['selectable']['slow'] for m in pairs.values())
    if len(valid)==4 and showed:
        rows.append(f'四席展示组三张真实卡在首营可见后，后续可选期仍出现 {showed} 个 ≥150 ms 完整间隔。隐藏组有 {hid} 个。该预览未消除本轮真实慢帧，保留普通卡面。')
    else:rows.append('结论以满足上述曝光、日志和配对条件的席位为限。')
    pair_counts={k:sum(len(v[k]['slow_frames']) for m in pairs.values() for v in m['matched']) for k in ('shown','hidden')}
    by_room=[sum(len(s['phases']['selectable']['slow']) for s in d['seats'].values()) for d in (odd,even)]
    rows.extend(['',f'严格相同的 {sum(m["matched_menus"] for m in pairs.values())} 对菜单中，展示和隐藏组分别有 {pair_counts["shown"]}、{pair_counts["hidden"]} 个长帧。按整房看，odd 和 even 分别有 {by_room[0]}、{by_room[1]} 个。房间自身的差别会影响仅按展示组汇总的结果。'])
    if baseline:
        before=sum(len(v['phases']['selectable']['slow']) for v in baseline['seats'].values())
        rows.extend(['',f'无预览 G 房的首局有 {before} 个可选完整长帧，同席真实牌序和实际输入另见对照回执。[无预览 G 房](../../{baseline["room"]}/首营预览对照底数.json)'])
    (HERE/'营地可见交叉实机.md').write_text('\n'.join(rows)+'\n',encoding='utf8')
    return data

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('odd',type=Path);p.add_argument('even',type=Path);p.add_argument('--baseline',type=Path)
    a=p.parse_args();r=report(read(a.odd),read(a.even),read(a.baseline) if a.baseline else None)
    print('eligible',r['eligible_seats'],{s:v['real_menu_slow_counts'] for s,v in r['pairs'].items()})

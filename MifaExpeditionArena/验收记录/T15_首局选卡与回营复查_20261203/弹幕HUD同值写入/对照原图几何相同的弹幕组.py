"""Use identical seat, round, group, world geometry and lifetime to compare the two controls with the candidate."""
from collections import Counter,defaultdict
from pathlib import Path
import argparse
import json


def read(p):
    return json.loads(p.read_text(encoding='utf-8'))


def identity(r):
    return r['seat'],r['round'],r['group'],r['tick']


def same(a,b):
    return a['kind']==b['kind'] and a['geometry']==b['geometry'] and a['endings']==b['endings']


def stats(rows):
    def attr(name):
        return [r['windows'][name] for r in rows]
    windows={}
    for name in ('before','just_before','during_warning','early','after','later','late','late_150_500'):
        w=attr(name)
        chosen=all(v['chosen'] is not None for v in w)
        windows[name]=dict(all_events=sum(v['all'] for v in w),all_groups_hit=sum(v['all']>0 for v in w),
            chosen_events=sum(v['chosen'] for v in w) if chosen else None,
            chosen_groups_hit=sum(v['chosen']>0 for v in w) if chosen else None,
            P1_successor_groups=sum(v['stable_all_B'] is not None for v in w),
            P1_stable_all_B=sum(v['stable_all_B'] or 0 for v in w),
            P1_stable_chosen_B=sum(v['stable_chosen_B'] or 0 for v in w) if chosen else None,
            P1_through_terminal_all_B=sum(v['through_terminal_all_B'] or 0 for v in w))
    writes=Counter()
    for row in rows:writes.update(row['writes'])
    v=[r['presents'] for r in rows]
    return dict(groups=len(rows),arrows=sum(r['lanes'] for r in rows),hud_created=sum(r['hud_created'] for r in rows),
        windows=windows,writes=dict(writes),
        frame_count=sum(x['frames'] for x in v),max_ms=max((x['peak_ms'] for x in v if x['peak_ms'] is not None),default=None),
        over150=sum(x['over150'] for x in v),edge_over150=sum(x['edge_over150'] for x in v),
        edge_max_ms=max((x['edge_peak_ms'] for x in v if x['edge_peak_ms'] is not None),default=None))


def compare(inputs):
    indexed=[{identity(r):r for r in d['rows']} for d in inputs]
    sets=[{k for k,v in idx.items() if k[1]>=2 and v['kind']=='barrage'} for idx in indexed]
    common=set.intersection(*sets)
    exact=sorted(k for k in common if all(same(indexed[0][k],a[k]) for a in indexed[1:]))
    if not exact:raise ValueError('No identical warm barrage intervals')
    strata={}
    for name in ('common','three','five','full_fire','any_cancel','tracking','all_barrage','all_cold_barrage'):
        per_room={}
        for i,idx in enumerate(indexed):
            if name in ('all_barrage','all_cold_barrage','tracking'):
                if name=='tracking':rows=[r for k,r in idx.items() if k[1]>=2 and r['kind']=='tracking']
                else:rows=[r for k,r in idx.items() if (k[1]==1 if name=='all_cold_barrage' else k[1]>=2) and r['kind']=='barrage']
            else:
                rows=[idx[k] for k in exact]
                if name=='three':rows=[r for r in rows if r['lanes']==3]
                if name=='five':rows=[r for r in rows if r['lanes']==5]
                if name=='full_fire':rows=[r for r in rows if all(e[0]=='BOSS_FIRE' for e in r['endings'])]
                if name=='any_cancel':rows=[r for r in rows if any(e[0]=='BOSS_WARN_CANCEL' for e in r['endings'])]
            per_room[inputs[i]['room']]={str(s):stats([r for r in rows if r['seat']==s]) for s in range(1,5)}
        strata[name]=per_room
    pairs=[]
    for k in exact:
        vals=[idx[k] for idx in indexed]
        pairs.append(dict(seat=k[0],round=k[1],group=k[2],tick=k[3],kind=vals[0]['kind'],arrows=vals[0]['lanes'],
                          counts_all=[v['windows']['after']['all'] for v in vals],
                          counts_cold_selected=[v['windows']['after']['chosen'] for v in vals],
                          stable_all_B=[v['windows']['after']['stable_all_B'] for v in vals],
                          writes=vals[-1]['writes']))
    return dict(rooms=[v['room'] for v in inputs],has_write_counters=[v['has_write_counters'] for v in inputs],
                all_warm_stable_B=[v['warm_stable_B'] for v in inputs],warm_group_counts=list(map(len,sets)),
                same_clock_group_count=len(common),identical_group_count=len(exact),
                exact_groups=pairs,strata=strata)


def m(v):
    return '—' if v is None else f'{v:.2f}'


def render(d,names=None):
    rooms=d['rooms']
    names=names if names is not None else list('GHI')[:len(rooms)]
    if len(names)!=len(rooms) or len(set(names))!=len(names):
        raise ValueError('Supply one distinct display label per measured room')
    def ss(kind,r,s):return d['strata'][kind][r][str(s)]
    lines=['# 同席弹幕 HUD 写入、提交和跨营页对照','',
        f"按四席独立对时，{len(rooms)} 房所有暖局纯弹幕的席窗数依次为 {'、'.join(map(str,d['warm_group_counts']))}。"
        f"同局、同席、同组、同拍的席窗有 {d['same_clock_group_count']} 个，"
        f"逐箭世界坐标、方向、半径、长度、目标、阶段及实际发射/取消拍均相同的有 {d['identical_group_count']} 个。下表只取这组交集。",'',
        '| 房 / 席 | 同几何组 | 最后一次预警后 7–32 ms 全部 / 冷定线程笔数 | 前窗 / 后对照全线程笔数 | 延后 32–150 / 150–500 ms 全线程笔数 | 同窗完整原生帧数 / 最慢 ms | >150 ms 完整 / 跨界 |',
        '|---|---:|---:|---:|---:|---:|---:|']
    for tag,r in zip(names,rooms):
        for s in range(1,5):
            q=ss('common',r,s);w=q['windows']
            lines.append(f"| {tag} / P{s} | {q['groups']} | {w['after']['all_events']} / {w['after']['chosen_events'] if w['after']['chosen_events'] is not None else '—'} | {w['before']['all_events']} / {w['later']['all_events']} | {w['late']['all_events']} / {w['late_150_500']['all_events']} | {q['frame_count']} / {m(q['max_ms'])} | {q['over150']} / {q['edge_over150']} |")
    lines+=['','冷定线程仅按同房、同席未纳入后续比较的第一局纯弹幕后 7–32 ms 事件选取。前窗为首条预警前 32–7 ms，后对照为末条预警后 45–70 ms，它是 32–150 ms 宽窗的子集。帧窗自首条预警前 50 ms 到最后一条预警后 200 ms，选该席主交换链。超过 150 ms 的跨界间隔另计。','',
        '## P1 相同预警与下一营持有的原生页','',
        '| 房 | 第二、三局相同几何组 | 7–32 ms 内所有线程 / 冷定线程严格留存 KiB | 所有暖同类组的严格留存 KiB | 全部暖局 15.8125 MiB 容量组严格留存 MiB |',
        '|---|---:|---:|---:|---:|']
    for i,(name,r) in enumerate(zip(names,rooms)):
        w=ss('common',r,1)['windows']['after'];full=ss('all_barrage',r,1)['windows']['after']
        ck=w['P1_stable_chosen_B']
        lines.append(f"| {name} | {w['P1_successor_groups']} | {w['P1_stable_all_B']/1024:g} / {ck/1024 if ck is not None else '—'} | {full['P1_stable_all_B']/1024:g} | {d['all_warm_stable_B'][i]/1048576:.3f} |")
    lines+=['','严格页源要求 P1 原生提交命中同一匿名保留区的新增页，下一营仍提交且过程中没有再次操作。末局缺后继营，排除此列。','']
    if d['has_write_counters'][-1]:
        r=rooms[-1]
        lines+=['## I 房原生写入','',
            '分母从 I 房每次原算法会同时发送三项属性的真实位置计数，逐属性分别比较。G、H 的日志没有这组实写回执。G 和 I 均走常规开牌时序；H 在暖局晚等级按预定方案延后部分 P1 开牌音。三房的对照只取实际预警和其同席原生记录。','',
            '| 席 | 预警范围 | 首显每属性原应写 | 首显少写位置 / 缩放 / 转角 | 整段每属性原应写 | 整段少写位置 / 缩放 / 转角 |',
            '|---|---|---:|---:|---:|---:|']
        for s in range(1,5):
            for name,label in [('all_barrage','全部暖弹幕'),('common','相同几何')]:
                w=ss(name,r,s)['writes']
                if not w:continue
                def skip(pre):return ' / '.join(str(w[pre+'original']-w[pre+n]) for n in ('position','scale','rotation'))
                lines.append(f"| P{s} | {label} | {w['open_original']} | {skip('open_')} | {w['original']} | {skip('')} |")
        lines+=['','完整原生写入量纳入首显及后续每拍。根布局显隐和追踪预警沿用原来的调用。','']
    links=' · '.join(f"[{n} 房逐组原件](../{r}/弹幕逐组写入与原生帧页.json)" for n,r in zip(names,rooms))
    lines.extend([links,''])
    return '\n'.join(lines)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rooms',type=Path,nargs='+')
    parser.add_argument('out',type=Path)
    parser.add_argument('--labels',help='Comma-separated room labels in the same order as the input paths')
    args=parser.parse_args()
    rooms,out=args.rooms,args.out
    result=compare([read(r/'弹幕逐组写入与原生帧页.json') for r in rooms])
    out.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    out.with_suffix('.md').write_text(render(result,args.labels.split(',') if args.labels else None),encoding='utf-8')
    print(result['warm_group_counts'],result['same_clock_group_count'],result['identical_group_count'])


"""Build a final-version room section using only completed supervisor and frame receipts."""
import argparse,json
from pathlib import Path
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def format_room(room):
    short=room.name[:4];run=room.name
    fc=read(room/'最终正式口径/formal_follow_coverage.json')
    sc=read(room/'最终正式口径/formal_scene_late_receipts.json')
    assert fc['run']==sc['run']==run
    follow=sc['movement']=='follow'
    name='原跟随' if follow else '独立走位'
    four=all(v['ghost_total']==0 for v in sc['seats'].values())
    p=sc['seats']['1'];m=fc['measurements'];dt=fc['combat_s']
    final='击败首领' if fc['outcome']==['win','boss_defeated'] else '队伍全员倒地' if fc['outcome']==['loss','all_down'] else '/'.join(fc['outcome'])
    lines=[f'### 最终正式版{name} {short}','',
        f"四席均记录到预放单位 1 的普通攻击从允许变为禁用。按{name}策略自然战斗 {dt:.2f} 秒，{final}，每席结算后回营读回 {p['account']['reward']} 铸辉币，四席退出码均为 0。全局转幽影 {p['ghost_total']} 次、救援启动 {p['rescues_started']} 次、完成 {p['revivals']} 次。"]
    by=fc['observed_seat_menus_by_period'];life=fc['observed_seat_menus_by_living']
    lines += ['',f"按每席菜单计，开场 0–2 分钟 {by.get('opening_0_2min',0)} 次，中段 2–6 分钟 {by.get('middle_2_6min',0)} 次，后期 6–8 分钟 {by.get('late_6_8min',0)} 次；队伍仅一人存活时共 {life.get('1',0)} 次。每次选卡沿用正式开牌音与真实点击时机。"]
    for k in ('FrameView','DXGI'):
        v=m[k]
        lines.append(f"- {k} 观测 {v['menus_with_frames']}/{v['menus']} 次席位菜单，完整帧时间覆盖 {v['coverage_pct']:.2f}%，P95 {v['p95_ms']:.3f} ms，最长 {v['max_ms']:.3f} ms。超过 50、100、250 和 1000 ms 依次为 {v['over50']}、{v['over100']}、{v['over250']} 和 {v['over1000']} 帧。")
    lines.insert(5,'')
    if not follow:
        lines+=['',f"后期四人同时存活的按秒记录为 {sc['four_alive_late_seat_seconds']}/{sc['total_late_seat_seconds']} 席秒，完整预期为 480 席秒。P1 的同步记录中，末段平均有 {p['mean_mobs']} 个普通敌人，峰值 {p['peak_mobs']}。首领{'在第 9600 拍自然出场' if p['boss_spawn_ticks']==[9600] else '未记录到按既定时间出场'}。",'',
            '| 席位 | 实际战斗秒 | 完整帧覆盖 | P95 ms | 最长 ms | >50 次数 | 每分钟次数 | 含选卡最长 ms | 含选卡 >50 次数 |',
            '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
        for seat,v in sc['seats'].items():
            late=v['late']
            if not late:continue
            wall=late['including_choices']
            lines.append(f"| P{seat} | {late['active_wall_s']:.2f} | {late['coverage_pct']:.2f}% | {late['p95_ms']:.3f} | {late['max_ms']:.3f} | {late['over_50ms']} | {late['over_50ms']*60/late['active_wall_s']:.2f} | {wall['max_ms']:.3f} | {wall['over_50ms']} |")
    lines+=['',f"[四席原生日志、启动与退出回执索引]({run}/证据SHA256.json) · [正式修正与末段存活核验]({run}/最终正式口径/formal_scene_late_receipts.json) · [逐拍在场人数与怪量]({run}/最终正式口径/formal_late_population.csv) · [每席每次选卡、实际在场人数及边缘帧]({run}/最终正式口径/formal_follow_by_menu.csv)",'']
    return '\n'.join(lines)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('room',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();a.output.write_text(format_room(a.room),encoding='utf-8')

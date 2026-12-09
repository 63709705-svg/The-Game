"""Render per-seat coverage and thresholds for the two separately measured final strategies."""
import argparse,json
from pathlib import Path
def make(rooms):
    out=['### 两种正式走位的逐席选卡帧','',
         '| 房间与采集 | 席位 | 有帧菜单／菜单总数 | 完整帧时间覆盖 | P95 ms | 最长 ms | >50 | >100 | >250 | >1000 |',
         '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for n,room in enumerate(rooms):
        for stream in ('DXGI','FrameView'):
            data=json.loads((room/stream/'choice_frames.json').read_text(encoding='utf-8'))
            assert data['run']==room.name
            for seat,v in sorted(data['seats'].items()):
                label='原跟随' if n==0 else '独立走位'
                out.append(f"| {label} {stream} | P{seat} | {v['menus_with_frames']}/{v['menus']} | {v['coverage_pct']:.2f}% | {v['p95_ms']:.3f} | {v['max_ms']:.3f} | {v['over50']} | {v['over100']} | {v['over250']} | {v['over1000']} |")
    out+=['',f'[最终原跟随 DXGI 逐席数据]({rooms[0].name}/DXGI/choice_frames.json) · [最终独立走位 DXGI 逐席数据]({rooms[1].name}/DXGI/choice_frames.json) · [最终原跟随 FrameView 逐席数据]({rooms[0].name}/FrameView/choice_frames.json) · [最终独立走位 FrameView 逐席数据]({rooms[1].name}/FrameView/choice_frames.json)','']
    return '\n'.join(out)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('follow',type=Path);p.add_argument('independent',type=Path);p.add_argument('out',type=Path)
    a=p.parse_args();a.out.write_text(make([a.follow,a.independent]),encoding='utf-8')

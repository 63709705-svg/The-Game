"""Preserve the completed first cycle of a failed room without reporting a completed stress run."""
import argparse
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from 复核坐标版四席 import analyze,decode,describe,read,save,study


def main(room,output):
    perf=room/'performance'
    ex=read(perf/'seat_exits.json')['seats']
    assert ex['4']['code_before_job_cleanup']==0xc0000374
    frames=decode(room,output/'DXGI',early_exit=True)
    existing=output/'逐局逐席原生帧时.json'
    a=read(existing) if existing.exists() else analyze(room,output,output/'DXGI',last_round=1)
    assert a['room']==room.name and len(a['cycles'])==1 and a['cycles'][0]['cycle']==1
    summary=output/'中止房选卡原生栈与帧.json'
    b=read(summary) if summary.exists() else study(room,frames,output/'DXGI')
    assert b['run']==room.name and b['vm_complete']
    if not summary.exists():
        save(summary,b)
    md=['# 中止房首局选卡','',
       '本房在第二局中止。P4 在主管清理前退出，返回 0xC0000374；当时 P1–P3 仍在运行，随后由主管清场，余留进程为 0。'
       '该房未完成 30 分钟长压，第二局没有完整结算和下一次回营。以下数据只覆盖所有四席均已完成的首局及其第一次回营。'
       '[进程退出码](performance/seat_exits.json) · [主管回执](playtest-supervisor.log)','',
       '| 首局席位 | 真实可选窗 | 完整帧数 | >150 ms 帧数 | 最大 ms | 出现长帧的奖励与实测 ms |',
       '|---|---:|---:|---:|---:|---|']
    for seat in '1234':
        assert (perf/'party-soak-camp-regions'/f'P{seat}_camp1.json').is_file()
        ws=[w for w in a['cycles'][0]['local_windows'] if w['seat']==seat]
        d=describe(ws)
        slow='、'.join(f"{w['batch']} {w['max_ms']:.4f}" for w in ws if w['inside_over_150'])
        md.append(f"| P{seat} | {d['windows']} | {d['complete_frames']} | {d['whole_slow']} | {d['whole_max']:.4f} | {slow or '—'} |")
    md.extend(['','四席均有首局完成后的同点营地快照。完整首局独立解算，硬件可选区间从本席 cards_visible 到首次 touch_begin。解码后的原生帧序列与未完成的第二局原日志均保留。'
               '[首局逐窗](逐局逐席原生帧时.json) · [局内采样](中止房选卡原生栈与帧.json) · [原生帧质量](DXGI/dxgi_capture_quality.json)'])
    (output/'中止房首局与首次回营.md').write_text('\n'.join(md)+'\n',encoding='utf8')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('room',type=Path)
    p.add_argument('output',type=Path)
    a=p.parse_args()
    main(a.room,a.output)

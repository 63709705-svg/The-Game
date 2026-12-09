"""Draw the longest card pause using actual QPC frame submissions from all four seats."""
import csv
import json
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent
ROOM = OUT.parent / 'ab9b788685574cfdb6076bf16f11a189'


def get_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def font(size, bold=False):
    face = 'msyhbd.ttc' if bold else 'msyh.ttc'
    return ImageFont.truetype(str(Path(os.environ['WINDIR']) / 'Fonts' / face), size)


def main():
    paired = get_json(ROOM / '最终正式口径' / 'final_positive_join.json')
    hit = max(paired['positive_frames'], key=lambda f: f['ms'])
    seat = int(hit['seat'])
    seats = get_json(ROOM / 'performance' / 'seat_processes.json')
    assert seats['run'] == paired['run'] and seats['seats'][str(seat)]['pid'] == hit['pid']
    qpc_hz = get_json(ROOM / 'performance' / 'frame_capture.json')['clock_start']['frequency_hz']
    pids = {s['pid']: int(i) for i,s in seats['seats'].items()}
    focus = sorted(pids.values())
    with (ROOM/'DXGI'/'choice_windows.csv').open(encoding='utf-8-sig', newline='') as f:
        menu, = [r for r in csv.DictReader(f) if int(r['tick']) == hit['tick'] and int(r['seat']) == seat]
    opened = float(menu['open_qpc'])
    assert abs((hit['a']-opened)*1000 - hit['after_open_ms']) <= 0.005
    end = round(hit['b']*qpc_hz)
    start = round(hit['a']*qpc_hz)
    click = hit['b'] + hit['click_after_end_ms']/1000
    assert hit['b'] < click <= float(menu['close_qpc'])
    assert abs((end-start)*1000/qpc_hz-hit['ms']) < .001
    lo, hi = -.22, 2.32
    frames = {i: [] for i in focus}
    with (ROOM/'DXGI'/'dxgi_frames.csv').open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            q, pid = int(row['QpcTime']), int(row['ProcessId'])
            if lo <= q/qpc_hz-opened <= hi and pid in pids:
                frames[pids[pid]].append(q)
    counts = {i: sum(start < q < end for q in qs) for i,qs in frames.items()}
    assert all(counts[int(i)] == n for i,n in hit['peer_frame_submits'].items())
    assert counts[seat] == 0 and start in frames[seat] and end in frames[seat]

    img = Image.new('RGB', (1420,640), '#ffffff')
    draw = ImageDraw.Draw(img)
    ink, faint, muted, teal, warm = '#1C2B36', '#D9E1E4', '#485C69', '#176476', '#AA4717'
    x0,x1 = 115,1348
    def x(seconds):
        return round(x0 + (seconds-lo)/(hi-lo)*(x1-x0))
    draw.text((52,33), f'四人选卡时，P{seat} 的两次画面提交相隔 {hit["ms"]/1000:.3f} 秒',
              font=font(40,True),fill=ink)
    draw.text((55,100), f'四人均存活  ·  战斗拍 {hit["tick"]}  ·  每条短线代表一个客户端发起一次 DXGI Present',
              font=font(23),fill=muted)
    chart_top,chart_bottom=164,439
    t0,t1 = hit['a']-opened,hit['b']-opened
    sx,ex = x(t0),x(t1)
    draw.rectangle((sx,chart_top,ex,chart_bottom),fill='#FFF3E8')
    for i in focus:
        cy=chart_top+38+(i-1)*65
        draw.text((49,cy),f'P{i}',font=font(24,True),fill=warm if i==seat else ink,anchor='lm')
        draw.line((x0,cy,x1,cy),fill=faint,width=1)
        for q in frames[i]:
            xx=x(q/qpc_hz-opened)
            draw.line((xx,cy-11,xx,cy+11),fill=warm if i==seat else teal,width=2)
        if i==seat:
            label=f'{hit["ms"]:.3f} ms 无新提交'
            w=draw.textlength(label,font=font(21,True))
            middle=(sx+ex)//2
            draw.rectangle((middle-w/2-8,cy-18,middle+w/2+8,cy+18),fill='#FFF3E8')
            draw.text((middle,cy),label,font=font(21,True),fill=warm,anchor='mm')
    for mark in (0, .5, 1, 1.5, 2):
        pos=x(mark)
        draw.line((pos,chart_bottom,pos,chart_bottom+7), fill=muted,width=2)
        draw.text((pos,chart_bottom+12),f'{mark:g}',font=font(20),fill=muted,anchor='mt')
    draw.line((x0,chart_bottom,x1,chart_bottom),fill=muted,width=1)
    draw.text((x1,chart_bottom+46),'相对 P2 本地菜单暂停的时间（秒）',
              font=font(20),fill=muted,anchor='rt')
    for t in (t0,t1):
        draw.line((x(t),chart_top-3,x(t),chart_bottom),fill='#D99563',width=1)
    layout=t0*1000-hit['after_layout_ms']
    draw.text((55,523),f'P2 时间顺序    布局返回 +{layout:.1f} ms     间隔开始 +{t0*1000:.1f} ms'
              f'     恢复提交 +{t1*1000:.1f} ms     原生点卡 +{(click-opened)*1000:.1f} ms',
              font=font(21),fill=ink)
    other='、'.join(f'P{i} {counts[i]} 次' for i in focus if i!=seat)
    draw.text((55,571),f'同一间隔内的旁席提交    {other}。当时 P2 在后台，显示器上实际可见的停顿另见前台样本。',
              font=font(20),fill=muted)
    img.save(OUT / '四席选卡逐帧时间线.png')
    print('Validated DXGI timeline', counts, 'game tick', hit['tick'])


if __name__ == '__main__':
    main()


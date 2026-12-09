"""Draw the two camp-memory comparisons from the archived Windows observations."""
import csv
import math
import os
from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont

SERIES = (
    ("原建怪", "逐只新建", "#544659", "circle"),
    ("普通怪复用", "普通怪复用", "#0072A5", "square"),
    ("复用与宿主修正", "复用＋监听宿主修正", "#AD5716", "triangle"),
)

def read_camps(source):
    values = {label: {} for label, _, _, _ in SERIES}
    with source.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            cycle = int(row["cycle"])
            series = values[row["label"]]
            if cycle in series:
                raise ValueError("duplicate camp")
            series[cycle] = float(row["private_MiB"])
    if any(sorted(data) != list(range(11)) for data in values.values()):
        raise ValueError("expected eleven measured camp windows per group")
    return values

def font(size, bold=False):
    name = "msyhbd.ttc" if bold else "msyh.ttc"
    return ImageFont.truetype(str(Path(os.environ["WINDIR"])/"Fonts"/name), size)

def marker(draw, x, y, color, shape, radius=6):
    box = (x-radius, y-radius, x+radius, y+radius)
    if shape == "circle":
        draw.ellipse(box, fill="white", outline=color, width=3)
    elif shape == "square":
        draw.rectangle(box, fill="white", outline=color, width=3)
    else:
        points = [(x,y-radius-2),(x+radius+1,y+radius),(x-radius-1,y+radius)]
        draw.polygon(points, fill="white")
        draw.line(points+[points[0]], fill=color, width=3, joint="curve")

def panel(draw, values, first, bounds, title):
    left, top, right, bottom = bounds
    draw.text((left-4,top-89), title, fill="#162C39", font=font(30,True))
    draw.text((left-4,top-42), "私有内存变化（MiB）", fill="#536470", font=font(19))
    series = {label: [round(data[c]-data[first],9) for c in range(first,11)]
              for label, data in values.items()}
    points = [value for curve in series.values() for value in curve]
    span = max(max(points)-min(points),1)
    raw_step = span/4
    scale = 10**math.floor(math.log10(raw_step))
    step = next(step*scale for step in (1,2,2.5,5,10) if step*scale >= raw_step)
    low, high = math.floor(min(points)/step)*step, math.ceil(max(points)/step)*step
    if low == high: high = low + step
    y = lambda value: bottom-(value-low)*(bottom-top)/(high-low)
    x = lambda c: left+(c-first)*(right-left)/(10-first)
    for i in range(1+round((high-low)/step)):
        tick = low+i*step
        draw.line((left,y(tick),right,y(tick)), fill="#A8B2B9" if tick==0 else "#D4DEE3", width=2)
        draw.text((left-13,y(tick)), f"{tick:g}", fill="#52616B", font=font(18), anchor="rm")
    for c in range(first,11):
        draw.text((x(c), bottom+11), str(c), fill="#455662", font=font(19), anchor="mt")
    draw.text(((left+right)/2,bottom+43), "回营次数", fill="#536470", font=font(19), anchor="mt")
    for label, _, color, shape in SERIES:
        curve = series[label]
        trace = [(x(c),y(value)) for c,value in zip(range(first,11), curve)]
        draw.line(trace, fill=color, width=4, joint="curve")
        for px,py in trace:
            marker(draw,px,py,color,shape)
    return [series[label][-1] for label,_,_,_ in SERIES]

def render(source, output):
    measured = read_camps(source)
    image = Image.new("RGB", (1500,785), "white")
    draw = ImageDraw.Draw(image)
    draw.text((47,27),"连续十局回营后的私有内存",fill="#162C39",font=font(45,True))
    draw.text((48,96),"同一台机器，每组独立启动一个客户端并连续完成十局。每次回营静置十秒，取末四秒的中位数。",fill="#465B67",font=font(22))
    for pos,(_,name,color,shape) in zip((50,330,610),SERIES):
        draw.line((pos,163,pos+41,163),fill=color,width=4)
        marker(draw,pos+20,163,color,shape)
        draw.text((pos+53,162),name,fill="#263F4D",font=font(23),anchor="lm")
    left_values=panel(draw,measured,1,(108,300,704,631),"从第 1 次回营算起")
    right_values=panel(draw,measured,6,(850,300,1445,631),"从第 6 次回营算起")
    for left,values in ((52,left_values),(800,right_values)):
        draw.text((left,737),"第 10 次",fill="#435562",font=font(20),anchor="lm")
        for i,value in enumerate(values):
            draw.text((left+107+166*i,737),f"{value:+.3f} MiB",fill=SERIES[i][2],font=font(19,True),anchor="lm")
    image.save(output, format="PNG",optimize=True)
    return left_values,right_values

if __name__ == "__main__":
    location = Path(__file__).resolve().parent
    source = Path(sys.argv[1]) if len(sys.argv)>1 else location/"三组逐局实测.csv"
    target = Path(sys.argv[2]) if len(sys.argv)>2 else location/"三组回营私有内存.png"
    print(render(source,target))


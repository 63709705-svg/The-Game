"""Compare the two sides of each projected warning lane with its unmodified local PNG."""
import argparse
import json
import math
from pathlib import Path
from PIL import Image


def score(image,segment,viewport):
    w,h=image.size
    vw,vh=viewport
    a,b,c,d=map(float,segment.split(','))
    x1,y1,x2,y2=a*w/vw,h-b*h/vh,c*w/vw,h-d*h/vh
    steps=math.ceil(math.dist((x1,y1),(x2,y2))/8)
    tested=hits=0
    for i in range(1,steps):
        t=i/steps
        x,y=round(x1+(x2-x1)*t), round(y1+(y2-y1)*t)
        if x<5 or x>=w-5 or y<91 or y>=h-43 or x<175 and y>h-174 or x>w-250 and y<165: continue
        tested+=1
        nearby=(image.getpixel((x+ox,y+oy)) for ox in range(-4,5) for oy in range(-4,5) if ox*ox+oy*oy<=16)
        if any(max(abs(r-255),abs(g-158),abs(b-44))<=24 for r,g,b in nearby):
            hits+=1
    return {'tested':tested,'amber_hits':hits,'ratio':round(hits/tested,3) if tested else None}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('room',type=Path)
    args=p.parse_args()
    rows=json.loads((args.room/'双端独立复算.json').read_bytes())['projections']
    result={}
    for r in rows:
        if not r['mark'].startswith('fan_warn'): continue
        src,=args.room.glob(f"*p{r['seat']}_{r['mark']}.png")
        with Image.open(src) as im:
            sides=[score(im.convert('RGB'),s,(int(r['width']),int(r['height']))) for s in r['points'].split('|')[1:]]
        result.setdefault(src.name,{})[r['key']]=sides
    assert len(result)==4
    print(json.dumps(result,indent=2,ensure_ascii=False))


if __name__=='__main__': main()


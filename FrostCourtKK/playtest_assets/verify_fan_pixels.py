"""Cross-check the five native warning lanes against the original per-client PNG."""
import argparse
import csv
from pathlib import Path
import re
from PIL import Image,ImageFilter
import math


def measure(path,records):
    image=Image.open(path).convert("RGB")
    width,height=image.size
    # Match the authored orange, including 8-bit render-target rounding.
    mask=Image.new("L",image.size)
    mask.putdata([255 if r>=250 and abs(g-158)<=4 and abs(b-44)<=4 else 0
                  for r,g,b in image.get_flattened_data()])
    nearby=mask.filter(ImageFilter.MaxFilter(19)).load()
    result=[]
    projected=[]
    for record in records:
        sx,sy=width/int(record["width"]),height/int(record["height"])
        for edge in record["points"].split("|"):
            x,y,tx,ty=map(float,edge.split(","))
            projected.append((x*sx,height-y*sy,tx*sx,height-ty*sy))
    def away_from_all_lines(x,y):
        for a,b,c,d in projected:
            dx,dy=c-a,d-b
            frac=max(0,min(1,((x-a)*dx+(y-b)*dy)/max(.0001,dx*dx+dy*dy)))
            if (x-a-frac*dx)**2+(y-b-frac*dy)**2<24**2:
                return False
        return True
    for record in records:
        sx,sy=width/int(record["width"]),height/int(record["height"])
        edges=[list(map(float,edge.split(","))) for edge in record["points"].split("|")]
        assert record["hud_visible"]=="1" and len(edges)==11
        for index,(x,y,tx,ty) in enumerate(edges,1):
            x,tx=x*sx,tx*sx
            y,ty=height-y*sy,height-ty*sy
            dx,dy=tx-x,ty-y
            length=math.hypot(dx,dy)
            samples=hits=controls=control_hits=0
            if length>=1:
                nx,ny=-dy/length,dx/length
                steps=max(2,round(length/6))
                for i in range(1,steps):
                    xx,yy=x+dx*i/steps,y+dy*i/steps
                    if not (20<=xx<width-20 and 20<=yy<height-20):
                        continue
                    samples+=1
                    hits+=nearby[round(xx),round(yy)]>0
                    # Avoid treating a parallel boundary of the same or adjacent lane as background.
                    for offset in (-48,48):
                        cx,cy=xx+offset*nx,yy+offset*ny
                        if 12<=cx<width-12 and 12<=cy<height-12 and away_from_all_lines(cx,cy):
                            controls+=1
                            control_hits+=nearby[round(cx),round(cy)]>0
            result.append(dict(seat=record["seat"],lane=record["lane"],edge=index,
                samples=samples,orange_centerline=hits,control_samples=controls,control_orange=control_hits,
                image_width=width,image_height=height,view_width=record["width"],view_height=record["height"]))
    return result


def verify(run,captures,out):
    rows=[]
    for log in sorted(run.glob("lua_player??_*.log")):
        labels=[]
        with log.open(encoding="utf-8",errors="replace") as source:
            for line in source:
                if "event=OVERLAP_FAN_PIXELS " in line:
                    labels.append(dict(re.findall(r"(\w+)=([^\s]+)",line)))
        assert len(labels)==5 and len({r["lane"] for r in labels})==5 and len({r["tick"] for r in labels})==1
        image=captures/labels[0]["file"]
        rows.extend(measure(image,labels))
    assert len(rows)==4*5*11
    with out.open("w",encoding="utf-8-sig",newline="") as dst:
        writer=csv.DictWriter(dst,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for seat in ("1","2","3","4"):
        lanes=sorted({r["lane"] for r in rows if r["seat"]==seat},key=int)
        for lane in lanes:
            parts=[r for r in rows if r["seat"]==seat and r["lane"]==lane and int(r["edge"])<=3]
            n=sum(r["samples"] for r in parts)
            h=sum(r["orange_centerline"] for r in parts)
            controls=sum(r["control_samples"] for r in parts)
            ch=sum(r["control_orange"] for r in parts)
            print("seat",seat,"lane",lane,"samples",n,"matches",h,"fraction",
                  round(h/n,3) if n else "-", "control",round(ch/controls,3) if controls else "-")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("captures",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    verify(args.run,args.captures,args.out)

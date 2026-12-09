"""Measure the seven-tooth wheel, orange/red direction tooth and the native lock indicator in both views."""
from pathlib import Path
from hashlib import sha256
from PIL import Image,ImageChops
import argparse
import json
import math
import re

RIM,TOOTH,HOT,HUB,LOCK=(166,211,232),(250,183,97),(251,113,92),(91,109,147),(223,133,212)
STAGES=("expansion_level_22","expansion_level_23","idle","spin","dash","ended")


def mask(im,color):
    a=[ch.point([255 if abs(n-v)<=2 else 0 for n in range(256)]) for ch,v in zip(im.split(),color)]
    return ImageChops.darker(a[0],ImageChops.darker(a[1],a[2]))


def sample(img,x,y,r):
    x,y=round(x),round(y)
    return img.crop((x-r,y-r,x+r+1,y+r+1)).histogram()[255]


def measure(im,row):
    masks={c:mask(im,c) for c in (RIM,TOOTH,HOT,HUB,LOCK)}
    whole={str(c):v.histogram()[255] for c,v in masks.items()}
    data=dict(tick=int(row["tick"]),age=int(row["age"]),angle=int(row["angle"]),whole_frame_pixels=whole)
    if row["shown"]=="0":
        assert all(masks[c].histogram()[255]<6 for c in (TOOTH,HOT,LOCK)),whole
        return data
    def xy(x,y):return float(row[x])*im.width/float(row["width"]),im.height-float(row[y])*im.height/float(row["height"])
    c,b,t,l=xy("x","y"),xy("bx","by"),xy("tx","ty"),xy("lx","ly")
    s=float(row["size"])*im.width/float(row["width"])
    radius=math.ceil(s)+3
    wheel={str(clr):sample(masks[clr],*c,radius) for clr in (RIM,TOOTH,HOT,HUB)}
    hot=sample(masks[HOT],(t[0]+b[0])/2,(t[1]+b[1])/2,4)
    lock=sample(masks[LOCK],*l,15)
    assert hot>=2 and lock>=8 and wheel[str(RIM)]>=12 and wheel[str(TOOTH)]>=8 and wheel[str(HUB)]>=3,(row,wheel,hot,lock)
    data.update(center_px=c,marked_tooth_root_px=b,marked_tooth_tip_px=t,reticle_px=l,
                wheel_region_pixels=wheel,marked_tooth_midpoint_pixels=hot,reticle_pixels=lock)
    return data


def main(room):
    seats={}
    for seat in (1,2):
        events={}
        for line in next(room.glob(f"lua_player0{seat}_*.log")).read_text("utf8").splitlines():
            if "event=BUZZSAWCHECK_SCREEN " in line:
                e=dict(re.findall(r"(\w+)=([^\s]+)",line))
                assert e["run"]==room.name and int(e["viewer"])==seat and e["stage"] not in events
                events[e["stage"]]=e
        assert set(events)==set(STAGES[2:])
        frames={}
        for stage in STAGES:
            p=room/f"buzzsaw_{room.name}_p{seat}_{stage}.png"
            with Image.open(p) as im:
                assert im.size==(1280,720)
                f=dict(file=p.name,sha256=sha256(p.read_bytes()).hexdigest())
                if stage in events:f.update(measure(im.convert("RGB"),events[stage]))
            frames[stage]=f
        assert frames["spin"]["angle"]!=frames["dash"]["angle"] and math.dist(frames["spin"]["center_px"],frames["dash"]["center_px"])>22
        seats[seat]=frames
    (room/"画面复核.json").write_text(json.dumps(dict(run=room.name,rim_rgb=RIM,tooth_rgb=TOOTH,accent_rgb=HOT,hub_rgb=HUB,
        reticle_rgb=LOCK,channel_tolerance=2,seats=seats),ensure_ascii=False,indent=2)+"\n","utf8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("room",type=Path);main(p.parse_args().room)

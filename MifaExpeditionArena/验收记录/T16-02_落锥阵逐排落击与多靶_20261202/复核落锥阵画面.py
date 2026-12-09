"""Cross-check every active row's ground markers and airborne/landed shafts in both native screenshots."""
from pathlib import Path
import argparse
import json
import re
from hashlib import sha256
from PIL import Image,ImageChops

FALL=(136,180,231)
STRIKE=(255,199,103)
TIP=(236,249,226)
STAGES=("expansion_level_22","expansion_level_23","idle","first","last","ended")


def mask(im,color):
    ch=[part.point([255 if abs(v-n)<=2 else 0 for v in range(256)]) for part,n in zip(im.split(),color)]
    return ImageChops.darker(ch[0],ImageChops.darker(ch[1],ch[2]))


def near(m,x,y,r=3):
    x,y=round(x),round(y)
    return m.crop((x-r,y-r,x+r+1,y+r+1)).histogram()[255]


def measure(im,e):
    masks={s:mask(im,c) for s,c in (("fall",FALL),("impact",STRIKE),("tip",TIP))}
    rgb={s:m.histogram()[255] for s,m in masks.items()}
    result=dict(tick=int(e["tick"]),age=int(e["age"]),frame_pixels=rgb)
    if e["shown"]=="0":
        assert e["markers"]=="-" and rgb["impact"]<10 and rgb["fall"]<10,rgb
        return result
    w,h=float(e["width"]),float(e["height"])
    def xy(x,y):
        return x*im.width/w,im.height-y*im.height/h
    items=[]
    for mark in e["markers"].split("/"):
        row,lane,stage,*s=mark.split(",");bx,by,tx,ty,hx,hy=map(float,s)
        b=xy(bx,by);tip=xy(tx,ty);head=xy(hx,hy)
        ink=masks[stage];middle=((tip[0]+head[0])/2,(tip[1]+head[1])/2)
        ground=near(ink,*b,5);shaft=near(ink,*middle,4)
        items.append(dict(row=int(row),lane=int(lane),stage=stage,ground_px=b,tip_px=tip,head_px=head,
                          ground_color_pixels=ground,shaft_color_pixels=shaft,tip_color_pixels=near(masks["tip"],*tip,5)))
    if e["stage"]=="first":
        assert [(i["row"],i["stage"]) for i in items]==[(r,"impact" if r==1 else "fall") for r in (1,2,3) for _ in (1,2,3)]
    else:assert [(i["row"],i["stage"]) for i in items]==[(3,"impact")]*3
    assert all(i["ground_color_pixels"]>0 and i["shaft_color_pixels"]>0 for i in items),(e["viewer"],e["stage"],items)
    result["markers"]=items
    return result


def main(room):
    seats={}
    for seat in (1,2):
        events={}
        for line in next(room.glob(f"lua_player0{seat}_*.log")).read_text("utf8").splitlines():
            if "event=BARRAGECHECK_SCREEN " in line:
                e=dict(re.findall(r"(\w+)=([^\s]+)",line))
                assert e["run"]==room.name and int(e["viewer"])==seat and e["stage"] not in events
                events[e["stage"]]=e
        assert set(events)==set(STAGES[2:])
        frames={}
        for stage in STAGES:
            p=room/f"barrage_{room.name}_p{seat}_{stage}.png"
            with Image.open(p) as im:
                assert im.size==(1280,720)
                entry=dict(file=p.name,sha256=sha256(p.read_bytes()).hexdigest())
                if stage in events:entry.update(measure(im.convert("RGB"),events[stage]))
            frames[stage]=entry
        seats[seat]=frames
    (room/"画面复核.json").write_text(json.dumps(dict(run=room.name,fall_rgb=FALL,impact_rgb=STRIKE,tip_rgb=TIP,
        channel_tolerance=2,seats=seats),ensure_ascii=False,indent=2)+"\n","utf8")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("room",type=Path)
    main(parser.parse_args().room)

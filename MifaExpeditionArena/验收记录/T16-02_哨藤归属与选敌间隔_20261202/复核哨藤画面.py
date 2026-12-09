"""Locate both rooted plants, owning-seat flowers and the two segments of each attack in native PNGs."""
from pathlib import Path
from hashlib import sha256
import argparse
import json
import math
import re
from PIL import Image,ImageChops

LEAF,STEM,LASH=(106,219,127),(68,147,103),(212,233,141)
BLOOM=((255,166,108),(151,195,255))
STAGES=("expansion_level_22","expansion_level_23","idle","rooted","retarget","ended")


def mask(im,color):
    ch=[c.point([255 if abs(i-v)<=2 else 0 for i in range(256)]) for c,v in zip(im.split(),color)]
    return ImageChops.darker(ch[0],ImageChops.darker(ch[1],ch[2]))


def count(mask,x,y,r):
    x,y=round(x),round(y)
    return mask.crop((x-r,y-r,x+r+1,y+r+1)).histogram()[255]


def measure(im,trace):
    masks={c:mask(im,c) for c in (LEAF,STEM,LASH,*BLOOM)}
    result=dict(tick=int(trace["tick"]),whole_frame_pixels={str(c):m.histogram()[255] for c,m in masks.items()})
    if trace["markers"]=="-":
        assert all(masks[c].histogram()[255]<6 for c in (LEAF,LASH,*BLOOM)),result
        return result
    def xy(x,y):return float(x)*im.width/int(trace["width"]),im.height-float(y)*im.height/int(trace["height"])
    plants=[]
    for mark in trace["markers"].split("/"):
        s,age,bx,by,cx,cy,target,mx,my,tx,ty=mark.split(",")
        seat=int(s);base=xy(bx,by);head=xy(cx,cy);mid=xy(mx,my);end=xy(tx,ty)
        root_size=math.dist(base,head);fx,fy=head
        bloom=count(masks[BLOOM[seat-1]],fx,fy,6)
        leaf=count(masks[LEAF],(base[0]+fx)/2,(base[1]+fy)/2,max(12,math.ceil(root_size*.75)))
        stem=count(masks[STEM],(base[0]+fx)/2,(base[1]+fy)/2,max(10,math.ceil(root_size*.6)))
        assert bloom>=4 and leaf>=8 and stem>=3,(trace,seat,bloom,leaf,stem)
        arms=[]
        for a,b in ((head,mid),(mid,end)):
            samples=[count(masks[LASH],a[0]+k*(b[0]-a[0]),a[1]+k*(b[1]-a[1]),4) for k in (.2,.35,.5,.65,.8)]
            assert sum(v>0 for v in samples)>=4,(seat,trace["stage"],a,b,samples)
            arms.append(samples)
        plants.append(dict(seat=seat,age=int(age),target=int(target),base_px=base,flower_px=head,bend_px=mid,
            enemy_px=end,seat_flower_pixels=bloom,leaf_pixels=leaf,stem_pixels=stem,lash_samples_per_segment=arms))
    assert [p["seat"] for p in plants]==[1,2]
    result["plants"]=plants
    return result


def main(room):
    seats={}
    for seat in (1,2):
        events={}
        for line in next(room.glob(f"lua_player0{seat}_*.log")).read_text("utf8").splitlines():
            if "event=VINECHECK_SCREEN " in line:
                e=dict(re.findall(r"(\w+)=([^\s]+)",line))
                assert e["run"]==room.name and int(e["viewer"])==seat and e["stage"] not in events
                events[e["stage"]]=e
        assert set(events)==set(STAGES[2:])
        frames={}
        for stage in STAGES:
            p=room/f"vine_{room.name}_p{seat}_{stage}.png"
            with Image.open(p) as im:
                assert im.size==(1280,720)
                entry=dict(file=p.name,sha256=sha256(p.read_bytes()).hexdigest())
                if stage in events:entry.update(measure(im.convert("RGB"),events[stage]))
            frames[stage]=entry
        old,new=frames['rooted']['plants'],frames['retarget']['plants']
        assert old[0]['target']!=new[0]['target'] and old[1]['target']==new[1]['target']
        seats[seat]=frames
    (room/"画面复核.json").write_text(json.dumps(dict(run=room.name,leaf_rgb=LEAF,stem_rgb=STEM,lash_rgb=LASH,
        flower_rgb=BLOOM,channel_tolerance=2,seats=seats),ensure_ascii=False,indent=2)+"\n","utf8")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("room",type=Path)
    main(parser.parse_args().room)

"""Compare both local projected road polylines with the original Y3 PNGs."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from PIL import Image,ImageChops

BED,STONE=(167,123,92),(226,183,210)
STAGES=("expansion_level_22","expansion_level_23","idle","trail","linger","ended")


def mask(image,color):
    channels=[c.point([255 if abs(i-v)<=2 else 0 for i in range(256)]) for c,v in zip(image.split(),color)]
    return ImageChops.darker(channels[0],ImageChops.darker(channels[1],channels[2]))


def measure(image,event):
    bed,stone=mask(image,BED),mask(image,STONE)
    w,h=int(event["width"]),int(event["height"])
    rgb={"bed_pixels":bed.histogram()[255],"stone_pixels":stone.histogram()[255]}
    if event["shown"]=="0":
        # Count decorative game pixels of the same brown shade separately from the paired road colors.
        assert rgb["stone_pixels"]<=2 and rgb["bed_pixels"]<25,rgb
        return rgb
    points=[]
    for item in event["path"].split("/"):
        x,y,tx,ty=map(float,item.split(","))
        points.append((x*image.width/w,image.height-y*image.height/h,tx*image.width/w,image.height-ty*image.height/h))
    visible=ImageChops.lighter(bed,stone)
    inside=0;measured=0
    for x,y,tx,ty in points:
        n=max(2,math.ceil(math.hypot(tx-x,ty-y)/3))
        for i in range(n):
            k=(i+.5)/n;sx,sy=round(x+k*(tx-x)),round(y+k*(ty-y))
            if 5<sx<image.width-5 and 5<sy<image.height-5:
                measured+=1
                inside+=visible.crop((sx-4,sy-4,sx+5,sy+5)).getbbox() is not None
    assert measured>28 and inside/measured>.87 and rgb["stone_pixels"]>=12 and rgb["bed_pixels"]>=60,(rgb,inside,measured)
    rgb.update(native_segments=len(points),stone_markers=int(event["stones"]),sample_count=measured,
               supported_samples=inside,trace_coverage=round(inside/measured,4),projected_start_px=points[0][:2],
               projected_end_px=points[-1][2:])
    return rgb


def main(room):
    by_seat={}
    for seat in (1,2):
        events={}
        for line in next(room.glob(f"lua_player0{seat}_*.log")).read_text("utf-8").splitlines():
            if "event=ROCKYROADCHECK_SCREEN " in line:
                e=dict(re.findall(r"(\w+)=([^\s]+)",line))
                assert e["run"]==room.name and int(e["viewer"])==seat
                events[e["stage"]]=e
        assert set(events)==set(STAGES[2:])
        frames={}
        for stage in STAGES:
            p=room/f"rockyroad_{room.name}_p{seat}_{stage}.png"
            with Image.open(p) as im:
                assert im.size==(1280,720)
                item=dict(file=p.name,sha256=sha256(p.read_bytes()).hexdigest())
                if stage in events:
                    item.update(age=int(events[stage]["age"]),**measure(im.convert("RGB"),events[stage]))
            frames[stage]=item
        by_seat[seat]=frames
    (room/"画面复核.json").write_text(json.dumps(dict(run=room.name,bed_rgb=BED,stone_rgb=STONE,
        channel_tolerance=2,seats=by_seat),ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("room",type=Path)
    main(p.parse_args().room)

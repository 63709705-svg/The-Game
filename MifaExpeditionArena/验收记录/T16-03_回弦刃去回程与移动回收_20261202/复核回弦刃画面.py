"""Verify both edges of the blade against the projected corners recorded in each viewport."""
import argparse
import json
import math
import re
from pathlib import Path
from PIL import Image, ImageChops


def segment_dist(p,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    fraction=max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)))
    return math.dist(p,(a[0]+dx*fraction,a[1]+dy*fraction))


def verify(room):
    result={}
    rgb=(255,143,164)
    for seat in (1,2):
        log=next(room.glob(f"lua_player{seat:02}_*.log"))
        stages={}
        for line in log.read_text("utf-8-sig").splitlines():
            if "event=RETURNCHECK_SCREEN " not in line:
                continue
            r=dict(re.findall(r"(\w+)=([^\s]+)",line))
            stage=r["stage"]
            assert r["run"]==room.name and int(r["viewer"])==seat and stage not in stages
            frame=f"returnblade_{room.name}_p{seat}_{stage}.png"
            with Image.open(room/frame) as im:
                assert im.size==(1280,720)
                masks=[c.point([255 if abs(n-v)<=2 else 0 for n in range(256)]) for c,v in zip(im.convert("RGB").split(),rgb)]
                mask=ImageChops.darker(masks[0],ImageChops.darker(masks[1],masks[2]))
            box=mask.getbbox()
            obs={"frame":frame,"colored_pixels":mask.histogram()[255],"bbox_exclusive":box}
            if stage in ("outbound","returning"):
                assert r["shown"]=="1" and obs["colored_pixels"]>=80
                def xy(k):
                    return float(r[k+"x"])*1280/float(r["width"]),720-float(r[k+"y"])*720/float(r["height"])
                a,b,k=xy("a"),xy("b"),xy("k")
                obs["projected_tips_and_elbow_px"]=[a,b,k]
                pixels=[(x+.5,y+.5) for x in range(box[0],box[2]) for y in range(box[1],box[3]) if mask.getpixel((x,y))]
                farthest=max(min(segment_dist(p,a,k),segment_dist(p,b,k)) for p in pixels)
                assert farthest<6, (seat,stage,farthest)
                obs["maximum_distance_to_projected_edge_px"]=round(farthest,3)
                errors=[]
                for tip in (a,b):
                    along=[(k[0]+(tip[0]-k[0])*i/10,k[1]+(tip[1]-k[1])*i/10) for i in range(2,9)]
                    error=max(min(math.dist(pos,p) for p in pixels) for pos in along)
                    assert error<4,(seat,stage,error)
                    errors.append(round(error,3))
                obs["maximum_sample_error_per_edge_px"]=errors
            else:
                assert stage in ("idle","ended") and r["shown"]=="0" and box is None
            stages[stage]=obs
        assert list(stages)==["idle","outbound","returning","ended"]
        result[f"p{seat}"]=stages
    return {"run":room.name,"rgb":rgb,"channel_tolerance":2,"seats":result}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    args=parser.parse_args()
    print(json.dumps(verify(args.room),ensure_ascii=False,indent=2))

"""Compare the bird in each native screenshot with that viewer's recorded projection."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from PIL import Image, ImageChops

WINGS = (199, 163, 255)
BEAK = (255, 207, 114)
ACTIVE = {"chase", "redirect"}
STAGES = ("expansion_level_19", "expansion_level_21", "idle", "chase", "redirect", "ended")


def color_mask(image, color):
    masks = [channel.point([255 if abs(n-level)<=2 else 0 for n in range(256)])
             for channel, level in zip(image.split(), color)]
    return ImageChops.darker(masks[0], ImageChops.darker(masks[1], masks[2]))


def matching(mask, box):
    left, top, right, bottom = box
    region = mask.crop(box)
    return [(left+x,top+y) for y in range(bottom-top) for x in range(right-left) if region.getpixel((x,y))]


def projected(log, image, x, y):
    return float(log[x])*image.width/float(log["width"]), image.height-float(log[y])*image.height/float(log["height"])


def measure_bird(log, image, wing_mask, beak_mask):
    mx,my = projected(log,image,"mx","my")
    tx,ty = projected(log,image,"tx","ty")
    fx,fy = tx-mx,ty-my
    length = math.hypot(fx,fy)
    reach = 2.1*length+6
    box = (max(0,math.floor(mx-reach)),max(0,math.floor(my-reach)),
           min(image.width,math.ceil(mx+reach)),min(image.height,math.ceil(my+reach)))
    wing = matching(wing_mask,box)
    assert len(wing)>=14,(log["stage"],"wing",len(wing))
    ux,uy=fx/length,fy/length
    sides=[-uy*(x-mx)+ux*(y-my) for x,y in wing]
    assert min(sides)<-2 and max(sides)>2,(log["stage"],"asymmetric wings",min(sides),max(sides))
    tip_pixels=matching(beak_mask,box)
    # Exclude scene pixels outside the beak's forward half-plane.
    tip_pixels=[(x,y) for x,y in tip_pixels if .42*length<=ux*(x-mx)+uy*(y-my)<=1.19*length
                and abs(-uy*(x-mx)+ux*(y-my))<4.5]
    assert len(tip_pixels)>=2,(log["stage"],"beak",len(tip_pixels))
    bx=sum(p[0] for p in tip_pixels)/len(tip_pixels); by=sum(p[1] for p in tip_pixels)/len(tip_pixels)
    predicted=(mx+.81*fx,my+.81*fy)
    error=math.dist((bx,by),predicted)
    assert error<5,(log["stage"],"beak projection error",error)
    return {"projected_center_px":[round(mx,2),round(my,2)],"projected_tip_px":[round(tx,2),round(ty,2)],
            "wing_pixels_in_region":len(wing),"beak_pixels_in_region":len(tip_pixels),
            "signed_wing_extent_px":[round(min(sides),2),round(max(sides),2)],
            "measured_beak_center_px":[round(bx,2),round(by,2)],"beak_center_error_px":round(error,2)}


def main(room):
    seats={}
    for seat in (1,2):
        logpath=next(room.glob(f"lua_player{seat:02}_*.log"))
        events={}
        for line in logpath.read_text(encoding="utf-8").splitlines():
            if "event=WINGSCHECK_SCREEN " in line:
                e=dict(re.findall(r"(\w+)=([^\s]+)",line))
                assert e["run"]==room.name and int(e["viewer"])==seat and e["stage"] not in events
                events[e["stage"]]=e
        assert set(events)==set(STAGES[2:])
        frames={}
        for stage in STAGES:
            p=room/f"wings_{room.name}_p{seat}_{stage}.png"
            with Image.open(p) as im:
                im=im.convert("RGB")
                assert im.size==(1280,720)
                entry={"file":p.name,"size_px":im.size,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()}
                if stage in events:
                    e=events[stage];mask=color_mask(im,WINGS)
                    entry.update(tick=int(e["tick"]),whole_frame_wing_pixels=mask.histogram()[255])
                    if stage in ACTIVE:
                        assert e["shown"]=="1"
                        entry.update(cast=int(e["cast"]),age=int(e["age"]),target=int(e["target"]),
                                     world_heading_degrees=float(e["angle"]),world_xy=[float(e["world_x"]),float(e["world_y"])])
                        entry.update(measure_bird(e,im,mask,color_mask(im,BEAK)))
                    else:
                        assert e["shown"]=="0" and mask.getbbox() is None,(seat,stage,mask.getbbox())
            frames[stage]=entry
        assert frames["chase"]["cast"]==frames["redirect"]["cast"] and frames["chase"]["target"]!=frames["redirect"]["target"]
        seats[str(seat)]=frames
    output={"run":room.name,"wing_rgb":WINGS,"beak_rgb":BEAK,"channel_tolerance":2,"seats":seats}
    (room/"画面复核.json").write_text(json.dumps(output,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    for seat,frames in seats.items():
        print(seat,[(s,frames[s]["wing_pixels_in_region"],frames[s]["beak_center_error_px"]) for s in ("chase","redirect")])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    main(parser.parse_args().room)

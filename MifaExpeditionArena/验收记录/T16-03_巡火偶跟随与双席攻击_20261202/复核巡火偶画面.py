"""Read real game frames, match each puppet's face, eyes and seat band to its local projection."""
from pathlib import Path
from PIL import Image, ImageChops
import argparse
import hashlib
import json
import math
import re

FIRE, EYE = (255,138,67), (255,245,193)
BANDS = [(98,200,255),(122,241,162)]
STAGES = ("expansion_level_22","expansion_level_23","idle","active","follow","ended")


def color_mask(image, color):
    channels = [ch.point([255 if abs(i-v)<=2 else 0 for i in range(256)])
                for ch,v in zip(image.split(),color)]
    return ImageChops.darker(channels[0],ImageChops.darker(channels[1],channels[2]))


def points(mask, box):
    crop = mask.crop(box)
    return [(box[0]+x,box[1]+y) for y in range(crop.height) for x in range(crop.width)
            if crop.getpixel((x,y))]


def measure(seat, image, trace, masks):
    x = float(trace[f"x{seat}"])*image.width/float(trace["width"])
    y = image.height-float(trace[f"y{seat}"])*image.height/float(trace["height"])
    cx,cy = round(x),round(y)
    box = (cx-22,cy-22,cx+23,cy+23)
    face,eyes,own,other = [points(masks[c],box) for c in (FIRE,EYE,BANDS[seat-1],BANDS[2-seat])]
    assert trace[f"shown{seat}"]=="1" and len(face)>=40 and len(own)>=3 and not other
    assert len(eyes)>=2 and min(px for px,py in eyes)<x-1 and max(px for px,py in eyes)>x+1
    mx = sum(px+.5 for px,py in own)/len(own)
    my = sum(py+.5 for px,py in own)/len(own)
    assert abs(mx-x)<3.5 and 1<=my-y<=8 and math.dist((x,y),(mx,my))<9
    return dict(age=int(trace[f"age{seat}"]),projected_center_px=[round(x,2),round(y,2)],
                face_pixels=len(face),eye_pixels=len(eyes),own_band_pixels=len(own),
                other_band_pixels=len(other),band_center_px=[round(mx,2),round(my,2)])


def run(room, diagnostic=False):
    results = {}
    for viewer in (1,2):
        log = next(room.glob(f"lua_player0{viewer}_*.log"))
        traces = {}
        for line in log.read_text(encoding="utf-8").splitlines():
            if "event=FAMILIARCHECK_SCREEN " in line:
                e=dict(re.findall(r"(\w+)=([^\s]+)",line))
                assert e["run"]==room.name and int(e["viewer"])==viewer and e["stage"] not in traces
                traces[e["stage"]]=e
        assert set(traces)==set(STAGES[2:])
        frames = {}
        for stage in STAGES:
            path = room/f"familiar_{room.name}_p{viewer}_{stage}.png"
            with Image.open(path) as im:
                im=im.convert("RGB");assert im.size==(1280,720)
                entry=dict(file=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),size_px=im.size)
                if stage in traces:
                    e = traces[stage]
                    masks={c:color_mask(im,c) for c in [FIRE,EYE,*BANDS]}
                    entry.update(tick=int(e["tick"]),visible_receipts=[int(e["shown1"]),int(e["shown2"])],
                                 whole_frame_face_pixels=masks[FIRE].histogram()[255],
                                 whole_frame_band_pixels=[masks[c].histogram()[255] for c in BANDS])
                    if stage in ("active","follow"):
                        entry["owners"]={seat:measure(seat,im,e,masks) for seat in (1,2)}
                    elif not diagnostic or stage=="idle":
                        assert entry["visible_receipts"]==[0,0] and all(mask.getbbox() is None for mask in masks.values()),(viewer,stage,entry)
                frames[stage]=entry
        results[viewer]=frames
    result=dict(room=room.name,diagnostic=diagnostic,face_rgb=FIRE,eyes_rgb=EYE,seat_rgb=BANDS,
                tolerance_per_channel=2,viewers=results)
    (room/"画面复核.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("room",type=Path)
    p.add_argument("--diagnostic",action="store_true",help="Record the initial room's prematurely recast end frame.")
    args=p.parse_args();run(args.room,args.diagnostic)

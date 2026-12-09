"""Read the native endpoint projections and measure both moving wall caps in each original image."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from PIL import Image, ImageChops

CAP=(234,185,137)
STAGES=("expansion_level_22","expansion_level_23","idle","opened","closing","ended")


def cap_mask(image):
    channels=[ch.point([255 if abs(v-target)<=2 else 0 for v in range(256)])
              for ch,target in zip(image.convert("RGB").split(),CAP)]
    return ImageChops.darker(channels[0],ImageChops.darker(channels[1],channels[2]))


def measure_wall(mask,row):
    w,h=mask.size
    sx,sy=w/float(row["width"]),h/float(row["height"])
    x,y=float(row["x"])*sx,h-float(row["y"])*sy
    tx,ty=float(row["tx"])*sx,h-float(row["ty"])*sy
    dx,dy=tx-x,ty-y
    length=math.hypot(dx,dy)
    ux,uy=dx/length,dy/length
    selected=[]
    for py in range(max(0,math.floor(min(y,ty)-6)),min(h,math.ceil(max(y,ty)+7))):
        for px in range(max(0,math.floor(min(x,tx)-6)),min(w,math.ceil(max(x,tx)+7))):
            if mask.getpixel((px,py))==0: continue
            along,across=ux*(px-x)+uy*(py-y),ux*(py-y)-uy*(px-x)
            if -3<=along<=length+3 and abs(across)<=5:
                selected.append((along,across))
    assert len(selected)>=20,(row,len(selected))
    begin=min(p[0] for p in selected)/length
    end=max(p[0] for p in selected)/length
    span=end-begin
    assert abs(begin)<.065 and abs(end-1)<.065 and span>.91,(row,begin,end)
    return {"wall":int(row["wall"]),"from_px":[round(x,2),round(y,2)],"to_px":[round(tx,2),round(ty,2)],
            "center_px":[(x+tx)*.5,(y+ty)*.5],"cap_pixels":len(selected),"length_covered":round(span,3),
            "first_ink_fraction":round(begin,3),"last_ink_fraction":round(end,3)}


def inspect(room):
    seats={}
    for seat in (1,2):
        log=next(room.glob(f"lua_player{seat:02}_*.log")).read_text(encoding="utf8")
        poses={}
        for line in log.splitlines():
            if "event=SLAMCHECK_VIEW " in line:
                row=dict(re.findall(r"(\w+)=([^\s]+)",line))
                assert row["run"]==room.name and int(row["viewer"])==seat
                poses.setdefault(row["stage"],[]).append(row)
        assert set(poses)=={"opened","closing"}
        frames={}
        for name in STAGES:
            p=room/f"slam_{room.name}_p{seat}_{name}.png"
            with Image.open(p) as image:
                assert image.size==(1280,720)
                frame={"file":p.name,"size_px":list(image.size),"sha256":sha256(p.read_bytes()).hexdigest()}
                if name in ("idle","opened","closing","ended"):
                    mask=cap_mask(image)
                    frame["full_frame_signature_pixels"]=mask.histogram()[255]
                    if name in poses:
                        assert [int(r["wall"]) for r in poses[name]]==[1,2]
                        walls=[measure_wall(mask,row) for row in poses[name]]
                        frame["walls"]=walls
                        frame["projected_separation_px"]=round(math.dist(*(wall["center_px"] for wall in walls)),2)
                    else:
                        # A matching ambient pixel elsewhere can appear in the world texture.
                        for row in poses["opened"]+poses["closing"]:
                            sx,sy=image.width/float(row["width"]),image.height/float(row["height"])
                            cx=(float(row["x"])+float(row["tx"]))*sx/2
                            cy=image.height-(float(row["y"])+float(row["ty"]))*sy/2
                            assert mask.crop((round(cx)-5,round(cy)-5,round(cx)+6,round(cy)+6)).histogram()[255]<3
                frames[name]=frame
        ratio=frames["closing"]["projected_separation_px"]/frames["opened"]["projected_separation_px"]
        assert .42<ratio<.58,(seat,ratio)
        seats[str(seat)]={"frames":frames,"midpoint_vs_open_separation":round(ratio,4)}
    return {"run":room.name,"rgb":CAP,"channel_tolerance":2,"seats":seats}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    room=parser.parse_args().room
    measured=inspect(room)
    (room/"画面像素复核.json").write_text(json.dumps(measured,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    for k,v in measured["seats"].items():
        print(k,[(s,v["frames"][s]["projected_separation_px"],[w["cap_pixels"] for w in v["frames"][s]["walls"]]) for s in ("opened","closing")])

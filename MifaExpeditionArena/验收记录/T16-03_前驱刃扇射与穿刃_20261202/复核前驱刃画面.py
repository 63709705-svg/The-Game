"""Measure all three rendered blades against the endpoint projections from the corresponding client."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from PIL import Image, ImageChops

STAGES=("expansion_level_22","expansion_level_23","expansion_imprint","idle","fan","piercing","ended")
MINT=(165,245,215)


def blade_mask(image):
    layers=[c.point([255 if abs(i-value)<=2 else 0 for i in range(256)])
            for c,value in zip(image.convert("RGB").split(),MINT)]
    return ImageChops.darker(layers[0],ImageChops.darker(layers[1],layers[2]))


def measure_blade(mask, pose):
    w,h=mask.size
    sx,sy=w/float(pose["width"]),h/float(pose["height"])
    x,y=float(pose["x"])*sx,h-float(pose["y"])*sy
    tx,ty=float(pose["tx"])*sx,h-float(pose["ty"])*sy
    dx,dy=tx-x,ty-y
    length=math.hypot(dx,dy)
    ux,uy=dx/length,dy/length
    pixels=[]
    for py in range(max(0,math.floor(min(y,ty)-7)),min(h,math.ceil(max(y,ty)+8))):
        for px in range(max(0,math.floor(min(x,tx)-7)),min(w,math.ceil(max(x,tx)+8))):
            if mask.getpixel((px,py)):
                along=(px-x)*ux+(py-y)*uy
                across=-(px-x)*uy+(py-y)*ux
                if -3<=along<=length+3 and abs(across)<=6:
                    pixels.append((px,py,along,across))
    assert len(pixels)>=10,(pose,len(pixels))
    span=max(p[2] for p in pixels)-min(p[2] for p in pixels)
    center_x=sum(p[0] for p in pixels)/len(pixels)
    center_y=sum(p[1] for p in pixels)/len(pixels)
    cov=sum((p[0]-center_x)*(p[1]-center_y) for p in pixels)
    var_x=sum((p[0]-center_x)**2 for p in pixels)
    var_y=sum((p[1]-center_y)**2 for p in pixels)
    measured=.5*math.atan2(2*cov,var_x-var_y)
    angle=abs(math.degrees((measured-math.atan2(dy,dx)+math.pi/2)%math.pi-math.pi/2))
    assert span/length>.43 and angle<13,(pose,span/length,angle)
    return {"blade":int(pose["blade"]),"age":int(pose["age"]),"grip_px":[round(x,2),round(y,2)],
            "tip_px":[round(tx,2),round(ty,2)],"mint_pixels":len(pixels),
            "axis_error_degrees":round(angle,2),"projected_length_px":round(length,2),
            "mint_length_fraction":round(span/length,3)}


def measure(room):
    clients={}
    for seat in (1,2):
        log=next(room.glob(f"lua_player{seat:02}_*.log")).read_text(encoding="utf8")
        views={}
        for line in log.splitlines():
            if "event=PHANTOMCHECK_VIEW " in line:
                row=dict(re.findall(r"(\w+)=([^\s]+)",line))
                assert row["run"]==room.name and int(row["viewer"])==seat
                views.setdefault(row["stage"],[]).append(row)
        assert set(views)=={"fan","piercing"}
        frames={}
        for stage in STAGES:
            p=room/f"phantom_{room.name}_p{seat}_{stage}.png"
            with Image.open(p) as image:
                assert image.size==(1280,720)
                item={"image":p.name,"size_px":list(image.size),"sha256":sha256(p.read_bytes()).hexdigest()}
                if stage in ("idle","fan","piercing","ended"):
                    mask=blade_mask(image)
                    count=mask.histogram()[255]
                    item["frame_mint_pixels"]=count
                    if stage in views:
                        poses=views[stage]
                        assert [int(s["blade"]) for s in poses]==[1,2,3]
                        found=[measure_blade(mask,s) for s in poses]
                        assert all(math.dist(a["grip_px"],b["grip_px"])>15 for i,a in enumerate(found) for b in found[i+1:])
                        assert sum(s["mint_pixels"] for s in found)<=count
                        item["blades"]=found
                    else:
                        assert count==0,(seat,stage,count)
                frames[stage]=item
        clients[str(seat)]=frames
    return {"run":room.name,"rgb":MINT,"channel_tolerance":2,"clients":clients}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    room=parser.parse_args().room
    result=measure(room)
    (room/"画面像素复核.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    for seat,frames in result["clients"].items():
        print(seat,{k:frames[k]["frame_mint_pixels"] for k in ("idle","fan","piercing","ended")})

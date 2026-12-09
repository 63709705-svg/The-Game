"""Measure each native screenshot against the projected leading edge of the batwing."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from PIL import Image,ImageChops

RGB=(239,124,184)
STAGES=("expansion_level_22","expansion_level_23","idle","leading","trailing","ended")


def signature(image):
    channels=[ch.point([255 if abs(v-target)<=2 else 0 for v in range(256)])
              for ch,target in zip(image.convert("RGB").split(),RGB)]
    return ImageChops.darker(channels[0],ImageChops.darker(channels[1],channels[2]))


def measure(mask,row):
    width,height=mask.size
    sx,sy=width/float(row["width"]),height/float(row["height"])
    x,y=float(row["x"])*sx,height-float(row["y"])*sy
    tx,ty=float(row["tx"])*sx,height-float(row["ty"])*sy
    dx,dy=tx-x,ty-y
    length=math.hypot(dx,dy)
    points=[]
    for py in range(max(0,math.floor(min(y,ty)-7)),min(height,math.ceil(max(y,ty)+8))):
        for px in range(max(0,math.floor(min(x,tx)-7)),min(width,math.ceil(max(x,tx)+8))):
            if mask.getpixel((px,py)):
                along=((px-x)*dx+(py-y)*dy)/length
                across=((py-y)*dx-(px-x)*dy)/length
                if -4<=along<=length+4 and abs(across)<=5:
                    points.append((px,py,along))
    assert len(points)>=18,(row,len(points))
    begin,end=min(p[2] for p in points)/length,max(p[2] for p in points)/length
    mx,my=(sum(p[k] for p in points)/len(points) for k in (0,1))
    vx=sum((p[0]-mx)**2 for p in points)
    vy=sum((p[1]-my)**2 for p in points)
    cov=sum((p[0]-mx)*(p[1]-my) for p in points)
    actual=.5*math.atan2(2*cov,vx-vy)
    theta=math.atan2(dy,dx)
    error=abs(math.degrees((actual-theta+math.pi/2)%math.pi-math.pi/2))
    assert abs(begin)<.10 and abs(end-1)<.10 and error<5,(row,begin,end,error)
    return {"grip_px":[round(x,2),round(y,2)],"tip_px":[round(tx,2),round(ty,2)],"spine_pixels":len(points),
            "age":int(row["age"]),"length_px":round(length,2),"projected_angle_degrees":round(math.degrees(theta),3),
            "ink_axis_error_degrees":round(error,3),"first_ink_fraction":round(begin,3),"last_ink_fraction":round(end,3)}


def inspect(room):
    seen={}
    for seat in (1,2):
        rows={}
        for line in next(room.glob(f"lua_player{seat:02}_*.log")).read_text(encoding="utf8").splitlines():
            if "event=SWIPECHECK_SCREEN " in line:
                r=dict(re.findall(r"(\w+)=([^\s]+)",line))
                assert r["run"]==room.name and int(r["viewer"])==seat and r["stage"] not in rows
                rows[r["stage"]]=r
        assert set(rows)=={"idle","leading","trailing","ended"}
        frames={}
        for stage in STAGES:
            p=room/f"swipe_{room.name}_p{seat}_{stage}.png"
            with Image.open(p) as image:
                assert image.size==(1280,720)
                entry={"file":p.name,"size_px":list(image.size),"sha256":sha256(p.read_bytes()).hexdigest()}
                if stage in rows:
                    mask=signature(image)
                    count=mask.histogram()[255]
                    entry["signature_pixels"]=count
                    if stage in ("leading","trailing"):
                        entry.update(measure(mask,rows[stage]))
                        assert entry["age"]==(2 if stage=="leading" else 8) and entry["spine_pixels"]==count
                    else: assert count==0
                frames[stage]=entry
        angle=(frames["trailing"]["projected_angle_degrees"]-frames["leading"]["projected_angle_degrees"]+180)%360-180
        assert abs(angle)>25
        seen[str(seat)]={"frames":frames,"projected_angular_travel_degrees":round(angle,3)}
    return {"run":room.name,"rgb":RGB,"channel_tolerance":2,"clients":seen}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    room=parser.parse_args().room
    result=inspect(room)
    (room/"画面像素复核.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    for seat,data in result["clients"].items():
        print(seat,[(k,data["frames"][k]["signature_pixels"]) for k in ("idle","leading","trailing","ended")],data["projected_angular_travel_degrees"])

"""Measure the three native quake rings and interior fissures in each client's original frames."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from PIL import Image,ImageChops

STAGES=("expansion_level_22","expansion_level_23","idle","quake1","quake2","quake3","ended")
RING=(255,238,159)
CRACK=(229,145,113)


def mask(image,color):
    cs=[ch.point([255 if abs(v-target)<=2 else 0 for v in range(256)]) for ch,target in zip(image.convert("RGB").split(),color)]
    return ImageChops.darker(cs[0],ImageChops.darker(cs[1],cs[2]))


def inspect_impact(ring,crack,r):
    w,h=ring.size
    sx,sy=w/float(r["width"]),h/float(r["height"])
    x,y=float(r["cx"])*sx,h-float(r["cy"])*sy
    rx,ry=float(r["rx"])*sx,float(r["ry"])*sy
    assert min(rx,ry)>10
    ring_pts=[]
    sectors=set()
    inside_crack=[]
    for py in range(max(0,int(y-1.35*ry)),min(h,math.ceil(y+1.35*ry)+1)):
        for px in range(max(0,int(x-1.35*rx)),min(w,math.ceil(x+1.35*rx)+1)):
            u,v=(px-x)/rx,(py-y)/ry
            radius=math.hypot(u,v)
            if .75<radius<1.26 and ring.getpixel((px,py)):
                ring_pts.append((px,py))
                sectors.add(int((math.atan2(v,u)+math.pi)/(2*math.pi)*16)%16)
            if radius<.93 and crack.getpixel((px,py)):
                inside_crack.append((px,py))
    assert len(ring_pts)>=60 and len(sectors)>=14 and len(inside_crack)>=18,(r,len(ring_pts),len(sectors),len(inside_crack))
    actual=[(min(p[k] for p in ring_pts)+max(p[k] for p in ring_pts))/2 for k in (0,1)]
    error=math.dist(actual,(x,y))
    assert error<6,(r,error)
    return {"quake":int(r["quake"]),"age":int(r["age"]),"projected_center_px":[round(x,2),round(y,2)],"radii_px":[round(rx,2),round(ry,2)],
            "observed_ring_center_px":actual,"center_error_px":round(error,2),"ring_pixels":len(ring_pts),
            "ring_sectors_of_16":len(sectors),"fissure_pixels_inside":len(inside_crack)}


def inspect(room):
    output={}
    for seat in (1,2):
        rows={}
        for line in next(room.glob(f"lua_player{seat:02}_*.log")).read_text(encoding="utf8").splitlines():
            if "event=TREMORCHECK_SCREEN " in line:
                row=dict(re.findall(r"(\w+)=([^\s]+)",line))
                assert row["run"]==room.name and int(row["viewer"])==seat and row["stage"] not in rows
                rows[row["stage"]]=row
        assert set(rows)=={"idle","quake1","quake2","quake3","ended"}
        frames={}
        for stage in STAGES:
            p=room/f"tremor_{room.name}_p{seat}_{stage}.png"
            with Image.open(p) as image:
                assert image.size==(1280,720)
                item={"file":p.name,"size_px":list(image.size),"sha256":sha256(p.read_bytes()).hexdigest()}
                if stage in rows:
                    white,sienna=mask(image,RING),mask(image,CRACK)
                    item.update(full_ring_color_pixels=white.histogram()[255],full_fissure_color_pixels=sienna.histogram()[255])
                    if stage.startswith("quake"):
                        assert rows[stage]["phase"]=="impact" and rows[stage]["shown"]=="1"
                        item.update(inspect_impact(white,sienna,rows[stage]))
                    else:
                        assert rows[stage]["shown"]=="0"
                        for name in ("quake1","quake2","quake3"):
                            row=rows[name]
                            cx=image.width*float(row["cx"])/float(row["width"])
                            cy=image.height-image.height*float(row["cy"])/float(row["height"])
                            box=(int(cx)-9,int(cy)-9,int(cx)+10,int(cy)+10)
                            assert sienna.crop(box).histogram()[255]<3 and white.crop(box).histogram()[255]<3
                frames[stage]=item
        centers=[frames["quake"+str(i)]["observed_ring_center_px"] for i in range(1,4)]
        distances=[math.dist(centers[i],centers[j]) for i,j in ((0,1),(1,2),(2,0))]
        assert min(distances)>15
        output[str(seat)]={"frames":frames,"pairwise_visible_centers_px":[round(v,2) for v in distances]}
    return {"run":room.name,"ring_rgb":RING,"fissure_rgb":CRACK,"channel_tolerance":2,"clients":output}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    room=parser.parse_args().room
    result=inspect(room)
    (room/"画面像素复核.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    for seat,client in result["clients"].items():
        print(seat,[(k,client["frames"][k]["center_error_px"],client["frames"][k]["ring_sectors_of_16"]) for k in ("quake1","quake2","quake3")])

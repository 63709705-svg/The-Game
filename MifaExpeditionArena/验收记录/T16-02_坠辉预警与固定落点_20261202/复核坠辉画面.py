"""Locate the two published circle colours around the measured world projection in original Y3 PNGs."""
import argparse
import json
import math
import re
from pathlib import Path

from PIL import Image


def inspect(room):
    frames={}
    for seat in (1,2):
        log=next(room.glob(f"lua_player{seat:02}_*.log"))
        shots=[dict(re.findall(r"(\w+)=([^\s]+)",line)) for line in log.read_text("utf-8-sig").splitlines()
               if f"run={room.name}" in line and "event=FALLINGCHECK_SCREEN " in line]
        assert [r["stage"] for r in shots]==["idle","warning","impact","ended"]
        images={}
        for r in shots:
            stage=r["stage"]
            with Image.open(room/f"falling_{room.name}_p{seat}_{stage}.png") as im:
                assert im.size==(1280,720)
                images[stage]=im.convert("RGB")
        seat_data={}
        for source,rgb in (("warning",(255,172,68)),("impact",(255,238,159))):
            r=next(q for q in shots if q["stage"]==source)
            assert r["hud"]=="1" and r["cue"]==source
            kx,ky=1280/float(r["width"]),720/float(r["height"])
            cx,cy=float(r["cx"])*kx,720-float(r["cy"])*ky
            rx,ry=float(r["rx"])*kx,float(r["ry"])*ky
            assert min(rx,ry)>8
            stages={}
            for stage,im in images.items():
                sectors=set()
                count=0
                for y in range(max(0,int(cy-ry*1.38)),min(720,math.ceil(cy+ry*1.38)+1)):
                    for x in range(max(0,int(cx-rx*1.38)),min(1280,math.ceil(cx+rx*1.38)+1)):
                        nx,ny=(x-cx)/rx,(y-cy)/ry
                        if .68<math.hypot(nx,ny)<1.32 and all(abs(a-b)<=3 for a,b in zip(rgb,im.getpixel((x,y)))):
                            count+=1
                            sectors.add(int((math.atan2(ny,nx)%(2*math.pi))*16/(2*math.pi))%16)
                stages[stage]={"pixels":count,"occupied_sectors_of_16":len(sectors)}
            main=stages[source]
            assert main["pixels"]>=70+max(stages[k]["pixels"] for k in ("idle","ended")), (seat,source,stages)
            assert main["occupied_sectors_of_16"]>=12,(seat,source,stages)
            seat_data[source]={"rgb":rgb,"tolerance":3,"center":[round(cx,1),round(cy,1)],
                               "half_extent_px":[round(rx,1),round(ry,1)],"measurements":stages}
        assert shots[0]["hud"]==shots[-1]["hud"]=="0"
        frames[f"P{seat}"]=seat_data
    return {"room":room.name,"screen_frames_per_seat":4,"warning_and_impact":frames}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    print(json.dumps(inspect(parser.parse_args().room),indent=2))

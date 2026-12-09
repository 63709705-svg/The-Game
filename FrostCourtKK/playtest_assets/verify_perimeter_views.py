"""Compare the original and rebuilt MP_001 edges in Y3 renderer captures."""
import argparse
import hashlib
import json
from math import dist
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from verify_orb_mod import read
from verify_choices import events, one, require


SIDES = ((1,"push_ns","北"), (2,"push_ns","南"), (1,"push_ew","东"), (2,"push_ew","西"))
OUTER = {1:("north_east","south_east","east_north","east_south"),
         2:("north_west","south_west","west_north","west_south")}


def measure(path):
    with Image.open(path) as src:
        require(src.size == (1280,720), f"Unexpected game capture size: {path}")
        small = src.convert("RGB").resize((640,360),Image.Resampling.BOX)
    colors = small.getdata()
    mask = Image.new("L",small.size)
    mask.putdata([255 if r<68 and b-r>65 and b-g>35 else 0 for r,g,b in colors])
    # The added border connects all components reaching any edge, including disjoint strips.
    padded = ImageOps.expand(mask, border=1, fill=255)
    ImageDraw.floodfill(padded, (0,0), 128)
    n = padded.crop((1,1,641,361)).histogram()[128]
    return {"file":path.name, "sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
            "blue_edge_pixels":n, "blue_edge_percent":round(100*n/(640*360),4)}


def verify(logs, captures, before):
    run = logs.name
    views = {}
    for seat, corners in OUTER.items():
        path, = logs.glob(f"lua_player{seat:02d}_*.log")
        rows = read(path)
        require(rows[0]["client"]==str(seat) and rows[0]["run"]==run,"Mixed game logs")
        one(rows,"CAMPAIR_END",failures=0,owners=2)
        require(len(events(rows,"PERIMETER_VIEW")) == len(corners), "Missing or duplicate outside views")
        for name in corners:
            r = one(rows,"PERIMETER_VIEW",seat=seat,view=name)
            filename = f"campair_{run}_p{seat}_{name}.png"
            require(r["name"] == filename, "Wrong camera capture name")
            p = (float(r["x"]),float(r["y"]))
            f = (float(r["fx"]),float(r["fy"]))
            require(max(map(abs,p)) > 5800 and dist(p,f) <= 40, "Camera did not reach the outer terrace")
            views[name] = {**measure(captures/filename), "seat":seat, "hero_cm":p, "focus_cm":f}
        for owner, stage, side in SIDES:
            if owner == seat:
                marker = one(rows,"CAMPAIR_CAPTURE",stage=stage,seat=seat)
                filename = f"campair_{run}_p{seat}_{stage}.png"
                require(marker["name"] == filename, "Wrong wall capture name")
                views[side] = {**measure(captures/filename), "seat":seat, "before":measure(before/f"p{seat}_{stage}.png")}
    return {"run":run,"renderer_size":[1280,720],"mask_size":[640,360],
            "mask":"R<68, B-R>65, B-G>35; four-connected to an image edge",
            "views":views}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log_dir",type=Path)
    p.add_argument("captures",type=Path)
    p.add_argument("before",type=Path)
    p.add_argument("--out",type=Path)
    args = p.parse_args()
    result = verify(args.log_dir,args.captures,args.before)
    data = json.dumps(result,indent=2,ensure_ascii=False)
    if args.out:
        args.out.write_text(data+"\n",encoding="utf-8")
    print(data)

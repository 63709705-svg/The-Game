"""Measure the rendered beam between recorded viewport endpoints in the two unmodified P1 screenshots."""
import argparse
import json
import math
import re
from pathlib import Path
from PIL import Image

FIELDS = re.compile(r"(\w+)=([^\s]+)")


def read(folder, seat):
    path, = folder.glob(f"lua_player0{seat}*.log")
    result = {}
    for line in path.read_text("utf-8-sig", errors="replace").splitlines():
        if "event=BEAMCHECK_SCREEN " in line:
            row = dict(FIELDS.findall(line))
            if row["viewer"] == str(seat):
                result[row["name"]] = row
    return result


def endpoints(row, width, height):
    sx = width / float(row["width"])
    sy = height / float(row["height"])
    return [(float(row[x]) * sx, height - float(row[y]) * sy) for x,y in (("x","y"),("tx","ty"))]


def coverage(on, off, ends, offset):
    (x,y),(tx,ty) = ends
    dx,dy = tx-x,ty-y
    length = math.hypot(dx,dy)
    nx,ny = -dy/length,dx/length
    # Stay clear of the two units, health bars and glow around the projected endpoint.
    samples = 61
    counts = {"warm":0,"warm_and_changed":0,"changed":0}
    for i in range(samples):
        t = .2 + .6 * i / (samples-1)
        cx,cy = x+dx*t+nx*offset,y+dy*t+ny*offset
        marks = []
        for n in range(-3,4):
            px,py = round(cx+nx*n),round(cy+ny*n)
            if not (0<=px<on.width and 0<=py<on.height):
                raise ValueError("The measured segment leaves the screenshot")
            r,g,b = on.getpixel((px,py))
            base = off.getpixel((px,py))
            changed = sum(abs(a-c) for a,c in zip((r,g,b),base)) >= 55
            warm = r>=190 and g>=115 and r>=g-4 and r-b>=35 and g-b>=15
            marks.append((warm,changed))
        counts["warm"] += any(w for w,c in marks)
        counts["warm_and_changed"] += any(w and c for w,c in marks)
        counts["changed"] += any(c for w,c in marks)
    return {"offset_pixels":offset,"positions":samples,**counts}


def measure(folder,seat):
    rows = read(folder,seat)
    idle, lit = rows["runner_idle"],rows["runner_lock"]
    with Image.open(folder/f"beam_{folder.name}_p{seat}_runner_idle.png") as source:
        off = source.convert("RGB")
    with Image.open(folder/f"beam_{folder.name}_p{seat}_runner_lock.png") as source:
        on = source.convert("RGB")
    assert on.size == off.size
    positions,end_idle = endpoints(lit,*on.size),endpoints(idle,*off.size)
    drift = max(math.dist(a,b) for a,b in zip(positions,end_idle))
    if drift>2: raise ValueError(f"Camera or endpoint moved {drift:.2f} px; not a matched pair")
    bands = [coverage(on,off,positions,n) for n in (0,-22,22)]
    return {"seat":seat,"run":folder.name,"size":list(on.size),"ticks":{"idle":int(idle["tick"]),"lit":int(lit["tick"])},
            "source_and_target_pixels":positions,"paired_endpoint_drift_px":drift,"bands":bands,
            "criterion":"61 equally spaced positions over the middle 60% of the segment. At each position search ±3 perpendicular pixels for warm RGB (R≥190, G≥115, R≥G−4, R−B≥35, G−B≥15) and total RGB change ≥55 from the idle screenshot. Two displaced bands at ±22 px use the same method."}


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    parser.add_argument("--seat",type=int,default=1)
    args=parser.parse_args()
    print(json.dumps(measure(args.room,args.seat),ensure_ascii=False,indent=2))


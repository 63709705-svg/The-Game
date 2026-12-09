"""Read native warning projections and test the last 64 image pixels of each visible boundary."""
import argparse
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image


def fields(line):
    return dict(re.findall(r"(\w+)=([^\s]+)", line))


def longest_missing(samples):
    current = best = 0
    for hit in samples:
        current = 0 if hit else current + 1
        best = max(best, current)
    return best


def evaluate(log, picture, label):
    with Image.open(picture) as image:
        rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
    height, width = rgb.shape[:2]
    ink = np.max(np.abs(rgb - [255, 158, 44]), axis=2) <= 24
    rows = [fields(line) for line in log.read_text(encoding="utf-8-sig", errors="replace").splitlines()
            if "event=ART_FAN_PIXELS " in line and f"label={label} " in line]
    assert len(rows) == 3
    results = []
    for row in rows:
        scale = np.array([width / int(row["width"]), height / int(row["height"])])
        def project(xy):
            x, y = xy * scale
            return np.array([x, height-y])
        for edge, item in enumerate(row["points"].split("|")):
            if edge == 0:
                continue
            x1, y1, x2, y2 = map(float, item.split(","))
            a, b = project(np.array([x1,y1])), project(np.array([x2,y2]))
            direction = (b-a) / np.linalg.norm(b-a)
            normal = np.array([-direction[1], direction[0]])
            sampled = []
            for distance in range(64, -1, -1):
                xy = np.rint(b-distance*direction+np.arange(-3,4)[:,None]*normal).astype(int)
                if np.any(xy < 0) or np.any(xy >= [width,height]):
                    break
                sampled.append(bool(ink[xy[:,1], xy[:,0]].any()))
            if len(sampled) != 65:
                continue
            results.append(dict(lane=int(row["lane"]), edge=edge, end=b.round(2).tolist(),
                                orange=sum(sampled), samples=len(sampled), longest_gap_px=longest_missing(sampled),
                                last_16=sum(sampled[-16:]), profile="".join("+" if h else "." for h in sampled)))
    return dict(picture=picture.name, size=[width,height], tolerance_rgb=24, normal_offset_px=3, edges=results)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("directory", type=Path)
    ap.add_argument("--label", default="wing3_t1")
    ap.add_argument("--seat", type=int, default=4)
    ap.add_argument("--out", type=Path)
    args=ap.parse_args()
    log, = args.directory.glob(f"lua_player{args.seat:02}_*.log")
    picture, = args.directory.glob(f"art_*_p{args.seat}_{args.label}.png")
    result = json.dumps(evaluate(log, picture, args.label), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(result+"\n", encoding="utf-8")
    print(result)

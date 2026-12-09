"""Sample the native screenshot along the world-space perimeter reported by the local camera."""
import argparse
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter


def fields(line):
    return dict(re.findall(r"(\w+)=([^\s]+)", line))


def read_view(folder):
    log, = folder.glob("lua_player01_*.log")
    rows = [fields(line.split("[MIFA]", 1)[1]) for line in log.read_text(encoding="utf-8", errors="replace").splitlines()
            if "[MIFA]" in line]
    return [row for row in rows if row.get("event") == "FROST_MECH_PROJECTION"], {
        row["label"]: row for row in rows if row.get("event") == "FROST_MECH_HUD"}


def measure(folder, view, hud):
    label = view["label"]
    file = folder / f"frost_{view['run']}_p{view['viewer']}_{label}.png"
    if not file.is_file():
        return {"label": label, "present": False}
    rgb = np.asarray(Image.open(file).convert("RGB"), dtype=np.int16)
    h, w = rgb.shape[:2]
    target = (255, 158, 44) if view["kind"] == "tongue" else (237, 117, 240)
    mask = np.max(np.abs(rgb - target), axis=2) <= 24
    # Neighborhood remains fixed in PNG pixels. No registration shift or shape fitting.
    allowed = np.asarray(Image.fromarray(mask.astype("uint8")*255).filter(ImageFilter.MaxFilter(11)))
    sx, sy = w/int(view["width"]), h/int(view["height"])
    def pixel(pt):
        return np.array([pt[0]*sx, h-pt[1]*sy])
    points = [pixel(list(map(float, p.split(",")))) for p in view["points"].split("|")]
    def sample(a, b, count):
        total = hits = 0
        for t in (np.arange(count)+.5)/count:
            x,y = np.rint(a+(b-a)*t).astype(int)
            if 5<=x<w-5 and 5<=y<h-5:
                total += 1
                hits += int(allowed[y,x]>0)
        return {"on_screen": total, "color_on_path": hits}
    if view["kind"] == "tongue":
        # The ends extend into the cap of each projected long edge.
        pairs = ((points[0],points[1]), (points[2],points[3]), (points[0],points[2]), (points[1],points[3]))
        samples = [sample(a,b,40 if i<2 else 9) for i,(a,b) in enumerate(pairs)]
    else:
        samples = [sample(points[i],points[(i+1)%len(points)],3) for i in range(len(points))]
    rendered = []
    if hud and hud.get("segments"):
        for seg in hud["segments"].split("|"):
            values = list(map(float, seg.split(",")))
            samples_on_line = 15 if view["kind"] == "tongue" else 4
            rendered.append(sample(pixel(values[:2]),pixel(values[2:]),samples_on_line))
    return {"label": label, "tick": int(view["tick"]), "group": int(view["group"]), "offset": int(view["offset"]),
            "present": True, "width": w, "height": h, "expected_rgb": target,
            "native_screen_segments": int(hud["count"]) if hud else None,
            "projected_bounds_xy": [np.min(points,axis=0).round(1).tolist(),np.max(points,axis=0).round(1).tolist()],
            "whole_frame_color_pixels": int(np.count_nonzero(mask)), "sample_radius_px": 5, "per_segment": samples,
            "native_segments_sampled": rendered}


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("folder", type=Path)
    args.add_argument("output", type=Path)
    options = args.parse_args()
    views, hud = read_view(options.folder)
    report = [measure(options.folder, v, hud.get(v["label"])) for v in views]
    purple = np.array((237,117,240),dtype=np.int16)
    cleared = {}
    for label in ("whirl_pause","result","back","camp"):
        path = next(options.folder.glob(f"*_p1_{label}.png"),None)
        if path:
            rgb = np.asarray(Image.open(path).convert("RGB"),dtype=np.int16)
            cleared[label] = int(np.count_nonzero(np.max(np.abs(rgb-purple),axis=2)<=24))
    result = {"sampled_frames":report,"whole_frame_purple_pixels_after_teardown":cleared}
    options.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in report:
        seg = row.get("per_segment", [])
        print(row["label"], sum(s["color_on_path"] for s in seg), "/", sum(s["on_screen"] for s in seg))

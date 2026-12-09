"""Measure the original P1 BossEdges PNG, using the recorded world projection where available."""
import argparse
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image


def read_rgb(path):
    with Image.open(path) as src:
        return np.asarray(src.convert("RGB")).astype(np.int16)


def color_mask(rgb, color, tolerance):
    return np.max(abs(rgb - color), axis=2) <= tolerance


def reference_geometry(rgb):
    # Two or more complete rows in a known, separately archived held frame.
    h, w = rgb.shape[:2]
    core = color_mask(rgb, [255, 158, 44], 12)
    observations = []
    for y in range(round(.64*h), round(.87*h)):
        xs = np.flatnonzero(core[y, round(.18*w):round(.82*w)]) + round(.18*w)
        runs = np.split(xs, np.flatnonzero(np.diff(xs) > 1) + 1)
        if len(runs) == 9 and all(len(r) <= 8 for r in runs):
            observations.append([y] + [float(np.mean(r)) for r in runs])
    assert len(observations) >= 12, "Reference must show nine separate long lines on stone"
    rows = np.asarray(observations)
    return np.polyfit(rows[:, 0], rows[:, 1:], 1).T, h, w


def geometry_from_log(path, label, h, w):
    records = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "event=BOSS_EDGE_PIXELS " in line:
            f = dict(re.findall(r"(\w+)=([^\s]+)", line))
            if f["label"] == label:
                records.append(f)
    assert len(records) == 3 and len({r["lane"] for r in records}) == 3
    assert len({(r["tick"], r["run"], r["group"]) for r in records}) == 1
    segments = []
    for r in records:
        for edge, p in enumerate(r["points"].split("|"), 1):
            x1, y1, x2, y2 = map(float, p.split(","))
            x1, x2 = x1*w/int(r["width"]), x2*w/int(r["width"])
            y1, y2 = h-y1*h/int(r["height"]), h-y2*h/int(r["height"])
            slope = (x2-x1)/(y2-y1)
            segments.append((slope, x1-y1*slope, int(r["lane"]), edge, min(y1, y2), max(y1, y2)))
    segments.sort(key=lambda s: s[0]*h*.75+s[1])
    header = {k: records[0][k] for k in ("run", "group", "tick", "warned", "fire_at", "width", "height")}
    return np.array([s[:2] for s in segments]), [list(s[2:4]) for s in segments], np.array([s[4:] for s in segments]), header


def register(geometry, core, extent):
    # Estimate one translation for the entire fan. No independent edge fitting
    # is allowed, so a vacant centre slot cannot be filled with a nearby edge.
    h, w = core.shape
    ys = np.arange(round(h*.62), round(h*.86), 7)
    slopes, intercepts = geometry.T
    xx = ys[:, None]*slopes + intercepts
    best = None
    for dy in range(-extent, extent+1):
        base = np.rint(xx - dy*slopes).astype(int)
        for dx in range(-extent, extent+1):
            hits = np.zeros(base.shape, dtype=bool)
            for offset in (-1, 0, 1):
                hits |= core[ys[:, None], np.clip(base+dx+offset, 0, w-1)]
            score = (int(hits.sum()), -abs(dx)-abs(dy))
            if best is None or score > best[0]:
                best = (score, dx, dy)
    _, dx, dy = best
    return np.stack([slopes, intercepts+dx-dy*slopes], axis=1), [dx, dy]


def luminance(colors):
    v = np.asarray(colors, dtype=float)/255.
    v = np.where(v <= .04045, v/12.92, ((v+.055)/1.055)**2.4)
    return v @ [.2126, .7152, .0722]


def contrast(a, b):
    return float((max(a, b)+.05)/(min(a, b)+.05))


def summarize(rows):
    hits = [r for r in rows if r["core"]]
    ratios = [r["contrast"] for r in hits]
    return dict(rows=len(rows), orange=len(hits), adjacent_dark=sum(r["dark"] for r in hits),
                coverage=round(len(hits)/len(rows), 3) if rows else None,
                median_contrast=round(float(np.median(ratios)), 2) if ratios else None)


def compare_wing(current, reference):
    assert reference["size"] == current["size"]
    assert reference["line_order_left_to_right"] == current["line_order_left_to_right"]
    assert all(reference["projection"][k] == current["projection"][k] for k in ("tick", "group", "warned", "fire_at"))
    result = {"reference_run": reference["projection"]["run"]}
    for name in ("bright_wing_rows", "wing_highlight_edge_rows"):
        paired = []
        for report in (reference, current):
            paired.append({(r["line"], r["x"], r["y"]): r for r in report[name]})
        keys = sorted(paired[0].keys() & paired[1].keys())
        result[name] = dict(shared_points=len(keys), reference=summarize([paired[0][k] for k in keys]),
                            current=summarize([paired[1][k] for k in keys]))
    return result


def measure(rgb, ref, log, label, wing_rect, outline):
    h, w = rgb.shape[:2]
    core = color_mask(rgb, [255, 158, 44], 20)
    dark = color_mask(rgb, outline, 12)
    if log:
        geom, names, spans, header = geometry_from_log(log, label, h, w)
        extent = 26
    else:
        geom, rh, rw = reference_geometry(ref)
        assert (h, w) == (rh, rw), "Use a same-resolution reference or native projections"
        names, header, extent = [None]*9, {}, 55
        # Keep historical probes downstream of the intersection of the outer lane axes.
        apex_y = (geom[7, 1]-geom[1, 1])/(geom[1, 0]-geom[7, 0])
        spans = np.tile([apex_y+15, h+extent], (9, 1))
    registered, shift = register(geom, core, extent)
    spans += shift[1]
    stone, wing, wing_edge = [[] for _ in range(9)], [], []
    all_rows = range(round(.15*h), round(.87*h))
    for y in all_rows:
        expected = registered[:, 0]*y+registered[:, 1]
        for i, x in enumerate(np.rint(expected).astype(int)):
            if x < 12 or x >= w-12 or not spans[i, 0] <= y <= spans[i, 1]:
                continue
            on_stone = .62*h <= y < .86*h
            in_wing = bool(wing_rect and wing_rect[0] <= x <= wing_rect[2] and wing_rect[1] <= y <= wing_rect[3])
            if not on_stone and not in_wing:
                continue
            # Exclude crossed lines and all probe/background collisions in wing samples.
            flank = np.array([x-9, x-8, x-7, x+7, x+8, x+9])
            others = np.delete(expected, i)
            clear = np.min(abs(flank[:, None]-others), axis=1) >= 5
            vs = rgb[y, flank]
            lum = luminance(vs)
            warm = (vs[:, 0] >= 160) & (vs[:, 1] >= 90) & (vs[:, 0]-vs[:, 2] >= 50) & (lum >= .34)
            # The ROI is chosen from the actual pictured wing; real, bright
            # membrane is required on both sides, outside the stroke.
            bright_left, bright_right = np.count_nonzero(warm[:3]) >= 2, np.count_nonzero(warm[3:]) >= 2
            on_wing = in_wing and np.all(clear) and bright_left and bright_right
            # A gradient can put only one side of a line beside the highlight;
            # keep that evidence separate from a line crossing its interior.
            by_wing = in_wing and np.all(clear) and (bright_left != bright_right)
            if not on_wing and not by_wing and not on_stone:
                continue
            core_at = np.flatnonzero(core[y, x-3:x+4])+x-3
            dark_at = np.flatnonzero(dark[y, x-6:x+7])+x-6
            neighbor = [int(b) for b in dark_at if len(core_at) and min(abs(core_at-b)) <= 4]
            if by_wing:
                bg = float(np.median(lum[warm]))
            else:
                bg = float(np.median(lum[clear])) if np.any(clear) else float(np.median(lum))
            ratios = [contrast(v, bg) for v in luminance(rgb[y, list(core_at)+neighbor])] if len(core_at) else []
            row = dict(line=i+1, y=y, x=int(x), core=bool(len(core_at)), dark=bool(neighbor),
                       contrast=round(max(ratios), 3) if ratios else None)
            if on_stone:
                stone[i].append(row)
            if on_wing:
                wing.append(row)
            if by_wing:
                wing_edge.append(row)
    return dict(size=[w, h], projection=header, registration_dx_dy=shift,
                line_order_left_to_right=names, bright_wing_roi=wing_rect,
                stone_by_line=[summarize(r) for r in stone], bright_wing=summarize(wing), bright_wing_rows=wing,
                wing_highlight_edge=summarize(wing_edge), wing_highlight_edge_rows=wing_edge)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("image", type=Path)
    ap.add_argument("--log", type=Path)
    ap.add_argument("--label")
    ap.add_argument("--reference", type=Path, help="Complete held image, needed only without native projections")
    ap.add_argument("--wing", nargs=4, type=int, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    ap.add_argument("--outline", type=int, nargs=3, default=[30, 22, 32])
    ap.add_argument("--compare", type=Path, help="Baseline measurement JSON of the same volley and tick")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    assert (args.log and args.label) or args.reference
    result = measure(read_rgb(args.image), read_rgb(args.reference) if args.reference else None,
                     args.log, args.label, args.wing, args.outline)
    result.update(image=args.image.name, log=args.log.name if args.log else None,
                  label=args.label, outline_rgb=args.outline)
    if args.compare:
        reference = json.loads(args.compare.read_text(encoding="utf-8"))
        result["same_pixel_wing"] = compare_wing(result, reference)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    print(args.image.name, result["registration_dx_dy"], [r["coverage"] for r in result["stone_by_line"]],
          result["bright_wing"], result["wing_highlight_edge"])


if __name__ == "__main__":
    main()

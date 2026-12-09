"""Match the violet curved blade and brass handle to independently projected native world landmarks."""
import argparse
import json
import math
import re
from pathlib import Path

from PIL import Image


def distance(point, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    denominator = dx * dx + dy * dy
    f = max(0, min(1, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / denominator)) if denominator else 0
    return math.hypot(point[0] - a[0] - f * dx, point[1] - a[1] - f * dy)


def inspect(room, original=False):
    frames = {}
    for seat in (1, 2):
        log = next(room.glob(f"lua_player{seat:02}_*.log")).read_text("utf-8-sig")
        shots = [dict(re.findall(r"(\w+)=([^\s]+)", line)) for line in log.splitlines()
                 if "event=SCYTHECHECK_SCREEN " in line and f"run={room.name}" in line]
        assert [r["stage"] for r in shots] == ["idle", "quarter", "moving", "expired"]
        imgs = {}
        for file in room.glob(f"scythe_{room.name}_p{seat}_*.png"):
            with Image.open(file) as im:
                assert im.size == (1280, 720)
                imgs[file.stem.split(f"_p{seat}_")[1]] = im.convert("RGB")
        assert len(imgs) == 6
        scenes = {}
        for shot in shots[1:3]:
            stage = shot["stage"]
            kx, ky = 1280 / float(shot["width"]), 720 / float(shot["height"])
            def proj(x, y):
                return float(shot[x]) * kx, 720 - float(shot[y]) * ky
            c, r, t = proj("x", "y"), proj("rx", "ry"), proj("tx", "ty")
            def offset(rx, tx):
                return c[0] + (r[0] - c[0]) * rx + (t[0] - c[0]) * tx, c[1] + (r[1] - c[1]) * rx + (t[1] - c[1]) * tx
            tracks = {"blade": ([offset(*p) for p in ((-.61, .53), (-.14, .74), (.31, .51), (.52, .05), (.39, -.48))], (189, 139, 248)),
                      "handle": ([offset(-.62, -.71), offset(.19, 0) if original else offset(.52, .05)], (246, 185, 99))}
            info = {}
            active_pixels = {}
            for kind, (points, rgb) in tracks.items():
                x0 = max(0, int(min(p[0] for p in points)) - 6)
                x1 = min(1280, math.ceil(max(p[0] for p in points)) + 7)
                y0 = max(0, int(min(p[1] for p in points)) - 6)
                y1 = min(720, math.ceil(max(p[1] for p in points)) + 7)
                buckets = {}
                for test in ("idle", stage, "expired"):
                    seen = []
                    for x in range(x0, x1):
                        for y in range(y0, y1):
                            if all(abs(v - w) <= 3 for v, w in zip(imgs[test].getpixel((x, y)), rgb)):
                                d = min(distance((x, y), a, b) for a, b in zip(points, points[1:]))
                                if d <= 5:
                                    seen.append(d)
                                    if test == stage:
                                        active_pixels.setdefault(kind, []).append((x, y))
                    buckets[test] = {"pixels": len(seen), "mean_chord_error_px": round(sum(seen) / len(seen), 2) if seen else None}
                assert buckets[stage]["pixels"] >= (16 if kind == "blade" else 6) + max(buckets[k]["pixels"] for k in ("idle", "expired")), (seat, stage, kind, buckets)
                info[kind] = {"rgb": rgb, "measurements": buckets}
            gap = min(math.dist(v, w) for v in active_pixels["blade"] for w in active_pixels["handle"])
            if not original:
                assert gap <= 2.5, (seat, stage, "gap between blade and handle", gap)
            scenes[stage] = {"projection_center_px": [round(x, 2) for x in c], "age": int(shot["age"]),
                             "blade_to_handle_nearest_core_px": round(gap, 2), "parts": info}
        frames[f"P{seat}"] = scenes
    return {"room": room.name, "original_png": 12, "colour_tolerance": 3, "original_handle": original, "seats": frames}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", type=Path)
    parser.add_argument("--original", action="store_true", help="measure the first room before the handle was extended")
    args = parser.parse_args()
    print(json.dumps(inspect(args.room, args.original), indent=2))

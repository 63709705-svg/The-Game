"""Measure mesh coverage along each client's projected wick-to-wick segment in original Y3 PNGs."""
import argparse
import json
import math
import re
from pathlib import Path

from PIL import Image


def matches(pixel, rgb):
    return all(abs(a - b) <= 3 for a, b in zip(pixel, rgb))


def line_measure(im, a, b, lo=.12, hi=.88):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    bins = set()
    count = 0
    for y in range(max(0, math.floor(min(a[1], b[1]) - 5)), min(im.height, math.ceil(max(a[1], b[1]) + 6))):
        for x in range(max(0, math.floor(min(a[0], b[0]) - 5)), min(im.width, math.ceil(max(a[0], b[0]) + 6))):
            f = ((x - a[0]) * dx + (y - a[1]) * dy) / length ** 2
            if not lo <= f < hi or math.hypot(x - a[0] - f * dx, y - a[1] - f * dy) > 5:
                continue
            if matches(im.getpixel((x, y)), (95, 234, 207)):
                count += 1
                bins.add(min(9, int((f - lo) / (hi - lo) * 10)))
    return {"core_pixels": count, "occupied_sections_of_10": len(bins)}


def candle(im, xy):
    x, y = map(round, xy)
    box = im.crop((x - 12, y - 13, x + 13, y + 23))
    colours = box.getcolors(box.width * box.height)
    return {k: sum(n for n, pixel in colours if matches(pixel, rgb)) for k, rgb in
            (("wax", (246, 183, 101)), ("flame", (255, 230, 141)))}


def inspect(room):
    results = {}
    for seat in (1, 2):
        log = next(room.glob(f"lua_player{seat:02}_*.log")).read_text("utf-8-sig")
        shots = dict()
        for line in log.splitlines():
            if "event=SCEPTERCHECK_SCREEN " in line and f"run={room.name}" in line:
                row = dict(re.findall(r"(\w+)=([^\s]+)", line))
                shots[row["stage"]] = row
        assert list(shots) == ["idle", "short", "removed", "long", "expired"]
        images = {}
        for p in room.glob(f"scepter_{room.name}_p{seat}_*.png"):
            with Image.open(p) as im:
                assert im.size == (1280, 720)
                images[p.stem.split(f"_p{seat}_", 1)[1]] = im.convert("RGB")
        assert len(images) == 7
        data = {}
        for stage, gone in (("short", "removed"), ("long", "expired")):
            s = shots[stage]
            def xy(x, y, r=s):
                return float(r[x]) * 1280 / float(r["width"]), 720 - float(r[y]) * 720 / float(r["height"])
            a, b = xy("x", "y"), xy("tx", "ty")
            assert math.dist(a, b) > 18
            measures = {k: line_measure(images[k], a, b) for k in ("idle", stage, gone)}
            # Candle shafts can overlap the projected chord at either end. Check the unobscured center separately.
            middle = line_measure(images[stage], a, b, .22, .78)
            assert middle["occupied_sections_of_10"] >= 8 and measures[stage]["core_pixels"] >= 20, (seat, stage, measures, middle)
            assert max(measures[k]["core_pixels"] for k in ("idle", gone)) <= 3, (seat, stage, measures)
            posts = {}
            for n in (1, 2):
                p = xy(f"p{n}_x", f"p{n}_y")
                q = candle(images[stage], p)
                assert q["wax"] >= 3 and q["flame"] >= 2, (seat, stage, n, q)
                posts[str(n)] = q
            if stage == "short":
                survivor = xy("p2_x", "p2_y", shots[gone])
                posts["surviving_2"] = candle(images[gone], survivor)
                assert min(posts["surviving_2"].values()) >= 2
            data[stage] = {"a_px": [round(v, 2) for v in a], "b_px": [round(v, 2) for v in b],
                           "projected_span_px": round(math.dist(a, b), 2), "measurements_inner_76pct": measures,
                           "active_central_56pct": middle, "post_pixels": posts}
        results[f"P{seat}"] = data
    return {"room": room.name, "png_count": 14, "line_rgb": [95, 234, 207], "rgb_tolerance": 3, "clients": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", type=Path)
    print(json.dumps(inspect(parser.parse_args().room), indent=2))

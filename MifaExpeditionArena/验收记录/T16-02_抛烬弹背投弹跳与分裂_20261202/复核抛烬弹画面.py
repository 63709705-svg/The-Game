"""Measure the projected bomb cores and first impact ring in original native client PNGs."""
import argparse
import json
import math
import re
from pathlib import Path

from PIL import Image


def has_colour(pixel, colour):
    return all(abs(a - b) <= 3 for a, b in zip(pixel, colour))


def core(im, cx, cy):
    red = (255, 103, 87)
    points = [(x, y) for x in range(round(cx) - 17, round(cx) + 18)
              for y in range(round(cy) - 17, round(cy) + 18)
              if has_colour(im.getpixel((x, y)), red)]
    if not points:
        return {"pixels": 0}
    x, y = (sum(c) / len(points) for c in zip(*points))
    return {"pixels": len(points), "observed_center": [round(x, 2), round(y, 2)],
            "projection_error_px": round(math.hypot(x - cx, y - cy), 2)}


def inspect(room):
    frames = {}
    stages = ["idle", "throw", "bounce", "split", "ended"]
    expected = [[], [1], [2], [3, 4], []]
    for seat in (1, 2):
        log = next(room.glob(f"lua_player{seat:02}_*.log")).read_text("utf-8-sig")
        shots = [dict(re.findall(r"(\w+)=([^\s]+)", line)) for line in log.splitlines()
                 if "event=HEXBOMBCHECK_SCREEN " in line and f"run={room.name}" in line]
        assert [r["stage"] for r in shots] == stages
        images, bodies, rings = {}, {}, {}
        files = sorted(room.glob(f"hexbomb_{room.name}_p{seat}_*.png"))
        assert len(files) == 8
        for path in files:
            stage = path.stem.split(f"_p{seat}_", 1)[1]
            with Image.open(path) as im:
                assert im.size == (1280, 720)
                images[stage] = im.convert("RGB")
        for shot, nodes in zip(shots, expected):
            stage = shot["stage"]
            assert int(shot["viewer"]) == seat and int(shot["visible"]) == len(nodes)
            observed = []
            for n in nodes:
                age = int(shot[f"n{n}_age"])
                assert age == (6 if n == 1 else 4)
                cx = float(shot[f"n{n}_x"]) * 1280 / float(shot["width"])
                cy = 720 - float(shot[f"n{n}_y"]) * 720 / float(shot["height"])
                readings = {k: core(images[k], cx, cy) for k in ("idle", stage, "ended")}
                active = readings[stage]
                assert active["pixels"] >= 40 and active["projection_error_px"] <= 9, (seat, stage, n, readings)
                assert readings["idle"]["pixels"] <= 3 and readings["ended"]["pixels"] <= 3, (seat, stage, n, readings)
                bodies[f"{stage}_n{n}"] = {"projection": [round(cx, 2), round(cy, 2)], "age": age,
                                          "readings": readings}
                observed.append(active["observed_center"])
            if stage == "split":
                split_distance = round(math.dist(*observed), 2)
                assert split_distance > 30
            ring_box = images[stage].crop((300, 150, 1060, 580))
            palette = ring_box.getcolors(maxcolors=ring_box.width * ring_box.height)
            rings[stage] = sum(n for n, colour in palette if has_colour(colour, (255, 238, 159)))
        for stage in ("bounce", "split"):
            assert rings[stage] >= 120 + max(rings["idle"], rings["ended"]), (seat, rings)
        frames[f"P{seat}"] = {"core_rgb": [255, 103, 87], "rgb_tolerance": 3, "screenshot_size": [1280, 720],
                               "core_regions": bodies, "split_center_distance_px": split_distance,
                               "impact_ring_rgb": [255, 238, 159], "ring_roi": [300, 150, 1060, 580],
                               "ring_pixels_by_stage": rings}
    return {"room": room.name, "png_count": 16, "clients": frames}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", type=Path)
    print(json.dumps(inspect(parser.parse_args().room), indent=2))

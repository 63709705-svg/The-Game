"""Read the pips as distinct connected components in original Y3 PNGs and check the impact ring."""
import argparse
import json
import math
import re
from pathlib import Path
from PIL import Image

BASE, PIP, RING = (112, 90, 206), (255, 238, 181), (255, 238, 159)


def color(rgb, expected):
    return all(abs(a-b) <= 3 for a, b in zip(rgb, expected))


def components(pixels):
    chunks = []
    while pixels:
        stack = [pixels.pop()]
        group = []
        while stack:
            x, y = stack.pop()
            group.append((x, y))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nxt = x+dx, y+dy
                    if nxt in pixels:
                        pixels.remove(nxt)
                        stack.append(nxt)
        if len(group) >= 3:
            chunks.append({"pixels": len(group), "xy": [round(sum(k)/len(group), 2) for k in zip(*group)]})
    return sorted(chunks, key=lambda q: tuple(reversed(q["xy"])))


def inspect(room):
    data = {}
    for seat in (1, 2):
        log = next(room.glob(f"lua_player{seat:02d}_*.log")).read_text("utf-8-sig")
        shots = [dict(re.findall(r"(\w+)=([^\s]+)", line)) for line in log.splitlines()
                 if f"run={room.name}" in line and "event=DICECHECK_SCREEN " in line]
        assert [r["stage"] for r in shots] == ["idle", "rolling", "face_low", "face_high", "blast", "expired"]
        images = {}
        for path in room.glob(f"dice_{room.name}_p{seat}_*.png"):
            with Image.open(path) as im:
                assert im.size == (1280, 720)
                images[path.stem.split(f"_p{seat}_", 1)[1]] = im.convert("RGB")
        assert len(images) == 8
        measured = {}
        for r in shots[1:4]:
            stage = r["stage"]
            sx, sy = 1280/float(r["width"]), 720/float(r["height"])
            cx, cy = float(r["x"])*sx, 720-float(r["y"])*sy
            scale = float(r["scale"])*sy
            a = -float(r["rotation"])
            samples = {}
            for k in ("idle", stage, "expired"):
                pip = set()
                faces = 0
                radius = math.ceil(31*scale)
                for x in range(round(cx)-radius, round(cx)+radius+1):
                    for y in range(round(cy)-radius, round(cy)+radius+1):
                        dx, dy = x-cx, y-cy
                        u, v = dx*math.cos(a)+dy*math.sin(a), -dx*math.sin(a)+dy*math.cos(a)
                        if max(abs(u), abs(v)) > 19.5*scale + 1:
                            continue
                        p = images[k].getpixel((x, y))
                        if color(p, PIP):
                            pip.add((x, y))
                        if color(p, BASE):
                            faces += 1
                samples[k] = {"base_pixels": faces, "pips": components(pip)}
            main = samples[stage]
            assert main["base_pixels"] >= 100 + max(samples[k]["base_pixels"] for k in ("idle", "expired")), (seat, stage, samples)
            assert len(main["pips"]) == int(r["display"]), (seat, stage, samples)
            if stage.startswith("face_"):
                count = 1 if stage == "face_low" else 6
                assert len(main["pips"]) == count
                # The settled six has two columns, each with three dots; one sits at the center.
                expected = [(0, 0)] if count == 1 else [(u, v) for u in (-11, 11) for v in (-11, 0, 11)]
                for u, v in expected:
                    assert min(math.dist(q["xy"], (cx+u*scale, cy+v*scale)) for q in main["pips"]) <= 3.25, (seat, stage, main)
            assert not samples["idle"]["pips"] and not samples["expired"]["pips"]
            measured[stage] = {"projected_center_px": [round(cx, 2), round(cy, 2)], "angle_deg": round(-math.degrees(a), 2), "images": samples}
        ring = shots[4]
        sx, sy = 1280/float(ring["width"]), 720/float(ring["height"])
        cx, cy = float(ring["cx"])*sx, 720-float(ring["cy"])*sy
        rx, ry = float(ring["rx"])*sx, float(ring["ry"])*sy
        records = {}
        for stage in ("idle", "blast", "expired"):
            sectors = set()
            count = 0
            for x in range(max(0, int(cx-rx*1.35)), min(1280, math.ceil(cx+rx*1.35)+1)):
                for y in range(max(0, int(cy-ry*1.35)), min(720, math.ceil(cy+ry*1.35)+1)):
                    nx, ny = (x-cx)/rx, (y-cy)/ry
                    if .68 < math.hypot(nx, ny) < 1.32 and color(images[stage].getpixel((x, y)), RING):
                        count += 1
                        sectors.add(int((math.atan2(ny, nx) % math.tau)/math.tau*16) % 16)
            records[stage] = {"pixels": count, "sectors_of_16": len(sectors)}
        assert records["blast"]["sectors_of_16"] >= 12 and records["blast"]["pixels"] >= 80 + max(records[k]["pixels"] for k in ("idle", "expired"))
        measured["blast"] = {"center": [round(cx, 2), round(cy, 2)], "half_extent_px": [round(rx, 2), round(ry, 2)], "images": records}
        data[f"P{seat}"] = measured
    return {"room": room.name, "native_png": 16, "colour_tolerance": 3, "clients": data}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", type=Path)
    print(json.dumps(inspect(parser.parse_args().room), indent=2))

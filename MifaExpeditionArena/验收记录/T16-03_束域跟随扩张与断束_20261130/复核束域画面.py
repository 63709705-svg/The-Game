"""Measure the HUD ring in untouched seat screenshots using its published RGB value."""
import argparse
import json
import math
import re
from pathlib import Path

from PIL import Image, ImageChops


def visible_ring(image):
    masks = []
    for component, value in zip(image.convert("RGB").split(), (143, 247, 255)):
        masks.append(component.point([255 if abs(i - value) <= 2 else 0 for i in range(256)]))
    return ImageChops.darker(masks[0], ImageChops.darker(masks[1], masks[2]))


def measure(room, partial):
    result = {}
    for seat in (1, 2):
        log = next(room.glob(f"lua_player{seat:02}_*.log"))
        samples = {}
        for line in log.read_text(encoding="utf-8").splitlines():
            if "event=BEAMAURA_SCREEN " not in line or f" run={room.name}" not in line:
                continue
            fields = dict(re.findall(r"(\w+)=([^\s]+)", line))
            stage = fields["stage"]
            assert stage not in samples and int(fields["viewer"]) == seat
            filename = f"beamaura_{room.name}_p{seat}_{stage}.png"
            with Image.open(room / filename) as image:
                width, height = image.size
                assert (width, height) == (1280, 720)
                mask = visible_ring(image)
            count = mask.histogram()[255]
            box = mask.getbbox()
            sample = {"frame": filename, "tick": int(fields["tick"]), "ring_pixels": count,
                      "pixel_bbox_xyxy_exclusive": box, "hud_shown": fields["shown"] == "1",
                      "world_radius_cm": float(fields["radius"])}
            if fields["shown"] == "0":
                assert count == 0, (seat, stage, count)
            elif seat == 1:
                scale_x = width / float(fields["width"])
                scale_y = height / float(fields["height"])
                cx = float(fields["cx"]) * scale_x
                cy = height - float(fields["cy"]) * scale_y
                rx = float(fields["rx"]) * scale_x
                ry = float(fields["ry"]) * scale_y
                assert box and count >= 80, (seat, stage, count)
                left, top, right, bottom = box
                actual = ((left+right-1)/2, (top+bottom-1)/2, (right-left)/2, (bottom-top)/2)
                expected = (cx, cy, rx, ry)
                # Ground perspective shifts the polygon bounds slightly toward the camera.
                assert all(abs(a-b) < 5 for a, b in zip(actual, expected)), (stage, actual, expected)
                sample["projected_center_and_half_extents_px"] = [round(n, 2) for n in expected]
                sample["measured_center_and_half_extents_px"] = actual
            else:
                assert count > 0, (seat, stage)
            samples[stage] = sample
        required = {"idle","small","full","moved"}
        if not partial:
            required.add("ended")
        assert set(samples) == required, (seat, samples.keys())
        result[f"p{seat}"] = samples
    owner = result["p1"]
    first = owner["small"]["measured_center_and_half_extents_px"]
    full = owner["full"]["measured_center_and_half_extents_px"]
    moved = owner["moved"]["measured_center_and_half_extents_px"]
    assert full[2] > 2*first[2] and math.dist(first[:2], full[:2]) < 5
    assert math.dist(full[:2], moved[:2]) > 100
    return {"run": room.name, "partial": partial, "rgb": [143,247,255],
            "channel_tolerance": 2, "measurements": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", type=Path)
    parser.add_argument("--partial", action="store_true", help="first room ending before range exit")
    args = parser.parse_args()
    print(json.dumps(measure(args.room, args.partial), ensure_ascii=False, indent=2))

"""Check both viewers' blade pixels against the endpoints recorded by the game."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from PIL import Image, ImageChops

MINT = (165, 245, 215)
STAGES = ("expansion_level_17", "expansion_level_18", "idle", "first_turn", "second_turn", "ended")


def mint_pixels(image):
    masks = [ch.point([255 if abs(i-v) <= 2 else 0 for i in range(256)])
             for ch, v in zip(image.convert("RGB").split(), MINT)]
    mask = ImageChops.darker(masks[0], ImageChops.darker(masks[1], masks[2]))
    box = mask.getbbox()
    if not box:
        return []
    return [(x, y) for y in range(box[1], box[3]) for x in range(box[0], box[2]) if mask.getpixel((x, y))]


def check_blade(pixels, log, width, height):
    sx, sy = width / float(log["width"]), height / float(log["height"])
    x, y = float(log["x"]) * sx, height - float(log["y"]) * sy
    tx, ty = float(log["tx"]) * sx, height - float(log["ty"]) * sy
    dx, dy = tx - x, ty - y
    length = math.hypot(dx, dy)
    ux, uy = dx/length, dy/length
    # The grip and guard use different colors. Select a loose region around the entire blade first.
    blade = []
    for px, py in pixels:
        u, v = ux*(px-x)+uy*(py-y), -uy*(px-x)+ux*(py-y)
        if -6 <= u <= length+6 and abs(v) <= 9:
            blade.append((px, py, u, v))
    assert len(blade) >= 24, (log["stage"], len(blade))
    mx = sum(p[0] for p in blade)/len(blade)
    my = sum(p[1] for p in blade)/len(blade)
    var_x = sum((p[0]-mx)**2 for p in blade)
    var_y = sum((p[1]-my)**2 for p in blade)
    cov = sum((p[0]-mx)*(p[1]-my) for p in blade)
    measured = .5*math.atan2(2*cov,var_x-var_y)
    angle_error = abs(math.degrees((measured-math.atan2(dy,dx)+math.pi/2)%math.pi-math.pi/2))
    distances = [abs(p[3]) for p in blade]
    coverage = (max(p[2] for p in blade)-min(p[2] for p in blade))/length
    assert coverage >= .58 and angle_error < 5 and max(distances) <= 5
    return {"projected_grip_px":[round(x,2),round(y,2)],"projected_tip_px":[round(tx,2),round(ty,2)],
            "blade_mint_pixels":len(blade),"outside_region_mint_pixels":len(pixels)-len(blade),
            "pixel_axis_error_degrees":round(angle_error,2),"maximum_cross_axis_distance_px":round(max(distances),2),
            "fraction_of_grip_to_tip_covered_by_mint":round(coverage,3)}


def measure(room):
    seats = {}
    for seat in (1, 2):
        path = next(room.glob(f"lua_player{seat:02}_*.log"))
        events = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            if "event=ORBITCHECK_SCREEN " in line:
                fields = dict(re.findall(r"(\w+)=([^\s]+)",line))
                assert fields["run"] == room.name and int(fields["viewer"]) == seat
                assert fields["stage"] not in events
                events[fields["stage"]] = fields
        assert set(events) == set(STAGES[2:])
        frames = {}
        for stage in STAGES:
            file = room / f"orbit_{room.name}_p{seat}_{stage}.png"
            with Image.open(file) as image:
                assert image.size == (1280,720)
                entry = {"file":file.name,"size_px":image.size,"sha256":sha256(file.read_bytes()).hexdigest()}
                if stage in events:
                    log = events[stage]
                    pixels = mint_pixels(image)
                    entry.update(tick=int(log["tick"]),frame_mint_pixels=len(pixels))
                    if stage in ("first_turn","second_turn"):
                        assert log["shown"] == "1"
                        entry.update(age=int(log["age"]),world_angle_degrees=float(log["angle"]))
                        entry.update(check_blade(pixels,log,*image.size))
                    else:
                        assert log["shown"] == "0" and not pixels
                frames[stage] = entry
        seats[str(seat)] = frames
    return {"run":room.name,"rgb":MINT,"channel_tolerance":2,"seats":seats}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    args = parser.parse_args()
    result = measure(args.room)
    (args.room / "画面复核.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    for seat, stages in result["seats"].items():
        print(seat,[(s, stages[s]["blade_mint_pixels"],stages[s]["pixel_axis_error_degrees"]) for s in ("first_turn","second_turn")])

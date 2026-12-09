"""Recompute T02-04 from both native Y3 seat logs and MP_001's collision outline."""
import argparse
import hashlib
import json
import re
from itertools import groupby
from math import dist
from pathlib import Path

from verify_map_layout import pairs, table
from verify_orb_mod import read
from verify_choices import events, one, require


LAYOUT = Path(__file__).resolve().parents[1] / "maps/EntryMap/script/mifa_map_layout.lua"
STAGES = ("camp", "split_ns", "push_ns", "slide_ns", "retreat_ns",
          "split_ew", "push_ew", "slide_ew", "retreat_ew", "return")


def xy(row, x="x", y="y"):
    return float(row[x]), float(row[y])


def inside_clearance(point, walls, half):
    # Positive only on the inside and clear of all solid rectangular wall segments, including their caps.
    x, y = point
    crossings = 0
    clearance = float("inf")
    for (ax, ay), (bx, by) in walls:
        if (ay > y) != (by > y) and ax == bx and ax > x:
            crossings += 1
        dx = max(min(ax, bx)-x, x-max(ax, bx))
        dy = max(min(ay, by)-y, y-max(ay, by))
        clearance = min(clearance, max(dx, dy)-half)
    return clearance if crossings % 2 else -abs(clearance)


def audit_seat(path, seat, walls, half):
    rows = read(path)
    require(rows[0]["client"] == str(seat) and rows[0]["run"] == path.parent.name, "Mixed seat or run")
    one(rows, "CAMPAIR_END", failures=0)
    samples = events(rows, "CAMPAIR_SAMPLE")
    require(tuple(k for k, _ in groupby(r["stage"] for r in samples)) == STAGES, "Missing or disordered route")
    begin = one(rows, "CAMPAIR_BEGIN", step_ticks=1, hz=20, owners=2)
    focus_limit = float(begin["focus_cm"])
    screen_limit = float(begin["screen_fraction"])
    require([int(r["step"]) for r in samples] == list(range(1, len(samples)+1)), "Missing capture step")
    battle_ticks = [int(r["tick"]) for r in samples if r["stage"] != "camp"]
    require(all(b == a+1 for a,b in zip(battle_ticks, battle_ticks[1:])), "Missing battle tick")
    unit_ids = {(r["own"], r["other"]) for r in samples}
    require(len(unit_ids) == 1 and samples[0]["own"] != samples[0]["other"], "Camera subjects changed")
    stats = dict(samples=len(samples), battle_samples=len(battle_ticks), sample_every_ticks=1, source=path.name,
                 source_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    own_errors, peer_separations, center_offsets, clearances = [], [], [], []
    viewports = set()
    for r in samples:
        pos = xy(r)
        focus = xy(r, "fx", "fy")
        peer = xy(r, "peer_x", "peer_y")
        clearance = min(inside_clearance(pos, walls, half), inside_clearance(focus, walls, half))
        require(clearance > 0, f"{r['stage']} tick {r['tick']}: outside the playable wall")
        error = dist(pos, focus)
        require(error <= focus_limit and r["following"] == "1" and r["seat"] == str(seat),
                f"{r['stage']} tick {r['tick']}: lost own hero ({error:.2f} cm)")
        require(error < dist(peer, focus), "Local focus is closer to the other hero")
        width, height = xy(r, "width", "height")
        viewports.add((int(width), int(height)))
        sx, sy = xy(r, "sx", "sy")
        require(width > 0 and height > 0, "Invalid local viewport")
        offset = max(abs(sx/width-.5), abs(sy/height-.5))
        require(offset <= screen_limit, "Local hero is not near the centre of its own viewport")
        clearances.append(clearance)
        own_errors.append(error)
        center_offsets.append(offset)
        peer_separations.append(dist(pos, peer))
    stats.update(max_focus_error_cm=round(max(own_errors), 3), min_inside_clearance_cm=round(min(clearances), 3),
                 max_screen_center_offset_fraction=round(max(center_offsets), 5),
                 viewports_px=sorted(viewports), max_separation_cm=round(max(peer_separations), 2))
    stages = {stage:[r for r in samples if r["stage"] == stage] for stage in STAGES}
    faces = {}
    for route, face, axis, sign in (("ns","north" if seat==1 else "south",0,1 if seat==1 else -1),
                                   ("ew","east" if seat==1 else "west",1,1 if seat==1 else -1)):
        push = stages["push_"+route]
        slide = stages["slide_"+route]
        retreat = stages["retreat_"+route]
        commands = [r for r in events(rows, "INPUT", player=seat, source="injected")
                    if int(push[0]["tick"])-1 <= int(r["tick"]) <= int(push[-1]["tick"])]
        mask, heading = {"north":("1","0"), "south":("4","180"), "east":("8","90"), "west":("2","270")}[face]
        require([r["mask"] for r in commands] == [mask,"0"] and commands[0]["heading"] == heading,
                "Missing outward owner input or release at the "+face+" wall")
        release = int(commands[1]["tick"])
        tip = xy(push[-1])
        near_wall = inside_clearance(tip, walls, half)
        along = abs(xy(slide[-1])[1-axis]-xy(slide[0])[1-axis])
        back = sign * (xy(retreat[0])[axis]-xy(retreat[-1])[axis])
        require(tip[axis]*sign > 4000 and 0 < near_wall <= float(begin["wall_stop_max"]) and along > 200 and back > 200,
                f"P{seat} {face}: missed the edge, slide or retreat ({tip}, {near_wall}, {along}, {back})")
        tail = [xy(r) for r in push if release-20 <= int(r["tick"]) < release]
        drift = max(dist(p, tip) for p in tail)
        require(len(tail) == 20 and drift <= float(begin["held_drift_max"]), f"P{seat} failed to stop against the {face} wall")
        require(dist(tip, xy(push[-1], "fx", "fy")) <= 40, f"P{seat} camera did not settle at the {face} wall")
        faces[face] = dict(at_wall_cm=tip, wall_clearance_cm=round(near_wall, 2),
                           slide_cm=round(along, 2), retreat_cm=round(back, 2), last_second_held_drift_cm=round(drift, 2))
    stats["walls"] = faces
    stats["distance_from_camp_on_return_cm"] = round(dist(xy(samples[0]), xy(samples[-1])), 2)
    require(stats["distance_from_camp_on_return_cm"] <= 100, "Hero failed to return to camp")
    return stats, samples


def verify(folder):
    layout = LAYOUT.read_text(encoding="utf-8")
    vertices = pairs(table(layout, "boundary"))
    walls = list(zip(vertices, vertices[1:]+vertices[:1]))
    half = int(re.search(r"wall_thickness\s*=\s*(\d+)", layout)[1])/2
    seats, samples = {}, {}
    for seat in (1, 2):
        path, = folder.glob(f"lua_player{seat:02d}_*.log")
        seats[seat], samples[seat] = audit_seat(path, seat, walls, half)
    require(len(samples[1]) == len(samples[2]), "Two seats have different sampling windows")
    for a, b in zip(samples[1], samples[2]):
        require((a["tick"], a["stage"], a["own"], a["other"]) == (b["tick"], b["stage"], b["other"], b["own"]),
                "The two clients disagree on the stage, tick or hero")
        require(dist(xy(a), xy(b,"peer_x","peer_y")) <= .1 and dist(xy(b), xy(a,"peer_x","peer_y")) <= .1,
                "The two clients disagree on their heroes' world positions")
    return dict(run=folder.name, seats=seats, stages=STAGES, passed=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log_dir", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = json.dumps(verify(args.log_dir), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(report+"\n", encoding="utf-8")
    print(report)

"""Recompute both T02-05 crossings from the native local HUD, camera and simulation logs."""
import argparse
from hashlib import sha256
from itertools import groupby
import json
from math import atan2, degrees, dist
from pathlib import Path
import struct

from verify_orb_mod import read
from verify_choices import events, one, require


STAGES = ("before", "cross_out", "after_out", "cross_back", "after_back")


def xy(row, x, y):
    return float(row[x]), float(row[y])


def angle_difference(a, b):
    return abs((a - b + 180) % 360 - 180)


def png_info(folder, name):
    path = folder / name
    data = path.read_bytes()
    require(data[:8] == b"\x89PNG\r\n\x1a\n" and data[-8:] == b"IEND\xaeB`\x82", f"Incomplete {name}")
    require(struct.unpack(">II", data[16:24]) == (1920, 1080), f"Wrong capture size in {name}")
    return sha256(data).hexdigest()


def audit(path, seat, capture_dir):
    rows = read(path)
    require(rows[0]["client"] == str(seat) and rows[0]["run"] == path.parent.name, "Wrong run or client")
    one(rows, "IDPAIR_END", failures=0, owners=2)
    cases = events(rows, "IDPAIR_CASE", owners=2, **{"pass": 1})
    for name in ("camp", "start"):
        require(sum(r.get("name") == name for r in cases) == 1, f"Missing shared {name} check")
    if seat == 1:
        one(rows, "META_NATIVE_PROBE", player=1, action="start")
    one(rows, "IDPAIR_BEGIN", owners=2, step_ticks=1, hz=20)
    minimap = one(rows, "IDPAIR_MINIMAP", seat=seat)
    mw,mh = xy(minimap, "width", "height")
    projected = {key: tuple(map(float,minimap[key].split(","))) for key in ("center","north","south","east","west")}
    cx,cy = projected["center"]
    require(mw > 0 and mh > 0 and abs(cx-mw/2) < 1 and abs(cy-mh/2) < 1, "Wrong minimap framing")
    for key,(x,y) in projected.items():
        require(-1 <= x <= mw+1 and -1 <= y <= mh+1, f"Minimap {key} is out of bounds")
    for key,axis,sign in (("north",0,1),("south",0,-1),("east",1,-1),("west",1,1)):
        p = projected[key]
        require(.44 <= sign*(p[axis]-(cx,cy)[axis])/(mw,mh)[axis] <= .51 and
                abs(p[1-axis]-(cx,cy)[1-axis]) <= 2, f"Minimap compressed or rotated at {key}")
    sources = {i: [r["mask"] for r in events(rows, "INPUT", player=i, source="injected")] for i in (1, 2)}
    require(sources == {1:["8","0","2","0"], 2:["2","0","8","0"]}, f"Missing owner movement or release: {sources}")
    views = events(rows, "IDPAIR_VIEW", seat=seat)
    require(views and tuple(k for k, _ in groupby(r["stage"] for r in views)) == STAGES, "Incomplete route")
    steps = list(range(1, len(views)+1))
    require([int(r["step"]) for r in views] == steps, "Missing camera samples")
    require(all(int(b["tick"]) == int(a["tick"])+1 and int(b["counter_ns"]) > int(a["counter_ns"])
                for a,b in zip(views,views[1:])), "Broken native game or QPC sample clock")
    marks = {}
    for actor in (1,2):
        badges = events(rows, "IDPAIR_BADGE", seat=seat, actor=actor)
        require([int(r["step"]) for r in badges] == steps, "Missing badge samples")
        marks[actor] = badges

    max_ring_error = max_heading_error = max_focus_error = 0
    arrow_motion_errors = []
    units, models = {}, set()
    for i, view in enumerate(views):
        step, stage = i+1, view["stage"]
        scale = float(view["scale"])
        require(scale > 0 and view["following"] == "1", f"P{seat} step {step}: invalid viewport or camera")
        own, other = marks[seat][i], marks[3-seat][i]
        focus_error = dist(xy(view,"fx","fy"), xy(own,"x","y"))
        require(focus_error <= 160, f"P{seat} step {step}: camera left its hero")
        max_focus_error = max(max_focus_error,focus_error)
        for r in (own,other):
            actor = int(r["actor"])
            mode = "1" if actor == seat else "0"
            units.setdefault(actor,r["unit"])
            models.add(r["model"])
            require(r["stage"] == stage and r["tick"] == view["tick"] and r["model"] != "0"
                    and r["unit"] == r["widget_unit"] == units[actor], f"P{seat} step {step}: wrong subject")
            require(r["label"] == r["plate"] == "1" and r["ring"] == r["arrow"] == mode
                    and r["caption"] == (f"P{actor}·我" if actor == seat else f"P{actor}"),
                    f"P{seat} step {step}: wrong identity or widget visibility")
            sx, sy = xy(r,"sx","sy")
            lx, ly = xy(r,"lx","ly")
            require(0 < sx < float(view["width"]) and 0 < sy < float(view["height"])
                    and abs(lx-sx)/scale < 22 and 75 < (ly-sy)/scale < 190,
                    f"P{seat} step {step}: detached P{actor} nameplate {[lx,ly,sx,sy,scale]}")
        hsep = abs(float(own["lx"])-float(other["lx"]))/scale
        vsep = abs(float(own["ly"])-float(other["ly"]))/scale
        require(hsep >= 61 or vsep >= 28, f"P{seat} step {step}: nameplates overlap ({hsep:.1f}, {vsep:.1f})")
        sx,sy = xy(own,"sx","sy")
        rx,ry = xy(own,"rx","ry")
        ax,ay = xy(own,"ax","ay")
        hx,hy = xy(own,"hx","hy")
        ring_error = dist((rx,ry),(sx,sy))/scale
        heading = degrees(atan2(hy-sy,hx-sx))
        arrow_error = angle_difference(heading, degrees(atan2(ay-ry,ax-rx)))
        require(ring_error < 20 and 49 <= dist((rx,ry),(ax,ay))/scale <= 65,
                f"P{seat} step {step}: misplaced local foot mark or arrow")
        # Native rotation may update a presentation frame behind a change of direction.
        # Check the actual arrow relative to the independently projected facing once motion is steady.
        if i >= 4 and views[i-4]["stage"] == stage and stage.startswith("cross_"):
            older = marks[seat][i-4]
            if dist(xy(older,"x","y"),xy(own,"x","y")) >= 12 and angle_difference(float(own["facing"]),float(older["facing"])) < 5:
                arrow_motion_errors.append(max(arrow_error, angle_difference(float(own["rot"]), -heading)))
        max_ring_error = max(max_ring_error,ring_error)
    require(len(models) == 1 and len(set(units.values())) == 2, "Two heroes must share one model and retain separate unit IDs")
    require(arrow_motion_errors and max(arrow_motion_errors) < 12, f"Native facing arrow error {max(arrow_motion_errors, default=-1):.1f}°")
    max_heading_error = max(arrow_motion_errors)
    captures = events(rows,"IDPAIR_CAPTURE",seat=seat)
    require([r["stage"] for r in captures] == ["camp", *STAGES], "Missing or disordered screenshots")
    stages = {}
    for cap in captures:
        if cap["stage"] == "camp":
            require(cap["step"] == "0" and cap["_index"] < views[0]["_index"], "Missing initial camp")
            stages["camp"] = dict(tick=int(cap["tick"]),counter_ns=int(cap["counter_ns"]))
            if capture_dir:
                name = f"idpair_{path.parent.name}_p{seat}_camp.png"
                require(cap["native"] == "1" and cap["name"] == name, "Unexpected camp screenshot")
                stages["camp"].update(png=name,sha256=png_info(capture_dir,name))
            continue
        stage, i = cap["stage"], int(cap["step"])-1
        require(views[i]["stage"] == stage and views[i]["tick"] == cap["tick"], "Screenshot not aligned to native sample")
        a,b = marks[1][i],marks[2][i]
        gap = dist(xy(a,"x","y"),xy(b,"x","y"))
        signed = float(a["y"])-float(b["y"])
        stage_gaps = [dist(xy(p,"x","y"),xy(q,"x","y")) for p,q in zip(marks[1],marks[2]) if p["stage"] == stage]
        if stage.startswith("cross_"):
            require(gap <= 125 and gap <= min(stage_gaps)+34, f"{stage}: capture too far from actual closest approach")
            require(i >= 3 and all(dist(xy(marks[n][i-3],"x","y"),xy(marks[n][i],"x","y")) > 10 for n in (1,2)),
                    f"{stage}: one hero was stationary at crossing")
        else:
            require(signed * (1 if stage == "after_out" else -1) >= 620, f"{stage}: heroes did not exchange sides")
            focus = xy(views[i],"fx","fy")
            require(dist(focus,xy(marks[seat][i],"x","y")) < .25*dist(focus,xy(marks[3-seat][i],"x","y")),
                    f"{stage}: local perspective is not centered on its own hero")
        info = dict(step=i+1,tick=int(cap["tick"]),counter_ns=int(cap["counter_ns"]),gap_cm=round(gap,2),
                    closest_cm=round(min(stage_gaps),2),p1_y_minus_p2_y_cm=round(signed,2))
        for n in (1,2):
            r = marks[n][i]
            info[f"P{n}"] = dict(world_xy=xy(r,"x","y"),projected_foot_px=xy(r,"sx","sy"),nameplate_px=xy(r,"lx","ly"),
                                  caption=r["caption"],ring=r["ring"]=="1",arrow=r["arrow"]=="1")
        if capture_dir:
            name = f"idpair_{path.parent.name}_p{seat}_{stage}.png"
            require(cap["native"] == "1" and cap["name"] == name, "Unexpected screenshot name")
            info["png"] = name
            info["sha256"] = png_info(capture_dir,name)
        stages[stage] = info
    return dict(samples=len(views),model=int(next(iter(models))),unit_ids=units,source=path.name,
                native_minimap=dict(control_size=[mw,mh],world_probes_cm=6000,coordinates=projected),
                log_sha256=sha256(path.read_bytes()).hexdigest(),max_focus_error_cm=round(max_focus_error,2),
                max_ring_error_ui=round(max_ring_error,2),steady_movement_max_arrow_error_degrees=round(max_heading_error,2),
                captures=stages), views, marks


def verify(dirpath, capture_dir):
    seats, data = {}, {}
    for seat in (1,2):
        logs = list(dirpath.glob(f"lua_player{seat:02d}_*.log"))
        require(len(logs) == 1, f"Expected one P{seat} native log")
        details,views,marks = audit(logs[0],seat,capture_dir)
        seats[f"P{seat}"] = details
        data[seat] = views, marks
    require(len(data[1][0]) == len(data[2][0]), "Mismatched seat clocks")
    for i,(first,second) in enumerate(zip(data[1][0],data[2][0])):
        require(first["stage"] == second["stage"] and first["tick"] == second["tick"], "Clients disagree on route/tick")
        for actor in (1,2):
            a,b = data[1][1][actor][i],data[2][1][actor][i]
            require((a["unit"],a["model"]) == (b["unit"],b["model"]) and dist(xy(a,"x","y"),xy(b,"x","y")) <= .1,
                    "Clients disagree on actor identity/position")
    return dict(run=dirpath.name,passed=True,seats=seats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log_dir",type=Path)
    parser.add_argument("--capture-dir",type=Path,help="Verify all twelve completed 1920x1080 native files")
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    report = json.dumps(verify(args.log_dir,args.capture_dir),ensure_ascii=False,indent=2)
    if args.out:
        args.out.write_text(report+"\n",encoding="utf-8")
    print(report)

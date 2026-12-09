"""Verify the two single-client MP_001 field checks from original Y3 logs."""

import argparse
import json
import math
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_log(path, mode):
    events = []
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        if "[MIFA]" in line:
            tokens = line.split("[MIFA]", 1)[1].split()
            events.append(dict(token.split("=", 1) for token in tokens if "=" in token))
    require(bool(events), f"No Y3 events in {path}")
    runs = {event["run"] for event in events}
    require(len(runs) == 1 and {event["client"] for event in events} == {"1"}, "Expected one single-player run")
    endings = [e for e in events if e["event"] == "FIELD_END"]
    require(len(endings) == 1 and endings[0]["camera"] == mode, f"Missing {mode} completion")
    failed = [row["name"] for row in events if row["event"] == "FIELD_TEST" and row["pass"] != "1"]
    require(not failed and int(endings[0].get("failures", 0)) == 0, f"Field test failures: {failed}")
    cameras = {e["view"]: e for e in events if e["event"] == "FIELD_CAMERA"}
    return runs.pop(), events, cameras


def same_hero(cameras):
    units = {c["unit"] for c in cameras.values()}
    require(len(units) == 1, "Unit identity changed")
    for camera in cameras.values():
        require(all(camera[key] == "1" for key in ("exists", "alive", "vision")), "Hero lost existence or vision")


def near(row, key, value, tolerance):
    require(abs(float(row[key]) - value) <= tolerance, f"{row['view']} {key}={row[key]} expected {value}")


def check_play(path):
    run, events, cameras = read_log(path, "play")
    same_hero(cameras)
    checks = {e["name"]: e for e in events if e["event"] == "FIELD_TEST"}
    expected = {"old_boundary", "rock_stops", "route_around_rock", "camera_recovers",
                "wall_north", "wall_south", "wall_east", "wall_west",
                "stump_stops", "stump_bypass", "pillar_stops", "pillar_bypass"}
    require(expected <= checks.keys(), "Missing a navigation or camera test")
    require(all(checks[k]["pass"] == "1" for k in expected), "A navigation or camera test failed")
    require(any(e["event"] == "FIELD_CAMERA_CHALLENGE" for e in events), "Missing attempted camera perturbation")
    for label in ("spawn", "locked", "walk", "rock", "bypass", "return", "moving_cast",
                  "north", "south", "east", "west", "props"):
        camera = cameras[label]
        require(camera["following"] == "1", f"Camera did not follow during {label}")
        near(camera, "distance", 31, 1)
        near(camera, "yaw", math.radians(270), 0.015)
        near(camera, "pitch", math.radians(56), 0.015)
        near(camera, "fov", 35, 0.1)
        require(float(camera["wy"]) > 100 and float(camera["dx"]) > 100 and
                abs(float(camera["wx"])) < 10 and abs(float(camera["dy"])) < 10, "Screen axes rotated")
        require(math.hypot(float(camera["focus_x"])-float(camera["x"]),
                           float(camera["focus_y"])-float(camera["y"])) <= 40, "Camera lost its own hero")
    moving_casts = {e["cast"] for e in events if e["event"] == "CAST" and e["moving"] == "1"}
    hits = [e for e in events if e["event"] == "HIT" and e["moving"] == "1" and
            e["cast"] in moving_casts and float(e["before"]) > float(e["actual"])]
    require(bool(hits), "No projectile both cast and landed while moving")
    return {"run": run, "checks": checks, "moving_hits": hits}


def check_developer(path):
    run, events, cameras = read_log(path, "developer")
    same_hero(cameras)
    start, full, adjusted, home = (cameras[view] for view in ("spawn", "full", "dev_adjust", "located"))
    require(all(c["following"] == "0" for c in (start, full, adjusted, home)), "Developer camera is following")
    require(float(full["effective_cm"]) > 20000 and float(full["distance"]) <= 46, "Overview projection failed")
    near(full, "pitch", math.radians(88), 0.02)
    require(float(full["far"]) > float(full["distance"]), "Far plane cuts the map center")
    corners = [e for e in events if e["event"] == "FIELD_CORNER"]
    require(len({(e["x"], e["y"]) for e in corners}) == 4 and all(
        0 < float(e["u"]) < 1 and 0 < float(e["v"]) < 1 for e in corners), "Missing a visible map corner")
    require(math.hypot(float(adjusted["focus_x"])-float(full["focus_x"]),
                       float(adjusted["focus_y"])-float(full["focus_y"])) > 500, "Panning did not move")
    require(abs(float(adjusted["pitch"])-float(full["pitch"])) > 0.05 and
            abs(float(adjusted["yaw"])-float(full["yaw"])) > 0.12, "Rotation or tilt did not change")
    require(float(adjusted["effective_cm"]) < float(full["effective_cm"])*0.9, "Zoom did not change")
    for key in ("screen_x", "screen_y", "focus_x", "focus_y", "distance", "yaw", "pitch", "fov"):
        near(home, key, float(start[key]), 1)
    return {"run": run, "overview": full, "corners": corners, "adjusted": adjusted, "home": home}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--play", type=Path, required=True)
    parser.add_argument("--developer", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    play = check_play(args.play)
    dev = check_developer(args.developer)
    require(play["run"] != dev["run"], "Camera modes must use distinct real runs")
    contents = json.dumps({"engine_checks_pass": True, "play": play, "developer": dev},
                          ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(contents+"\n", encoding="utf-8")
    else:
        print(contents)

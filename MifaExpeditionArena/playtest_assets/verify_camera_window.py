"""Recompute T02-C3 from one archived foreground-input receipt, Y3 log and screenshot set."""
import argparse
import hashlib
import json
import math
from pathlib import Path

from PIL import Image
from verify_input_pair import demand, one, read_native, rows_of


KEYS = ("I", "E", "F", "WHEEL_UP", "WHEEL_DOWN", "END", "HOME")


def xy(row, prefix=""):
    return float(row[prefix+"x"]), float(row[prefix+"y"])


def degrees(row, key):
    return math.degrees(float(row[key]))


def angle_delta(after, before, key):
    return (degrees(after, key) - degrees(before, key) + 180) % 360 - 180


def picture(folder, run, view):
    path = folder / "截图" / f"field_{run}_{view}.png"
    with Image.open(path) as frame:
        frame.load()
        demand(frame.format == "PNG" and frame.width >= 640 and frame.height >= 360,
               f"{path.name}: missing game image")
        demand(frame.convert("RGB").resize((64, 36)).getcolors(50) is None,
               f"{path.name}: empty game image")
        return dict(file=path.relative_to(folder).as_posix(), width=frame.width, height=frame.height,
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def lens(row):
    return dict(focus_cm=xy(row, "focus_"), hero_cm=xy(row), following=int(row["following"]),
                yaw_deg=round(degrees(row, "yaw"), 2), pitch_deg=round(degrees(row, "pitch"), 2),
                effective_m=round(float(row["effective_cm"])/100, 3), eye_m=int(row["distance"]),
                fov_deg=float(row["fov"]))


def developer_checks(poses):
    base, pan, turn, tilt, zoom_in, zoom_out, overview, home = poses
    pan_cm = math.dist(xy(pan, "focus_"), xy(base, "focus_"))
    yaw = angle_delta(turn, pan, "yaw")
    pitch = angle_delta(tilt, turn, "pitch")
    before, near, far = (float(r["effective_cm"]) for r in (tilt, zoom_in, zoom_out))
    home_error = math.dist(xy(home, "focus_"), xy(home))
    home_lens = abs(float(home["effective_cm"]) - float(base["effective_cm"])) <= 100
    checks = dict(free_camera=all(r["following"] == "0" for r in poses),
                  pan=pan_cm >= 200, turn=abs(yaw-15) < 1, tilt=abs(pitch+8) < 1,
                  wheel_up=near < before, wheel_down=far > near,
                  overview=float(overview["effective_cm"]) > 20000 and
                           abs(degrees(overview, "pitch")-88) < 1 and math.hypot(*xy(overview, "focus_")) < 5,
                  home=home_error <= 5 and home_lens and abs(angle_delta(home, base, "yaw")) < 1 and
                       abs(angle_delta(home, base, "pitch")) < 1 and abs(float(home["fov"])-float(base["fov"])) < 0.1)
    return checks, dict(pan_cm=round(pan_cm, 2), turn_deg=round(yaw, 2), tilt_deg=round(pitch, 2),
                        wheel_effective_m=[round(v/100,3) for v in (before,near,far)],
                        overview_effective_m=round(float(overview["effective_cm"])/100,3),
                        home_focus_error_cm=round(home_error, 2))


def play_checks(poses, samples):
    base = poses[0]
    all_rows = samples + poses
    focus_error = max(math.dist(xy(row), xy(row, "focus_")) for row in all_rows)
    focus_motion = max(math.dist(xy(base, "focus_"), xy(row, "focus_")) for row in all_rows)
    distances = [float(row["effective_cm"])/100 for row in all_rows]
    checks = dict(following=all(row["following"] == "1" for row in all_rows),
                  focus_stable=focus_motion <= 1 and focus_error <= 1,
                  locked_lens=all(abs(distance-31) <= 0.01 for distance in distances),
                  locked_angles=all(abs(degrees(row,"yaw")-270) < 0.5 and
                                    abs(degrees(row,"pitch")-56) < 0.5 and
                                    abs(float(row["fov"])-35) < 0.1 for row in all_rows))
    return checks, dict(max_focus_error_cm=round(focus_error, 2), max_focus_motion_cm=round(focus_motion, 2),
                        effective_distance_range_m=[min(distances), max(distances)])


def verify(folder, mode):
    receipt_path = folder / "窗口输入.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8-sig"))
    logs = list((folder / "日志").glob("lua_player01_*.log"))
    demand(len(logs) == 1, "Expected one native seat log")
    rows, source = read_native(logs[0], 1)
    run = source["run"]
    demand(receipt["run"] == run and receipt["mode"] == mode and receipt["native_log"] == logs[0].name
           and receipt["method"] == "win32_foreground_sendinput" and receipt["complete"] is True,
           "Unmatched or incomplete Windows receipt")
    opening = one(rows, "FIELD_INPUT_WINDOW", camera=mode, protocol="T02-C3", hz=20)
    ending = one(rows, "FIELD_WINDOW_END", camera=mode, actions=7, failures=0, reason="complete")
    actions = receipt["actions"]
    demand(tuple(a["key"] for a in actions) == KEYS, "Wrong Windows input sequence")
    observed = [r for r in rows if r["event"] in ("FIELD_WINDOW_KEY", "FIELD_WINDOW_MOUSE")]
    demand(tuple(r["key"] for r in observed) == KEYS, "Wrong native input sequence")
    base = one(rows, "FIELD_CAMERA", view="before_input")
    poses = [base]
    images = [picture(folder, run, base["view"])]
    evidence = []
    for key, action, native in zip(KEYS, actions, observed):
        after = one(rows, "FIELD_CAMERA", view="after_"+key.lower())
        wheel = key.startswith("WHEEL_")
        hwnd = receipt["window"]["hwnd"]
        demand(hwnd and action["foreground"] == action["window_id"] == action["hit_root"] == hwnd,
               f"{key}: wrong foreground window")
        os_events = action["os_events"]
        demand([e["edge"] for e in os_events] == (["wheel"] if wheel else ["down","up"]) and
               all(e["accepted"] == 1 for e in os_events), f"{key}: Windows input incomplete")
        if wheel:
            demand(action["wheel_delta"] == (120 if key == "WHEEL_UP" else -120), f"{key}: wrong wheel direction")
        demand(native["event"] == ("FIELD_WINDOW_MOUSE" if wheel else "FIELD_WINDOW_KEY") and native["action"] == key
               and native["line"] == action["native_input"]["line"] and after["line"] == action["after_camera"]["line"]
               and action["before_camera_line"] == poses[-1]["line"]
               and poses[-1]["line"] <= action["before_log_line"] < native["line"] < after["line"] < ending["line"]
               and opening["line"] < native["line"], f"{key}: input and native observations do not match")
        poses.append(after)
        images.append(picture(folder, run, after["view"]))
        evidence.append(dict(key=key, native_input_line=native["line"], after_camera_line=after["line"],
                             first_os_event=os_events[0]["timestamp"], after=lens(after)))
    demand(len({r["unit"] for r in poses}) == 1 and
           all(r["exists"] == r["alive"] == "1" for r in poses), "Lost tracked hero")
    samples = rows_of(rows, "FIELD_WINDOW_SAMPLE")
    frames = [int(r["frame"]) for r in samples if r["origin"] == "timer"]
    demand(frames and frames == list(range(frames[0], frames[-1]+1)), "Camera sampling has gaps")
    demand([r["action"] for r in samples if r["origin"] == "event"] == list(KEYS), "Missing event-time samples")
    checks, metrics = developer_checks(poses) if mode == "developer" else play_checks(poses, samples)
    return dict(status="通过" if all(checks.values()) else "异常", run=run, mode=mode, checks=checks,
                metrics=metrics, timed_samples=len(frames), event_samples=len(KEYS), native_log=source,
                receipt_sha256=hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
                baseline=lens(base), actions=evidence, images=images)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("mode", choices=("developer","play"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = verify(args.folder, args.mode)
    content = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(content+"\n", encoding="utf-8")
    print(content)
    raise SystemExit(0 if result["status"] == "通过" else 1)

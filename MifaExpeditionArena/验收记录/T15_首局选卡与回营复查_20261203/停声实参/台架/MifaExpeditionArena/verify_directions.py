"""Validate camera-relative single-player movement from a -CheckDirections raw Y3 log."""
import argparse
import json
import math
from pathlib import Path


def require(value, message):
    if not value:
        raise ValueError(message)


def angular_distance(a, b):
    return abs((a - b + 180) % 360 - 180)


def verify(path):
    rows = []
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        if "[MIFA]" in line:
            rows.append(dict(word.split("=", 1) for word in line.split("[MIFA]", 1)[1].split() if "=" in word))
    require(rows and {e["client"] for e in rows} == {"1"} and len({e["run"] for e in rows}) == 1, "Mixed runs or clients")
    starts = [r for r in rows if r["event"] == "DIRECTION_BEGIN"]
    ends = [r for r in rows if r["event"] == "DIRECTION_END"]
    require(len(starts) == len(ends) == 1 and starts[0]["roster"] == "1", "Incomplete single-client test")
    require(starts[0]["driver"] == "local_handler_injection" and ends[0]["failures"] == "0", "Driver failure")
    require(not any(r["event"] == "DIRECTION_ERROR" for r in rows), "Engine test error")
    mode = starts[0]["camera"]
    require(mode in {"game", "developer"}, "Unknown camera")
    chords = {"W", "A", "S", "D", "WD", "SA", "WA", "SD"}
    expected = {("default", key) for key in chords}
    if mode == "developer":
        expected |= {("rotated", key) for key in chords}
        expected |= {("held_before", "W"), ("held_after", "W"), ("home", "W")}
    evidence, impulses = {}, []
    last = None
    for i, row in enumerate(rows):
        if row["event"] in {"INPUT", "INPUT_TURN"}:
            require(row["player"] == "1" and row["source"] == "injected", "Input belongs to another source")
            require(last is None or int(row["seq"]) > int(last["seq"]), "Non-monotonic input")
            require(0 <= int(row["heading"]) < 360, "Invalid world heading")
            last = row
            impulses.append((i, row))
        if row["event"] != "DIRECTION_SAMPLE":
            continue
        view, chord = row["view"], row["chord"]
        require((view, chord) not in evidence and last is not None, "Duplicate or unsolicited sample")
        right, up = int("D" in chord) - int("A" in chord), int("W" in chord) - int("S" in chord)
        require(int(last["dx"]) == right and int(last["dy"]) == up, "Sample disagrees with received keys")
        sx, sy = float(row["screen_right"]), float(row["screen_up"])
        wx, wy = float(row["world_x"]), float(row["world_y"])
        size = math.hypot(sx, sy)
        require(size >= 5 and math.hypot(wx, wy) >= 55, "Unit barely moved")
        score = (sx * right + sy * up) / (size * math.hypot(right, up))
        require(score >= 0.90 and row["pass"] == "1", f"{view} {chord}: screen displacement {(sx, sy)}")
        received = int(last["heading"])
        require(angular_distance(math.degrees(math.atan2(wy, wx)), received) <= 14, "Unit did not follow network heading")
        yaw = float(row["yaw"])
        if view in {"default", "home"}:
            require(angular_distance(yaw, 270) <= 2, "Unexpected initial/home camera yaw")
            require(angular_distance(received, math.degrees(math.atan2(right, up))) <= 8, "Wrong default ground axes")
        evidence[view, chord] = dict(index=i, score=score, yaw=yaw, heading=received)
    require(set(evidence) == expected and len(evidence) == int(ends[0]["cases"]), "Missing direction coverage")
    if mode == "developer":
        for original, rotated in [("default", "rotated"), ("held_before", "held_after")]:
            a, b = evidence[original, "W"], evidence[rotated, "W"]
            require(80 <= angular_distance(a["yaw"], b["yaw"]) <= 100, "Camera failed to rotate 90 degrees")
            require(78 <= angular_distance(a["heading"], b["heading"]) <= 102, "Direction did not follow camera")
        first, second = evidence["held_before", "W"]["index"], evidence["held_after", "W"]["index"]
        turns = [r for i, r in impulses if first < i < second]
        require(turns and all(r["event"] == "INPUT_TURN" and int(r["mask"]) == 1 for r in turns),
                "Continuous W was released/repressed or no synchronized camera update occurred")
    return {"run": starts[0]["run"], "camera": mode, "passed": True, "cases": len(evidence),
            "minimum_screen_alignment": round(min(r["score"] for r in evidence.values()), 3),
            "turn_packets": sum(row["event"] == "INPUT_TURN" for _, row in impulses)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = json.dumps(verify(args.log), indent=2)
    if args.out:
        args.out.write_text(report + "\n", encoding="utf-8")
    print(report)

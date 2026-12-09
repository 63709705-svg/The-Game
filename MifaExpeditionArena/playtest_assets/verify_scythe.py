"""Independently reconstruct moving disk sweeps and per-target cooldowns in both original Y3 logs."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts, gained_rate

from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL = "SP_020"


def xy(row, x="x", y="y"):
    return float(row[x]), float(row[y])


def contact(prev, curr, a0, a1, radius=250, width=45):
    # The tested target paths and centers are independently observed in world coordinates each effective tick.
    def distance(f):
        a = a0 + (a1 - a0) * f
        return math.hypot(prev[0] + f * (curr[0] - prev[0]) - radius * math.cos(a),
                          prev[1] + f * (curr[1] - prev[1]) - radius * math.sin(a))
    steps = 48
    values = [distance(i / steps) for i in range(steps + 1)]
    i = min(range(steps + 1), key=values.__getitem__)
    lo, hi = max(i - 1, 0) / steps, min(i + 1, steps) / steps
    for _ in range(18):
        left, right = (2 * lo + hi) / 3, (lo + 2 * hi) / 3
        if distance(left) <= distance(right):
            hi = right
        else:
            lo = left
    return min(values[i], distance((lo + hi) / 2)) <= width + .002


def replay(select, rank, cast):
    cid = cast["cast"]
    face, = select("SCYTHECHECK_FACE", rank=rank)
    origin = xy(face)
    fwd = xy(face, "fx", "fy")
    angle = math.atan2(fwd[1] - origin[1], fwd[0] - origin[0])
    path = select("SCYTHECHECK_PATH", cast=cid)
    require([int(r["age"]) for r in path] == list(range(61)), "Missing native pose at one or more ages")
    initial = float(path[0]["angle"])
    require(abs(math.remainder(initial - angle, math.tau)) < .00004, "Initial angle disagrees with native facing")
    hp = select("SCYTHECHECK_HP", cast=cid)
    expected_roles = {"rider", "side", "opposite", "inner", "outer"} if rank == 1 else {"left1", "right1", "left2", "right2", "far"}
    targets = {r["role"]: r["target"] for r in hp}
    require(set(targets) == expected_roles and len(hp) == 61 * len(targets) and len(set(targets.values())) == len(targets), "Missing test targets")
    snaps = {(int(r["age"]), r["role"]): r for r in hp}
    actual = select("DAMAGE_APPLIED", spell=SPELL, cast=cid)
    records = {(int(r["age"]), r["target"]): r for r in actual}
    require(len(records) == len(actual), "Duplicate receipts")
    ages = {role: [] for role in targets}
    previous = {}
    damage = 210. if rank == 1 else 231.
    centers = []
    require(float(cast["radius"]) == 250 and float(cast["width"]) == 45 and math.isclose(float(cast["damage"]), damage),
            "Inconsistent radius, blade size or rank")
    for age, pose in enumerate(path):
        center = xy(pose, "ox", "oy")
        centers.append(center)
        a = angle + math.tau * age / 20
        expected = (center[0] + 250 * math.cos(a), center[1] + 250 * math.sin(a))
        require(math.dist(xy(pose, "cx", "cy"), center) < .03 and math.dist(xy(pose), expected) < .04
                and abs(float(pose["angle"]) - (initial + math.tau * age / 20)) < .00004,
                "Blade center, facing or angular displacement inconsistent with native owner")
        for role, target in targets.items():
            r = snaps[age, role]
            raw = xy(r)
            curr = raw[0] - center[0], raw[1] - center[1]
            before = 8000 - damage * len(ages[role])
            old = previous.get(role, curr)
            if (not ages[role] or age - ages[role][-1] >= 10) and contact(old, curr, a - math.tau / 20 if age else a, a):
                hit = records.pop((age, target), None)
                require(hit and hit["key"] == f'{cast["key"]}.a{age}.t{target}' and hit["source"] == "1" and hit["relation"] == "enemy"
                        and int(hit["tick"]) == int(cast["tick"]) + age and abs(float(hit["before"]) - before) < .03
                        and abs(float(hit["actual"]) - before + damage) < .03, f"Missing native contact at {rank}/{role}/{age}")
                ages[role].append(age)
            require(abs(float(r["hp"]) - (8000 - damage * len(ages[role]))) < .03, f"Unexplained HP at {rank}/{role}/{age}")
            previous[role] = curr
    require(not records, "Unexplained damage outside the moving disk or during target cooldown")
    close, = select("SCYTHE_END", cast=cid, reason="expired")
    require(int(close["age"]) == 60 and int(close["tick"]) == int(cast["tick"]) + 60, "Incorrect lifetime")
    traveled = math.dist(centers[0], centers[-1])
    if rank == 1:
        require(traveled < .1 and ages["rider"] == list(range(0, 61, 10)) and len(ages["side"]) == len(ages["opposite"]) == 3
                and not ages["inner"] and not ages["outer"], "No stable native evidence of cooldown or annular clearance")
    else:
        require(traveled > 180 and not ages["far"] and sum(bool(q) for q in ages.values()) >= 2, "No meaningful moving contact")
    return {"rank": rank, "owner_displacement_cm": round(traveled, 3), "radius_cm": 250, "contact_radius_cm": 45,
            "damage": damage, "ticks": 60, "revolutions": 3, "original_native_hits": len(actual), "ages_by_target": ages}


def inspect(path, run):
    rows = read_native_rows(path, run)
    def select(event, **values):
        return [r for r in rows if r["event"] == event and all(r.get(k) == str(v) for k, v in values.items())]
    end, = select("SCYTHECHECK_END", failures=0, owners=2)
    seat = int(end["client"])
    sessions = {r["session"] for r in select("READY", players=2, roster="1,2")}
    require(len(sessions) == 1, "Missing two-seat session")
    expected = {f"expansion_level_{n}" for n in range(2, 24)} | {"prepare", "start", "hud1", "hud2", "field1", "field2", "natural", "finished"}
    cases = select("SCYTHECHECK_CASE", **{"pass": 1})
    require({r["name"] for r in cases} == expected and len(cases) == int(end["cases"]) == len(expected), "Incomplete result")
    for p, last in ((1, SPELL), (2, "SP_003")):
        picks, offers = select("CHOICE_APPLIED", player=p), select("CHOICE_OFFER", player=p)
        require(len(picks) == len(offers) == 22 and all(r["origin"] == "ui" and r["option"] in o["options"].split(",") for r, o in zip(picks, offers))
                and [r["option"] for r in picks[-2:]] == [SPELL, last] and sum(r["option"] == "UG_006" for r in picks) == 5
                and sum(r["option"] == "UG_008" for r in picks) == 1, "Unverified rank or ownership")
    inputs = select("CHOICE_NATIVE_PROBE", source=seat)
    require(len(inputs) == 22 and all(r["resolved"] == r["button"] and r["touch"] == "0" for r in inputs) and select("XP_PICKUP"), "Missing original UI inputs")
    casts = select("SCYTHE_START")
    require(len(casts) == 4 and [(r["source"], r["level"]) for r in casts[:2]] == [("1", "1"), ("1", "2")], "Unexpected casts")
    checks = [replay(select, i, c) for i, c in enumerate(casts[:2], 1)]
    auto, = select("SCYTHECHECK_CASE", name="natural")
    require({r["source"] for r in casts[2:]} == {"1", "2"} and len({r["tick"] for r in casts[2:]}) == 1
            and int(auto["waited"]) == math.ceil(20 / (.2 * (1.09+gained_rate(rows,SPELL)))), "Unexpected natural auto-cast cadence")
    for c in casts[2:]:
        closed, = select("SCYTHE_END", cast=c["cast"], reason="round_ended")
        require(int(closed["age"]) == 4 and int(closed["tick"]) == int(c["tick"]) + 4, "Late settlement cleanup")
    screens = select("SCYTHECHECK_SCREEN", viewer=seat)
    if screens:
        require([(r["stage"], r["shown"], r.get("age")) for r in screens] ==
                [("idle", "0", None), ("quarter", "1", "5"), ("moving", "1", "27"), ("expired", "0", None)], "Missing projected view")
    sync = [tuple(sorted((k, v) for k, v in r.items() if k != "client")) for r in rows if
            r["event"] in ("CHOICE_OFFER", "CHOICE_APPLIED", "DAMAGE_APPLIED", "HIT_RESOLVED", "XP_PICKUP") or
            r["event"].startswith("SCYTHE") and r["event"] != "SCYTHECHECK_SCREEN"]
    return seat, sessions.pop(), sync, {"cases_per_seat": len(cases), "native_inputs_per_seat": len(inputs), "orbits": checks}


@include_native_input_counts
def verify(room, seats=2):
    room = Path(room)
    logs = sorted(room.glob("lua_player*.log"))
    require(len(logs) == seats == 2, "Two original logs required")
    results = [inspect(p, room.name) for p in logs]
    require({r[0] for r in results} == {1, 2} and results[0][1:] == results[1][1:], "Clients disagree on original HP, trajectory or progression")
    return {"run": room.name, "seats": seats, "matching_events": len(results[0][2]), **results[0][3]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", type=Path)
    print(json.dumps(verify(parser.parse_args().room), ensure_ascii=False, indent=2))

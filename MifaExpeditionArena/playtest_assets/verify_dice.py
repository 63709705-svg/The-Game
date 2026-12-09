"""Recompute Y3 dice rolls, per-owner seeded outcomes, explosion circles and every native HP change."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts, gained_rate
from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL = "SP_023"


def xy(r, x="x", y="y"):
    return float(r[x]), float(r[y])


def replay(select, phase, starts, faces):
    ticks = {int(c["tick"]) for c in starts}
    require(len(ticks) == 1, "Concurrent owners did not cast together")
    start_tick = ticks.pop()
    stream, = select("DICECHECK_STREAM", phase=phase)
    cursor, = select("DICECHECK_CURSOR", phase=phase)
    reference = list(map(int, stream["expected"].split(",")))
    require(reference[:-1] == faces and reference[-1] == int(cursor["next_draw"]) and int(stream["count"]) == len(faces),
            "Engine RNG stream, cursor or seeded examples disagree")
    rows = select("DICECHECK_TARGET", phase=phase)
    targets = {r["target"]: r for r in rows}
    require(len(targets) == 5 * len(faces), "Missing native test arrangement")
    hp = select("DICECHECK_HP", phase=phase)
    readback = {(int(r["age"]), r["target"]): float(r["hp"]) for r in hp}
    require(len(hp) == len(readback) == 19 * len(targets), "Missing HP samples")
    expected_hp = {t: 8000. for t in targets}
    results = []
    for start, face in zip(starts, faces):
        cid, source = start["cast"], start["source"]
        lane = select("DICECHECK_POSE", phase=phase, source=source)
        require(len(lane) == 1, "Missing native origin/facing")
        p = xy(lane[0])
        end = xy(lane[0], "tx", "ty")
        step = (end[0] - p[0], end[1] - p[1])
        require(math.dist(p, xy(start)) < .016 and abs(math.hypot(*step) - 360) < .025 and start["terrain"] == "none"
                and abs(float(start["span"]) - 360) < .025, "Uncontrolled or clipped test lane")
        base = 210. if phase == "low" or source == "2" else 231.
        damage, radius = base * (30 + 20 * face) / 100, 140 * (80 + 8 * (face - 1)) / 100
        require(abs(float(start["base"]) - base) < .001 and float(start["base_radius"]) == 140, "Wrong caster snapshot")
        samples = select("DICECHECK_PATH", cast=cid, phase=phase)
        require([int(r["age"]) for r in samples] == list(range(19)), "Missing roll or cleanup tick")
        for age, r in enumerate(samples):
            f = 1 - (1 - min(12, age) / 12) ** 2
            h = 24 + abs(math.sin(4 * math.pi * f)) * 20 * (1 - min(12, age) / 12)
            expected = p[0] + step[0] * f, p[1] + step[1] * f
            require(math.dist(expected, xy(r)) < .035 and abs(float(r["spin"]) - 720 * f) < .008
                    and abs(float(r["height"]) - h) < .008 and int(r["tick"]) == start_tick + age
                    and int(r["face"]) == (face if age >= 12 else 0)
                    and r["stage"] == ("rolling" if age < 12 else "settled" if age == 12 else "blast"),
                    f"Inconsistent roll at {phase}/{cid}/{age}")
        landed, = select("DICE_FACE", cast=cid)
        blast, = select("DICE_BLAST", cast=cid)
        closed, = select("DICE_END", cast=cid, reason="completed")
        require(int(closed["tick"]) == start_tick + 18 and all(int(r["face"]) == face and r["source"] == source
                and int(r["tick"]) == start_tick + age and math.dist(xy(r), end) < .02
                and abs(float(r["damage"]) - damage) < .006 and abs(float(r["radius"]) - radius) < .006
                for r, age in ((landed, 12), (blast, 13))), "Wrong landed face, ownership, fallout time or power")
        victims = {t for t, r in targets.items() if math.dist(xy(r), end) <= radius}
        expected_roles = {"center"} | ({"band130"} if radius >= 130 else set()) | ({"band155"} if radius >= 155 else set())
        require(all(targets[t]["lane"] == source for t in victims) and {targets[t]["role"] for t in victims} == expected_roles,
                "Geometry does not distinguish different dice faces")
        hits = select("DAMAGE_APPLIED", cast=cid, spell=SPELL)
        require(len(hits) == len(victims) and {r["target"] for r in hits} == victims, "Wrong victims or repeated explosion")
        for r in hits:
            t = r["target"]
            require(r["source"] == source and r["key"] == f'{start["key"]}.t{t}' and r["relation"] == "enemy"
                    and int(r["tick"]) == start_tick + 13 and abs(float(r["before"]) - expected_hp[t]) < .035
                    and abs(float(r["actual"]) - (expected_hp[t] - damage)) < .035, "Incorrect original HP or receipt")
            expected_hp[t] -= damage
        results.append({"cast": int(cid), "source": int(source), "rank": int(start["level"]), "face": face, "damage": damage,
                        "radius_cm": round(radius, 3), "endpoint_cm": end, "hit_roles": sorted(expected_roles)})
    for (age, target), actual in readback.items():
        require(abs(actual - (8000. if age < 13 else expected_hp[target])) < .035, "Additional or premature native damage")
    return {"phase": phase, "seed": int(stream["seed"]), "native_rng_draws_then_cursor": reference, "dice": results}


def inspect(path, room):
    rows = read_native_rows(path, room)
    def select(event, **values):
        return [r for r in rows if r["event"] == event and all(r.get(k) == str(v) for k, v in values.items())]
    end, = select("DICECHECK_END", failures=0, owners=2)
    seat = int(end["client"])
    sessions = {r["session"] for r in select("READY", players=2, roster="1,2")}
    require(len(sessions) == 1, "Missing synchronized native session")
    expected = {f"expansion_level_{n}" for n in range(2, 24)} | {"prepare", "start", "hud1", "hud2", "field_low", "field_pair", "field_repeat", "natural", "finished"}
    cases = select("DICECHECK_CASE", **{"pass": 1})
    require({r["name"] for r in cases} == expected and len(cases) == int(end["cases"]) == len(expected), "Incomplete scenario")
    for p, last in ((1, SPELL), (2, "SP_003")):
        picks, offers = select("CHOICE_APPLIED", player=p), select("CHOICE_OFFER", player=p)
        require(len(picks) == len(offers) == 22 and all(r["origin"] == "ui" and r["option"] in o["options"].split(",") for r, o in zip(picks, offers))
                and [r["option"] for r in picks[-2:]] == [SPELL, last] and sum(r["option"] == "UG_006" for r in picks) == 5
                and sum(r["option"] == "UG_008" for r in picks) == 1, "Unverified rank or inputs")
    clicks = select("CHOICE_NATIVE_PROBE", source=seat)
    require(len(clicks) == 22 and all(r["resolved"] == r["button"] and r["touch"] == "0" for r in clicks) and select("XP_PICKUP"), "Missing native owner input")
    starts = select("DICE_START")
    require(len(starts) == 6 and [(r["source"], r["level"]) for r in starts[:4]] == [("1", "1"), ("1", "2"), ("2", "1"), ("1", "2")], "Wrong field casts")
    reports = [replay(select, "low", starts[:1], [1]), replay(select, "pair", starts[1:3], [6, 3]),
               replay(select, "repeat", starts[3:4], [1])]
    require(reports[0]["seed"] == reports[2]["seed"] != reports[1]["seed"]
            and reports[0]["native_rng_draws_then_cursor"] == reports[2]["native_rng_draws_then_cursor"], "Missing reproducible stream")
    natural, = select("DICECHECK_CASE", name="natural")
    cancelled, = select("DICECHECK_CANCEL_RNG")
    require(int(natural["waited"]) == math.ceil(20 / (.25 * (1.09+gained_rate(rows,SPELL)))) and {r["source"] for r in starts[4:]} == {"1", "2"}
            and int(cancelled["seed"]) == reports[1]["seed"] and int(cancelled["first"]) == 6, "Bad natural scheduling or cancel consumed RNG")
    for r in starts[4:]:
        closed, = select("DICE_END", cast=r["cast"], reason="round_ended", age=4, face=0)
        require(not select("DICE_BLAST", cast=r["cast"]) and not select("DICE_FACE", cast=r["cast"]) and
                not select("DAMAGE_APPLIED", cast=r["cast"], spell=SPELL), "Cancelled die exploded")
    screens = select("DICECHECK_SCREEN", viewer=seat)
    if screens:
        require([(s["stage"], s["die"], s["ring"]) for s in screens] ==
                [("idle", "0", "0"), ("rolling", "1", "0"), ("face_low", "1", "0"), ("face_high", "1", "0"), ("blast", "0", "1"), ("expired", "0", "0")]
                and [screens[i].get("display") for i in (2, 3)] == ["1", "6"], "Face or explosion was not projected")
    sync = [tuple(sorted((k, v) for k, v in r.items() if k != "client")) for r in rows
            if r["event"] in ("CHOICE_OFFER", "CHOICE_APPLIED", "DAMAGE_APPLIED", "HIT_RESOLVED", "XP_PICKUP")
            or r["event"].startswith("DICE") and r["event"] != "DICECHECK_SCREEN"]
    return seat, sessions.pop(), sync, {"cases_per_seat": len(cases), "native_inputs_per_seat": len(clicks), "rolls": reports}


@include_native_input_counts
def verify(room, seats=2):
    room = Path(room)
    logs = sorted(room.glob("lua_player*.log"))
    require(len(logs) == seats == 2, "Two original clients required")
    results = [inspect(p, room.name) for p in logs]
    require({r[0] for r in results} == {1, 2} and results[0][1:] == results[1][1:], "Clients disagree on RNG, trajectory, damage or choices")
    return {"run": room.name, "seats": 2, "matching_events": len(results[0][2]), **results[0][3]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", type=Path)
    print(json.dumps(verify(parser.parse_args().room), ensure_ascii=False, indent=2))

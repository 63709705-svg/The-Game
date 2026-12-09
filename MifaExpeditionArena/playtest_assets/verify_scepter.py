"""Recompute post geometry, pulse clocks, distance attenuation and native hit receipts in both clients."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts, gained_rate

from verify_piercing import read_expansion_rows as read_native_rows, require


def inspect(path, room):
    rows = read_native_rows(path, room)

    def select(event, **values):
        return [r for r in rows if r["event"] == event and all(r.get(k) == str(v) for k, v in values.items())]

    end, = select("SCEPTERCHECK_END", failures=0, owners=2)
    seat = int(end["client"])
    sessions = {r["session"] for r in select("READY", players=2, roster="1,2")}
    require(len(sessions) == 1, "Missing two-player session")
    expected = {f"expansion_level_{n}" for n in range(2, 24)} | {
        "prepare", "start", "hud1", "hud2", "field_rank1", "field_short", "field_long", "natural", "finished"}
    cases = select("SCEPTERCHECK_CASE", **{"pass": 1})
    require({r["name"] for r in cases} == expected and len(cases) == len(expected) == int(end["cases"]), "Missing cases")
    for p, second in ((1, "SP_016"), (2, "SP_003")):
        picks, offers = select("CHOICE_APPLIED", player=p), select("CHOICE_OFFER", player=p)
        require(len(picks) == len(offers) == 22 and all(r["origin"] == "ui" and r["option"] in o["options"].split(",")
                for r, o in zip(picks, offers)) and [r["option"] for r in picks[-2:]] == ["SP_016", second]
                and sum(r["option"] == "UG_006" for r in picks) == 5
                and sum(r["option"] == "UG_008" for r in picks) == 1, "Unverified native build")
    clicks = select("CHOICE_NATIVE_PROBE", source=seat)
    require(len(clicks) == 22 and all(r["resolved"] == r["button"] and r["touch"] == "0" for r in clicks)
            and select("XP_PICKUP"), "Missing actual owner inputs or earned XP")
    starts = select("SCEPTER_START")
    require(len(starts) == 5, "Incorrect number of field and automatic casts")
    reports = []
    for start, phase, rank, expected_delta in zip(starts, ("rank1", "short", "long"), (1, 2, 2), ((120, 0), (120, 0), (360, 480))):
        cid = start["cast"]
        tick = int(start["tick"])
        pose, = select("SCEPTERCHECK_POSE", phase=phase, cast=cid)
        a = float(pose["ax"]), float(pose["ay"])
        b = float(pose["bx"]), float(pose["by"])
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        require(math.dist((dx, dy), expected_delta) < .1, "Native owner did not move to the measured placement")
        posts = select("SCEPTER_POST", cast=cid)
        link, = select("SCEPTER_LINK", cast=cid)
        require([int(r["post"]) for r in posts] == [1, 2] and [int(r["tick"]) for r in posts] == [tick, tick + 20]
                and all(math.dist((float(r["x"]), float(r["y"])), pt) < .015 for r, pt in zip(posts, (a, b)))
                and all(abs(float(link[k]) - v) < .015 for k, v in zip(("ax", "ay", "bx", "by"), a + b))
                and abs(float(link["distance"]) - length) < .015
                and abs(float(link["angle"]) - math.degrees(math.atan2(dy, dx))) < .01, "Wrong line direction, length or endpoints")
        factor = max(.25, 1 - max(0., length - 120) / 960)
        amount = 47 * 1.5 * (1 + .1 * (rank - 1)) * factor
        require(int(start["level"]) == rank and abs(float(link["damage"]) - amount) < .002
                and abs(float(link["factor"]) - factor) < .00005 and float(start["half_width"]) == 36, "Wrong power/width")
        field = select("SCEPTERCHECK_TARGET", phase=phase)
        roles = {t["target"]: t["role"] for t in field}
        require(len(roles) == 4 and set(roles.values()) == {"inside", "edge", "outside", "beyond"}, "Missing native layout")
        victims = set()
        for t in field:
            rx, ry = float(t["x"]) - a[0], float(t["y"]) - a[1]
            f = min(1, max(0, (rx * dx + ry * dy) / length ** 2))
            if math.hypot(rx - f * dx, ry - f * dy) <= 36:
                victims.add(t["target"])
        require({roles[t] for t in victims} == {"inside", "edge"}, "Uncontrolled collision witness")
        pulses = select("SCEPTER_PULSE", cast=cid)
        count = 30 if phase == "long" else 3
        require(len(pulses) == count, "Wrong pulse count or pulse after removal")
        hits = select("DAMAGE_APPLIED", spell="SP_016", cast=cid)
        require(len(hits) == 2 * count, "Extra or missing native HP write")
        previous = {t: 8000. for t in victims}
        for i, pulse in enumerate(pulses, 1):
            age = math.ceil(20 * i / 3)
            require(int(pulse["pulse"]) == i and int(pulse["age"]) == age and int(pulse["tick"]) == tick + 20 + age, "Irregular pulse")
            at = [r for r in hits if int(r["tick"]) == tick + 20 + age]
            require(len(at) == 2 and {r["target"] for r in at} == victims, "Line hit wrong target")
            for r in at:
                target = r["target"]
                require(r["source"] == "1" and r["relation"] == "enemy" and r["key"] == f'{start["key"]}.p{i}.t{target}'
                        and abs(float(r["before"]) - previous[target]) < .03 and abs(float(r["before"]) - float(r["actual"]) - amount) < .03,
                        "Incorrect native HP delta or repeated target")
                previous[target] = float(r["actual"])
        for stage in (("start", "third", "ended") if phase == "long" else ("start", "third", "cut", "ended")):
            hp = select("SCEPTERCHECK_HP", cast=cid, stage=stage)
            require(len(hp) == 4 and {r["target"] for r in hp} == set(roles), "Missing HP observations")
            for r in hp:
                n = int(r["pulses"])
                require(n == (0 if stage == "start" else count if stage == "ended" else 3)
                        and abs(float(r["hp"]) - (8000 - (n * amount if r["target"] in victims else 0))) < .12,
                        "Unexpected HP before or after unlinking")
        reason = "expired" if phase == "long" else "removed"
        unlinked, = select("SCEPTER_UNLINK", cast=cid, reason=reason)
        closed, = select("SCEPTER_END", cast=cid, reason=reason)
        ends = select("SCEPTER_POST_END", cast=cid, reason=reason)
        require([r["post"] for r in ends] == ["1", "2"] and int(unlinked["pulses"]) == count and int(closed["pulses"]) == count
                and int(ends[0]["tick"]) == int(unlinked["tick"]), "Stale link or endpoints")
        if phase == "long":
            require(int(unlinked["tick"]) == int(ends[1]["tick"]) == tick + 220 and int(closed["age"]) == 200, "Wrong 10-second lifetime")
        else:
            require(int(ends[1]["tick"]) > int(unlinked["tick"]) + 10, "Missing independent surviving post")
        reports.append({"phase": phase, "rank": rank, "endpoints": [a, b], "length_cm": round(length, 3),
                        "angle_degrees": float(link["angle"]), "damage_per_pulse": round(amount, 4), "pulses": count,
                        "native_hits": len(hits), "reason": reason})
    autos = starts[3:]
    require({r["source"] for r in autos} == {"1", "2"} and len({r["tick"] for r in autos}) == 1, "Missing natural co-op casts")
    natural, = select("SCEPTERCHECK_CASE", name="natural")
    require(int(natural["waited"]) == math.ceil(20 / (.08 * (1.09+gained_rate(rows,"SP_016")))) + 20, "Unexpected automatic placement cadence")
    for g in autos:
        cid = g["cast"]
        link, = select("SCEPTER_LINK", cast=cid)
        require(int(link["tick"]) == int(g["tick"]) + 20 and float(link["distance"]) > 0 and select("SCEPTER_END", cast=cid, reason="round_ended")
                and not select("DAMAGE_APPLIED", spell="SP_016", cast=cid), "Incomplete automatic field cleanup")
    screens = select("SCEPTERCHECK_SCREEN", viewer=seat)
    if screens:
        require([(r["stage"], r["posts"], r["line"]) for r in screens] ==
                [("idle", "0", "0"), ("short", "2", "1"), ("removed", "1", "0"), ("long", "2", "1"), ("expired", "0", "0")],
                "Projected endpoints or damage line remain after removal")
    events = [tuple(sorted((k, v) for k, v in r.items() if k != "client")) for r in rows
              if r["event"] in ("CHOICE_OFFER", "CHOICE_APPLIED", "DAMAGE_APPLIED", "XP_PICKUP", "HIT_RESOLVED")
              or r["event"].startswith("SCEPTER") and r["event"] != "SCEPTERCHECK_SCREEN"]
    return seat, sessions.pop(), events, {"cases_per_seat": len(cases), "native_inputs_per_seat": len(clicks), "links": reports}


@include_native_input_counts
def verify(room, seats=2):
    room = Path(room)
    logs = sorted(room.glob("lua_player*.log"))
    require(len(logs) == seats == 2, "Two original clients required")
    results = [inspect(p, room.name) for p in logs]
    require({r[0] for r in results} == {1, 2} and results[0][1:] == results[1][1:], "Clients disagree on geometry, damage, inputs or cleanup")
    return {"run": room.name, "seats": seats, "matching_events": len(results[0][2]), **results[0][3]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", type=Path)
    print(json.dumps(verify(parser.parse_args().room), ensure_ascii=False, indent=2))

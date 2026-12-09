"""Verify a Y3 single-client three-card run, optionally with a separate native button run."""

import argparse
from collections import Counter
import json
from math import ceil, hypot, isclose
from pathlib import Path


CASES = {
    "normal_level_opens_three", "world_frozen", "strong_next_hit", "size_changes_contact",
    "size_changes_visual", "speed_real_interval", "reject_wrong_owner_and_option",
    "duplicate_once_and_waits", "independent_including_ghost", "leave_unblocks_next_level",
    "deadline_waits", "in_flight_frozen", "defaults_and_resumes", "in_flight_resumes_once",
    "reset_clears_old_build", "local_award_confirmation",
}
MOUSE_CASES = {"normal_level_opens_three", "world_frozen", "strong_next_hit"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def events(rows, name, **criteria):
    return [row for row in rows if row["event"] == name
            and all(row.get(key) == str(value) for key, value in criteria.items())]


def one(rows, name, **criteria):
    matches = events(rows, name, **criteria)
    require(len(matches) == 1, f"Expected one {name} {criteria}, found {len(matches)}")
    return matches[0]


def number(row, field, expected, tolerance=0.001):
    require(isclose(float(row[field]), expected, rel_tol=0, abs_tol=tolerance),
            f"{row['event']} {field}: expected {expected}, logged {row[field]}")


def read_native(path):
    rows = []
    for line_id, line in enumerate(path.read_text(encoding="utf-8-sig", errors="replace").splitlines()):
        require("[error]" not in line.lower() and "stack traceback:" not in line.lower(),
                f"Y3 Lua error on line {line_id + 1}: {line}")
        if "[MIFA]" in line:
            words = line.split("[MIFA]", 1)[1].split()
            row = dict(word.split("=", 1) for word in words if "=" in word)
            row["_index"] = line_id
            rows.append(row)
    require(rows and {row["client"] for row in rows} == {"1"} and len({row["run"] for row in rows}) == 1,
            "Supply an unmixed one-client log from a single run")
    ready = events(rows, "READY")
    require(ready and all(row["players"] == "1" and row["roster"] == "1" for row in ready)
            and len({row["session"] for row in ready}) == 1, "Missing single-client READY records")
    require(not events(rows, "CARD_ERROR"), "Native choice scenario raised CARD_ERROR")
    return rows


def choice_input(rows, option, path="native_button"):
    origin = "ui"
    ready = one(rows, "CARD_INPUT_READY", option=option)
    sent = one(rows, "CHOICE_INPUT_SENT", source=1, option=option, origin=origin)
    key = {field: sent[field] for field in ("batch", "reward", "option", "origin")}
    received = one(rows, "CHOICE_INPUT_SYNC", source=1, accepted=1, reason="applied", **key)
    applied = one(rows, "CHOICE_APPLIED", player=1, **key)
    reward = one(rows, "XP_REWARD_QUEUED", player=1, batch=sent["batch"], reward=sent["reward"])
    require(reward["_index"] < ready["_index"] < sent["_index"] < applied["_index"] < received["_index"],
            f"Invalid input→authority sequence for {option}")
    require(ready["path"] == path, f"Fixture/input source mismatch for {option}")
    if path == "native_button":
        native = one(rows, "CHOICE_NATIVE_PROBE", source=1, touch=0)
        require(ready["_index"] < native["_index"] < sent["_index"] and native["path"]
                and native["button"] == native["resolved"] and native["resolved"] not in {"nil", "0"},
                "Button did not resolve to the expected native UI handle")
    return applied


def hit_probe(rows, label, distance, expected_damage, radius):
    probe = one(rows, "CARD_PROBE", label=label)
    cast_id = probe["cast"]
    cast = one(rows, "CAST_COMMITTED", cast=cast_id, source=1)
    contact = one(rows, "SPELL_CONTACT", cast=cast_id, source=1, target=cast["target"])
    hit = one(rows, "DAMAGE_APPLIED", key=cast["key"], cast=cast_id, target=cast["target"], kind="spell")
    require(cast["_index"] < contact["_index"] < hit["_index"] < probe["_index"],
            f"Missing in-order cast/contact/HP for {label}")
    ticks = int(contact["tick"]) - int(cast["tick"])
    number(probe, "ticks", ticks)
    cast_distance = hypot(float(cast["tx"]) - float(cast["x"]), float(cast["ty"]) - float(cast["y"]))
    require(abs(cast_distance - distance) <= 0.025, f"Unexpected target spacing for {label}")
    for row in (probe, cast, contact):
        number(row, "radius", radius)
    separation = hypot(float(contact["tx"]) - float(contact["x"]), float(contact["ty"]) - float(contact["y"]))
    require(abs(separation - radius) <= 0.01, f"Contact edge not reproduced for {label}")
    number(hit, "amount", expected_damage)
    number(hit, "actual", float(hit["before"]) - expected_damage)
    number(hit, "after", float(hit["actual"]))
    number(cast, "damage", expected_damage)
    number(probe, "damage", expected_damage)
    number(probe, "scale", float(cast["scale"]))
    return {"ticks": ticks, "native_hp_loss": expected_damage, "radius_cm": radius,
            "projectile_scale": float(cast["scale"])}


def natural(rows, path):
    opening = one(rows, "CHOICE_OPEN", seats=1, level=2)
    apply = choice_input(rows, "UG_006", path)
    number(apply, "before", 10)
    number(apply, "after", 11)
    require(apply["batch"] == opening["batch"], "Wrong first upgrade")
    before = [row for row in rows if row["_index"] < opening["_index"]]
    drops = {row["id"]: row for row in events(before, "XP_ORB_DROP")}
    pickups = events(before, "XP_PICKUP")
    require(pickups and len({p["id"] for p in pickups}) == len(pickups), "Missing or duplicated natural pickup")
    shot_events = {"SPELL_CONTACT", "HIT_RESOLVED", "DAMAGE_APPLIED"}
    records_aim = any(row["event"] in shot_events and ("aim" in row or "relation" in row) for row in before)
    total = 0
    for pickup in pickups:
        drop = drops[pickup["id"]]
        spawn = one(before, "ENEMY_SPAWN", target=drop["source"], reason="ok")
        death = one(before, "UNIT_DIED", target=spawn["target"], team="enemy", source=1, kind="spell")
        shot = one(before, "CAST_COMMITTED", key=death["key"], source=1)
        contact = one(before, "SPELL_CONTACT", cast=shot["cast"], source=1)
        resolved = one(before, "HIT_RESOLVED", key=shot["key"], source=1, cast=shot["cast"])
        hit = one(before, "DAMAGE_APPLIED", key=shot["key"], source=1, cast=shot["cast"], after="0.00")
        require(all(row["target"] == death["target"] and row["tick"] == death["tick"]
                    for row in (contact, resolved, hit)), "Lethal contact differs from the defeated enemy")
        if records_aim:
            require(all(row.get("aim") == shot["target"] and row.get("relation") == "enemy"
                        for row in (contact, resolved, hit)), "Lethal contact lost its original aim or faction")
        else:
            require(shot["target"] == death["target"], "Legacy cast did not kill the selected enemy")
        gain = one(before, "XP_TEAM", id=pickup["id"], player=1)
        require(spawn["point"] != "fixture" and spawn["_index"] < contact["_index"]
                and shot["_index"] < contact["_index"] < resolved["_index"] < hit["_index"]
                < death["_index"] < drop["_index"] < pickup["_index"] < gain["_index"],
                "Natural upgrade lacks a directed spawn, kill, shard and pickup chain")
        total += int(drop["amount"])
        number(gain, "total", total)
    require(total >= 10 and one(before, "XP_LEVEL", level=2)["batch"] == opening["batch"],
            "Natural XP did not open the first batch")
    ticks = [r["tick"] for r in events(rows, "CHOICE_WORLD")]
    require(ticks == [opening["tick"], opening["tick"]] and
            [r["paused"] for r in events(rows, "CHOICE_WORLD")] == ["1", "0"], "World did not freeze and unfreeze")
    power = hit_probe(rows, "power", 180, 11, 40)
    require(one(rows, "CARD_PROBE", label="power")["_index"] > apply["_index"], "Power probe predates choice")
    return {"pickups": len(pickups), "xp": total, "input_origin": "ui", "input_path": path, "next_hit": power}


def cadence(rows, label):
    summary = one(rows, "CARD_CADENCE", label=label)
    first, last = int(summary["first"]), int(summary["last"])
    casts = [r for r in events(rows, "CAST_COMMITTED", source=1) if first <= int(r["tick"]) <= last]
    ticks = [int(r["tick"]) for r in casts]
    frequency = 1 if label == "before" else 1.09
    require(len(ticks) == int(summary["shots"]) >= 10 and ticks[0] == first and ticks[-1] == last,
            "Cadence report differs from actual casts")
    intervals = [b - a for a, b in zip(ticks, ticks[1:])]
    require(set(intervals) == ({20} if label == "before" else {18, 19}), "Unexpected 20-Hz cast intervals")
    average = sum(intervals) / len(intervals)
    number(summary, "interval", average)
    require(abs(average - 20 / frequency) < 0.12, "Cadence does not measure the intended frequency")
    for cast in casts:
        number(cast, "frequency", frequency)
        number(cast, "damage", 10)
        number(cast, "radius", 40)
    return {"casts": len(casts), "mean_interval_ticks": average, "observed_intervals": sorted(set(intervals))}


def fixture(rows):
    opens, closes = events(rows, "CHOICE_OPEN"), events(rows, "CHOICE_CLOSE")
    require(len(opens) == len(closes) == 2, "Two successive reward batches required")
    a, b = opens
    require((a["level"], a["seats"], b["level"], b["seats"]) == ("2", "1,2,3,4", "3", "1,2,3"),
            "Unexpected participants in four-slot fixture")
    require([r["batch"] for r in closes] == [a["batch"], b["batch"]] and
            closes[0]["queued"] == "1" and closes[1]["queued"] == "0" and
            closes[0]["clock"] == b["clock"], "Batch backlog did not chain immediately")
    booked = events(rows, "XP_REWARD_QUEUED")
    require(Counter((r["player"], r["batch"]) for r in booked)
            == Counter((str(i), o["batch"]) for i in range(1, 5) for o in opens), "Seat reward queues differ")
    require(len({r["reward"] for r in booked}) == len(booked), "Shared reward ID across seats")
    require(one(rows, "HERO_GHOST", player=3, active=1)["_index"] < a["_index"], "Missing ghost participant")
    left = one(rows, "CHOICE_LEFT", batch=a["batch"], player=4)
    require(one(rows, "HERO_LEFT", player=4, reason="fixture_leave")["_index"] < left["_index"] < b["_index"]
            and one(rows, "XP_REWARD_LEFT", player=4)["count"] == "2", "Simulated leave failed to clear seat")
    first_applied = choice_input(rows, "UG_006")
    replay = one(rows, "CHOICE_INPUT_SYNC", source=1, option="UG_006", origin="ui", accepted=1,
                 reason="already_submitted", batch=a["batch"], reward=first_applied["reward"])
    require(b["_index"] < replay["_index"] < closes[1]["_index"], "No stale input replay during next batch")
    require(len(events(rows, "CHOICE_APPLIED", reward=first_applied["reward"])) == 1,
            "Replayed input mutated the original reward twice")
    expected = [("1", "UG_006", "ui", 10, 11), ("2", "UG_007", "ui", 40, 44.8),
                ("3", "UG_008", "ui", 1, 1.09)]
    verdict = []
    for opened, outcomes in ((a, expected), (b, [(str(i), "UG_006", "timeout", 11 if i == 1 else 10,
                                                 12 if i == 1 else 11) for i in range(1, 4)])):
        picks = events(rows, "CHOICE_APPLIED", batch=opened["batch"])
        require(len(picks) == len(outcomes), "Missing or repeated reward application")
        deadline = int(opened["deadline"])
        require(deadline - int(opened["clock"]) == 400, "Batch deadline differs from 20 seconds")
        for seat, option, origin, before, after in outcomes:
            pick = one(rows, "CHOICE_APPLIED", player=seat, batch=opened["batch"], option=option, origin=origin)
            one(rows, "XP_REWARD_QUEUED", player=seat, batch=opened["batch"], reward=pick["reward"], seq=pick["seq"])
            number(pick, "before", before)
            number(pick, "after", after)
            require(int(pick["clock"]) == deadline if origin == "timeout" else int(pick["clock"]) < deadline,
                    "Unexpected submission time")
        verdict.append({p["player"]: p["option"] for p in picks})
    frozen, resumed = events(rows, "CHOICE_WORLD")
    require(frozen["paused"] == "1" and resumed["paused"] == "0" and
            all(row["tick"] == frozen["tick"] for row in rows if frozen["_index"] <= row["_index"] <= resumed["_index"]),
            "Simulation progressed while waiting or between batches")
    for name in ("CAST_COMMITTED", "SPELL_CONTACT", "DAMAGE_APPLIED", "SPIT_FIRE", "SPIT_END", "ENEMY_SPAWN"):
        require(not any(frozen["_index"] < r["_index"] < resumed["_index"] for r in events(rows, name)),
                f"{name} during world freeze")
    shot = one(rows, "CAST_COMMITTED", source=1)
    acid = one(rows, "SPIT_FIRE", target=1)
    require(shot["_index"] < frozen["_index"] and acid["_index"] < frozen["_index"], "Missing two in-flight shots")
    for key, amount in ((shot["key"], 10), (acid["key"], 8)):
        hit = one(rows, "DAMAGE_APPLIED", key=key)
        require(hit["_index"] > resumed["_index"], "In-flight shot did not survive freeze")
        number(hit, "amount", amount)
        number(hit, "actual", float(hit["before"]) - amount)
    acid_end = one(rows, "SPIT_END", key=acid["key"], reason="hit", hit=1)
    orb_end = one(rows, "SPELL_CONTACT", cast=shot["cast"], target=shot["target"])
    resume_tick = int(resumed["tick"])
    resumed_hits = {}
    for start, impact, speed in ((shot, orb_end, 60), (acid, acid_end, float(acid["speed"]))):
        travel = hypot(float(impact["x"]) - float(start["x"]), float(impact["y"]) - float(start["y"]))
        arrival = int(impact["tick"])
        require(arrival - int(start["tick"]) == ceil(travel / speed),
                f"{start['key']} did not keep its normal flight time across the pause")
        require(arrival > resume_tick and one(rows, "DAMAGE_APPLIED", key=start["key"])["tick"] == impact["tick"],
                f"{start['key']} damage did not land on its resumed impact")
        resumed_hits[start["key"]] = arrival - resume_tick
    return {"native_clients": 1, "additional_local_actors": 3, "choices_by_batch": verdict,
            "departed_seat": 4, "ghost_seat": 3, "stale_input_replay": "already_submitted",
            "timeout_control_ticks": int(closes[1]["clock"]) - int(b["clock"]), "resumed_projectiles": 2,
            "frozen_battle_tick": int(frozen["tick"]), "resumed_battle_tick": resume_tick,
            "ticks_after_resume_to_damage": resumed_hits}


def verify(path, mouse=False):
    rows = read_native(path)
    end = one(rows, "CARD_END")
    rows = [row for row in rows if row["_index"] <= end["_index"]]
    cases = events(rows, "CARD_CASE")
    required = MOUSE_CASES if mouse else CASES
    if mouse and any(row["name"] == "local_award_confirmation" for row in cases):
        required = required | {"local_award_confirmation"}
    require({r["name"] for r in cases} == required and len(cases) == len(required) == int(end["cases"])
            and all(r["pass"] == "1" for r in cases) and end["failures"] == "0", "Incomplete native case coverage")
    phases = ["mouse_click"] if mouse else ["natural_strong", "size", "speed", "four_seats", "new_round"]
    markers = events(rows, "CARD_PHASE")
    rounds = [r["round"] for r in markers]
    require([r["name"] for r in markers] == phases and len(set(rounds)) == len(rounds), "Invalid native phase sequence")
    require([r["round"] for r in events(rows, "READY")] == rounds, "Run lacks a READY for every phase")
    phase = {r["name"]: [row for row in rows if row["round"] == r["round"]] for r in markers}
    report = {"passed": True, "run": end["run"], "native_clients": 1, "cases_passed": len(cases),
              "checked_cases": [r["name"] for r in cases],
              "natural_level_and_power": natural(phase[phases[0]], "mouse" if mouse else "native_button")}
    if mouse:
        return report
    size = phase["size"]
    applied = choice_input(size, "UG_007")
    before = hit_probe(size, "size_before", 102, 10, 40)
    after = hit_probe(size, "size_after", 102, 10, 44.8)
    require(one(size, "CARD_PROBE", label="size_before")["_index"] < applied["_index"]
            < one(size, "CARD_PROBE", label="size_after")["_index"], "Size comparison out of order")
    require((before["ticks"], after["ticks"]) == (2, 1) and
            isclose(after["projectile_scale"] / before["projectile_scale"], 1.12), "Size or visual ratio incorrect")
    speed = phase["speed"]
    picked = choice_input(speed, "UG_008")
    require(int(one(speed, "CARD_CADENCE", label="before")["last"]) < int(picked["tick"]) <
            int(one(speed, "CARD_CADENCE", label="after")["first"]), "Cadence comparison out of order")
    report["size_at_102_cm"] = {"before": before, "after": after}
    report["haste"] = {name: cadence(speed, name) for name in ("before", "after")}
    report["four_seat_fixture"] = fixture(phase["four_seats"])
    one(phase["new_round"], "XP_RESET", level=1, xp=0, previous=rounds[-2])
    require(not events(phase["new_round"], "CHOICE_APPLIED"), "Old reward entered fresh round")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path, help="full 16-case native button log")
    parser.add_argument("--mouse-log", "--physical-log", type=Path, help="separate 3-case native UI button log")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.log)
        if args.mouse_log:
            mouse_result = verify(args.mouse_log, mouse=True)
            require(result["run"] != mouse_result["run"], "A separate native button run is required")
            result["native_button_run"] = mouse_result
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, f"FAIL: {exc}\n")
    output = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")
    print(output)

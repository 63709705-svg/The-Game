"""Cross-check EV_002 against raw Y3 spawn, spell, HP, UI and cleanup records."""

import argparse
import json
from itertools import combinations
from math import dist
from pathlib import Path

from verify_choices import events, one, read_native, require


def xy(row):
    return float(row["x"]), float(row["y"])


def case(rows, label, **filters):
    return one([r for r in rows if r.get("name") == label], "SEAL_CASE", **filters)


def verify_round(rows, number, rejection, outcome, broken, damage, rocks):
    native = [r for r in rows if r["round"] == str(number)]
    opening = one(native, "SEAL_OPEN", id="EV_002", count=3, start=400, tick=400, deadline=2200)
    rejected = one(native, "SEAL_REJECT", site=f"probe_{rejection}", reason=rejection, tick=400)
    before = case(native, f"before_activation_{number}", tick=399)
    require(before["_index"] < rejected["_index"] < opening["_index"], "Site rejection/activation order")
    if rejection == "rock":
        require(any(xy(rejected) == xy(rock) for rock in rocks), "Rock probe missed the logged terrain")
    finish = one(native, "SEAL_END", id="EV_002", outcome=outcome, left=3-broken, deadline=2200)
    require(int(finish["tick"]) == int(finish["elapsed"]) + 400, "Seal duration mismatch")
    spawns = events(native, "SEAL_SPAWN")
    require([s["slot"] for s in spawns] == ["1", "2", "3"], "Missing, repeated or out-of-order spawn")
    require(len({s["actor"] for s in spawns}) == 3 and len({s["site"] for s in spawns}) == 3,
            "Repeated seal actor or position identifier")
    require(all(dist(xy(a), xy(b)) >= 270 for a, b in combinations(spawns, 2)), "Overlapping seal sites")
    hud = case(native, f"three_at_20s_{number}", tick=400)
    if "markers" in hud:
        require([int(hud[k]) for k in ("markers", "seconds", "remaining", "enemies")] == [3, 90, 3, 0],
                "Spawn-time HUD/countdown or hostile population mismatch")
    require(len(events(native, "SEAL_BREAK")) == broken and len(events(native, "SEAL_REMOVED")) == 3,
            "Wrong number of unique breaks or removals")
    all_hits = events(native, "DAMAGE_APPLIED", relation="objective")
    require(len(all_hits) == 3 * broken, "Unexpected number of spell hits")
    for slot, s in enumerate(spawns, 1):
        actor = s["actor"]
        require(s["object"] == "OB_009" and s["model"] == "100065" and float(s["hp"]) == 30
                and s["tick"] == "400" and opening["_index"] < s["_index"] < hud["_index"],
                "Unexpected seal template, model, HP or spawn timing")
        require(xy(s) != xy(rejected) and all(dist(xy(s), xy(r)) >= float(r["radius"]) + 135 for r in rocks),
                "Accepted site overlaps an obstacle or rejected candidate")
        probe = case(native, f"native_site_{number}_{slot}", site=s["site"])
        if "unit" in probe:
            require(probe["unit"] == s["unit"] and probe["model"] == s["model"] and probe["reachable"] == "1"
                    and float(probe["hp"]) == 30 and dist(xy(probe), xy(s)) < 3, "Native readback differs from spawn")
        require(not events(native, "UNIT_DIED", target=actor) and not events(native, "XP_ORB_DROP", source=actor)
                and not events(native, "ENEMY_SPAWN", target=actor), "Seal was counted as a monster/death/drop")
        hits = events(native, "DAMAGE_APPLIED", target=actor)
        if slot > broken:
            removed = one(native, "SEAL_REMOVED", target=actor, team="objective", reason=outcome, tick=finish["tick"])
            require(not hits and removed["_index"] > finish["_index"], "Undestroyed seal cleanup mismatch")
            continue
        hp = 30
        require(len(hits) == 3, "Seal did not receive precisely three spells")
        for index, hit in enumerate(hits, 1):
            contested = number == 1 and slot == 1 and index == 3
            source, power = (2, 10) if contested else (1, damage)
            cast = one(native, "CAST_COMMITTED", key=hit["key"], cast=hit["cast"], source=source, target=actor)
            contact = one(native, "SPELL_CONTACT", cast=hit["cast"], aim=actor, target=actor, source=source, relation="objective")
            remaining = max(0, hp-power)
            require(cast["_index"] < contact["_index"] < hit["_index"] and int(cast["tick"]) < int(contact["tick"])
                    and contact["tick"] == hit["tick"], "Invalid native cast/contact/damage ordering")
            require(hit["kind"] == "spell" and hit["source"] == str(source) and hit["relation"] == "objective"
                    and float(cast["damage"]) == power and float(hit["before"]) == hp and int(hit["hits"]) == index
                    and float(hit["after"]) == float(hit["actual"]) == remaining and float(hit["amount"]) == hp-remaining,
                    "Objective spell or native HP loss mismatch")
            if remaining:
                tint = one(native, "SEAL_DAMAGED", slot=slot, hp=hit["after"], tick=hit["tick"])
                require(hit["_index"] < tint["_index"], "Surviving seal did not process the hit")
            hp = remaining
        final = hits[-1]
        removed = one(native, "SEAL_REMOVED", target=actor, team="objective", reason="destroyed", tick=final["tick"])
        receipt = one(native, "SEAL_BREAK", actor=actor, slot=slot, source=final["source"], cast=final["key"], left=3-slot, tick=final["tick"])
        require(final["_index"] < removed["_index"] < receipt["_index"] < finish["_index"], "Invalid break/cleanup order")
        if slot == 3:
            require(receipt["tick"] == finish["tick"], "Final break did not finish the event immediately")
    terminal = one(native, "TRAINING_LOCK", reason="all_down")
    require(outcome != "round_ended" or terminal["tick"] == finish["tick"], "Missing early terminal cleanup")
    if outcome == "timeout":
        case(native, "one_left_before_timeout", tick=2199)
        case(native, "timeout_at_110s", tick=2200)
        require(finish["tick"] == "2200" and int(terminal["tick"]) > 2200, "Timeout did not precede battle end")
    return {"round": number, "activation_tick": int(opening["tick"]), "rejected": {"reason": rejection, "xy": xy(rejected)},
            "sites": [{"site": s["site"], "native_unit": int(s["unit"]), "xy": xy(s)} for s in spawns],
            "model": 100065, "spell_contacts": len(all_hits), "destroyed": broken, "remaining": int(finish["left"]),
            "outcome": outcome, "end_tick": int(finish["tick"])}


def verify_races(rows):
    first = [r for r in rows if r["round"] == "1"]
    probe = one(first, "SEAL_CONTEST", slot=1, hp=8, left=3)
    require(probe["unit1"] != probe["unit2"], "Shared native hero handle")
    target = one(first, "SEAL_SPAWN", slot=1)["actor"]
    contact_tick = int(probe["tick"]) + 1
    shots = [one(first, "CAST_COMMITTED", key=probe[key], source=source, target=target, tick=probe["tick"])
             for key, source in (("first", 2), ("second", 1))]
    for shot in shots:
        span = dist(xy(shot), (float(shot["tx"]), float(shot["ty"])))
        require(float(shot["radius"]) < span <= float(shot["radius"])+60
                and float(shot["damage"]) >= float(probe["hp"]), "Both casts must reach and defeat the seal in one tick")
    winner, loser = shots
    require(int(winner["cast"]) < int(loser["cast"]) and winner["_index"] < loser["_index"] < probe["_index"],
            "Wrong native cast order")
    hit = one(first, "DAMAGE_APPLIED", key=winner["key"], tick=contact_tick, before="8.00", actual="0.00")
    receipt = one(first, "SEAL_BREAK", slot=1, source=2, cast=winner["key"], tick=contact_tick, left=2)
    stale = one(first, "SHOT_CANCEL", key=loser["key"], source=1, reason="target_dead", tick=contact_tick)
    require(hit["_index"] < receipt["_index"] < stale["_index"] < case(first, "two_roles_one_break")["_index"]
            and not events(first, "DAMAGE_APPLIED", key=loser["key"])
            and len(events(first, "SEAL_BREAK", actor=target)) == 1, "Duplicate or misattributed destruction")
    case(first, "last_alive_before_deadline", tick=2199)
    last = one(first, "SEAL_SPAWN", slot=3)["actor"]
    impact = one(first, "DAMAGE_APPLIED", target=last, tick=2200, before="8.00", actual="0.00")
    cast = one(first, "CAST_COMMITTED", key=impact["key"], tick=2199)
    end = one(first, "SEAL_END", tick=2200, outcome="success", left=0)
    require(cast["_index"] < impact["_index"] < end["_index"] < case(first, "last_hit_wins_deadline")["_index"],
            "The deadline ran ahead of final damage")
    third = [r for r in rows if r["round"] == "3"]
    last = one(third, "SEAL_SPAWN", slot=3)["actor"]
    late = one(third, "CAST_COMMITTED", target=last, tick=2199)
    end = one(third, "SEAL_END", outcome="timeout", left=1, tick=2200)
    cancel = one(third, "SHOT_CANCEL", key=late["key"], target=last, reason="target_dead", tick=2201)
    require(dist(xy(late), (float(late["tx"]), float(late["ty"]))) > float(late["radius"])+60
            and late["_index"] < end["_index"] < cancel["_index"] < case(third, "late_spell_cannot_reopen")["_index"]
            and not events(third, "DAMAGE_APPLIED", key=late["key"]), "Late projectile affected the timeout")
    require(not events(third, "SEAL_REWARD_QUEUED") and not events(third, "CHOICE_APPLIED", option="AU_007"),
            "Timed-out event produced an imprint reward")
    return {"hero_native_units": [int(probe["unit1"]), int(probe["unit2"])], "contested_tick": contact_tick,
            "lethal_source": 2, "contested_breaks": 1, "deadline_success_tick": 2200, "late_cancel_tick": 2201}


def verify(path):
    rows = read_native(path)
    require(not events(rows, "SEAL_CHECK_ERROR"), "Fixture reported a native error")
    checks = events(rows, "SEAL_CASE")
    ending = one(rows, "SEAL_CHECK_END", failures=0, cases=len(checks))
    require(ending["_index"] > checks[-1]["_index"] and all(r["pass"] == "1" for r in checks)
            and len({r["name"] for r in checks}) == len(checks), "Missing or unsuccessful native checks")
    require([r["round"] for r in events(rows, "READY")] == ["1", "2", "3", "4"]
            and len(events(rows, "SEAL_OPEN")) == len(events(rows, "SEAL_END")) == 3, "Wrong round sequence")
    rocks = events(rows, "ROCK")
    scenarios = [verify_round(rows, *args, rocks) for args in (
        (1, "rock", "success", 3, 11), (2, "boundary", "round_ended", 0, 0), (3, "passage", "timeout", 2, 10))]
    require(len({s["native_unit"] for r in scenarios for s in r["sites"]}) == 9, "Native instances reused across rounds")
    case(rows, "restart_ready", round=4, tick=0)
    first = [r for r in rows if r["round"] == "1"]
    actor = one(first, "SEAL_SPAWN", slot=1)["actor"]
    one(first, "HIT_REJECTED", target=actor, kind="melee", reason="faction")
    probe = case(first, "event_frozen_for_choice")
    opening = one(first, "CHOICE_OPEN", level=2, tick=probe["tick"])
    paused = one(first, "CHOICE_WORLD", paused=1, tick=probe["tick"])
    button = one(first, "CHOICE_NATIVE_PROBE", source=1, touch=0, tick=probe["tick"])
    applied = one(first, "CHOICE_APPLIED", player=1, origin="ui", option="UG_006", batch=opening["batch"])
    synced = one(first, "CHOICE_INPUT_SYNC", accepted=1, source=1, option="UG_006", batch=opening["batch"])
    resume = one(first, "CHOICE_WORLD", paused=0, tick=probe["tick"])
    sequence = [opening, paused, probe, button, applied, synced, resume]
    control_ticks = int(applied["clock"]) - int(opening["clock"])
    require(all(a["_index"] < b["_index"] for a, b in zip(sequence, sequence[1:])) and button["button"] == button["resolved"]
            and len({r["tick"] for r in sequence}) == 1 and control_ticks >= 27, "Card selection advanced the battle clock")
    if "control_ticks" in probe:
        require(int(probe["control_ticks"]) == 27 and int(probe["remaining"]) == 3, "Frozen HUD readback mismatch")
    rewards = events(first, "SEAL_REWARD_QUEUED")
    if rewards:
        require(len(rewards) == 1 and rewards[0]["tick"] == "2200" and rewards[0]["player"] == "1",
                "Deadline success must queue exactly one reward for the only online seat")
        inspected = case(first, "seal_reward_single_confirmation", tick=2200)
        click = one(first, "CHOICE_NATIVE_PROBE", source=1, touch=0, tick=2200)
        applied = one(first, "CHOICE_APPLIED", player=1, origin="ui", option="AU_007", tick=2200)
        synced = one(first, "CHOICE_INPUT_SYNC", source=1, origin="ui", accepted=1, option="AU_007", tick=2200)
        require(rewards[0]["_index"] < inspected["_index"] < click["_index"] < applied["_index"] < synced["_index"]
                and click["button"] == click["resolved"] and applied["reward"] == rewards[0]["reward"],
                "The native imprint confirmation did not claim the original event reward")
    return {"run": rows[0]["run"], "native_clients": 1, "fixture_checks": len(checks), "native_seals": 9,
            "deadline_imprint_confirmed_by_native_ui": bool(rewards), "timeout_imprint_rewards": 0,
            "frozen_battle_tick": int(paused["tick"]), "paused_control_ticks": control_ticks,
            "simultaneous_cases": verify_races(rows), "rounds": scenarios}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = json.dumps(verify(args.log), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(report + "\n", encoding="utf-8")
    print(report)

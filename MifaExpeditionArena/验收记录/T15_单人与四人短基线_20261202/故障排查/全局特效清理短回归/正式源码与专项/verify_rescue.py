"""Cross-check rescue timing, native deaths, spell damage, shared quota and view evidence."""

import argparse
import json
from pathlib import Path

from verify_choices import events, number, one, read_native, require


REVIVE_FX_CASE = "revive_fx_expires_during_choice_then_retires"
CASES = {
    "recovery": {
        "round_defaults", "circle_tracks_ghost", "leaving_ring_clears_progress", "two_helpers_share_one_clock",
        "native_ring_and_progress_match", "choice_freezes_channel", "revives_once_at_ghost", "native_return_feedback",
        "shield_blocks_immediately", "choice_freezes_shield", "shield_covers_final_tick",
        "shield_expires_then_damage_returns", "restored_build_deals_upgraded_damage", "wasd_drives_restored_body",
        REVIVE_FX_CASE,
    },
    "last_charge": {
        "first_rescue_uses_one_charge", "both_ready_for_last_charge", "same_tick_deterministic_single_spend",
        "no_revival_with_empty_budget", "native_exhausted_feedback",
    },
    "last_helper": {"last_helper_at_commit_boundary", "last_helper_death_wins_over_commit"},
    "departure": {"rescuer_departure_interrupts", "target_departure_cancels"},
    "new_round": {"new_round_clears_pending_rescues"},
}


def tick(row):
    return int(row["tick"])


def case(rows, case_name, **fields):
    return one([r for r in rows if r.get("name") == case_name], "RESCUE_CASE", **fields)


def recover(rows):
    starts = events(rows, "RESCUE_START", player=1, life=1, radius=240)
    require(len(starts) == 2 and [s["helpers"] for s in starts] == ["1", "2"], "Missing single/shared starts")
    death = one(rows, "GHOST_ENTER", player=1)
    interruption = one(rows, "RESCUE_INTERRUPTED", player=1, reason="empty", progress=12)
    require(death["_index"] < starts[0]["_index"] < interruption["_index"] < starts[1]["_index"]
            and tick(interruption)-tick(starts[0]) == 12, "Range exit did not interrupt twelve ticks of work")
    done = one(rows, "RESCUE_COMPLETE", player=1, life=2, helpers=2, remaining=1)
    native = one(rows, "HERO_REVIVED", player=1, life=2)
    release = one(rows, "GHOST_EXIT", player=1, reason="revived")
    require(tick(done)-tick(starts[1])+1 == 60 and tick(done) == tick(native) == tick(release),
            "Revival did not occur on the sixtieth simulation tick")
    number(done, "hp", 50)
    number(done, "x", 0, 2)
    number(done, "y", 360, 2)
    returned = case(rows, "revives_once_at_ghost")
    actual = [float(returned[k]) for k in ("x", "y")]
    number(returned, "x", 0, 2)
    number(returned, "y", 360, 2)
    number(done, "requested_x", 0, 2)
    number(done, "requested_y", 360, 2)
    require(done["landing"] == "ghost", "Open terrain did not restore the ghost's exact position")
    award = one(rows, "CHOICE_APPLIED", player=1, option="UG_006")
    paused = case(rows, "choice_freezes_channel", control_ticks=25)
    require(starts[1]["_index"] < paused["_index"] < award["_index"] < done["_index"],
            "Missing ghost upgrade in the interrupted simulation clock")
    window = events(rows, "CHOICE_WORLD", paused=1)
    require(len(window) == 2 and tick(window[0]) == tick(paused)
            and tick(window[1]) == tick(case(rows, "choice_freezes_shield", control_ticks=25)),
            "Selection did not suspend the active channel and shield")
    shield_end = one(rows, "RESCUE_SHIELD_END", player=1)
    expiry = int(done["shield_until"])
    require(expiry-tick(done) == 20 and tick(shield_end) == expiry, "Shield did not expire on tick +20")
    rejected = events(rows, "HIT_REJECTED", target=1, kind="melee", reason="invulnerable")
    require([tick(r) for r in rejected] == [tick(done), tick(window[1]), expiry-1],
            "Missing immediate, paused or final protected hit")
    resumed = one(rows, "DAMAGE_APPLIED", kind="melee", target=1, amount="7.00")
    require(tick(resumed) == expiry and shield_end["_index"] < resumed["_index"], "Damage returned too early or late")
    number(resumed, "before", 50)
    number(resumed, "actual", 43)
    shot = one(rows, "CAST_COMMITTED", source=1)
    impact = one(rows, "DAMAGE_APPLIED", source=1, key=shot["key"], target=shot["target"], relation="enemy")
    require(done["_index"] < shot["_index"] < impact["_index"], "Upgraded damage missing after revival")
    number(shot, "damage", 11)
    number(impact, "actual", 89)
    press = one(rows, "INPUT", source="injected", mask=1)
    release_key = one(rows, "INPUT", source="injected", mask=0)
    distance = float(case(rows, "wasd_drives_restored_body")["distance"])
    require(done["_index"] < press["_index"] < release_key["_index"] and distance > 70,
            "WASD did not drive the restored body")
    widgets = case(rows, "native_ring_and_progress_match")
    require(int(widgets["segments"]) > 0 and abs(float(widgets["ratio"]) - 25/60) < 0.015,
            "Native HUD did not show the rescue radius and progress")
    pauses = {}
    for level in (2, 3):
        opened = one(rows, "CHOICE_OPEN", level=level)
        closed = one(rows, "CHOICE_CLOSE", batch=opened["batch"], level=level)
        require(tick(opened) == tick(closed) and opened["_index"] < closed["_index"],
                "Rescue upgrade did not stay on the same simulation tick")
        pauses[str(level)] = int(closed["clock"]) - int(opened["clock"])
        require(pauses[str(level)] >= 25, "Rescue choice pause was too short")
    return {"single_helper_interrupted_ticks": 12, "shared_channel_ticks": 60, "radius_cm": int(starts[0]["radius"]),
            "return_hp": float(done["hp"]), "return_cm": actual, "shield_ticks": expiry-tick(done), "first_unprotected_hp": 43,
            "restored_spell_damage": float(shot["damage"]), "restored_body_walk_cm": distance,
            "pause_control_ticks_by_level": pauses, "visible_ring_segments": int(widgets["segments"])}


def revive_fx(rows):
    birth = one(rows, "RESCUE_COMPLETE", player=1, life=2)
    paused = one(rows, "CHOICE_OPEN", level=3)
    closed = one(rows, "CHOICE_CLOSE", batch=paused["batch"], level=3)
    frozen = case(rows, "choice_freezes_shield", control_ticks=25)
    retire = case(rows, REVIVE_FX_CASE, born_live="true", paused_expired="true", elapsed=20, **{"pass": 1})
    require(birth["_index"] < paused["_index"] < frozen["_index"] < closed["_index"] < retire["_index"]
            and tick(birth) < tick(paused) == tick(frozen) == tick(closed) < tick(retire),
            "Revival effect observations were outside the level-three pause and resumed battle")
    control_ticks = int(closed["clock"]) - int(paused["clock"])
    require(control_ticks >= 45 and tick(retire) - tick(birth) == 20,
            "Expected the extended choice and rescue effect cleanup at battle tick +20")
    return {"native_exists_at_birth": True, "birth_tick": tick(birth), "native_absent_in_open_choice": True,
            "pause_tick": tick(paused), "open_control_tick": int(paused["clock"]),
            "close_control_tick": int(closed["clock"]), "pause_control_ticks": control_ticks,
            "ledger_empty_at_retirement": True, "retirement_tick": tick(retire)}


def last_charge(rows):
    completions = events(rows, "RESCUE_COMPLETE")
    require([(r["player"], r["remaining"]) for r in completions] == [("4", "1"), ("2", "0")],
            "Two charges did not resolve to the setup victim and the stable seat winner")
    starts = [one(rows, "RESCUE_START", player=id_, helpers=1) for id_ in (2, 3)]
    boundary = case(rows, "both_ready_for_last_charge", a=59, b=59, remaining=1)
    lost = one(rows, "RESCUE_INTERRUPTED", player=3, progress=59, reason="exhausted")
    require(tick(starts[0]) == tick(starts[1]) == tick(boundary)-58
            and tick(completions[1]) == tick(lost) == tick(boundary)+1
            and not events(rows, "HERO_REVIVED", player=3) and len(events(rows, "HERO_REVIVED")) == 2,
            "Last charge was duplicated, delayed or assigned inconsistently")
    require(tick(case(rows, "no_revival_with_empty_budget")) >= tick(lost)+60,
            "Exhausted target was not observed for a full channel")
    return {"shared_charges": 2, "contenders": [2, 3], "winner": 2, "remaining": 0,
            "competition_tick": tick(completions[1])}


def verify(path, *, legacy_24=False):
    rows = read_native(path)
    end = one(rows, "RESCUE_END", failures=0)
    rows = [r for r in rows if r["_index"] <= end["_index"]]
    require(not events(rows, "RESCUE_ERROR"), "Lua rescue scenario raised an error")
    phases = events(rows, "RESCUE_PHASE")
    require([p["name"] for p in phases] == list(CASES) and len({p["round"] for p in phases}) == len(CASES)
            and [r["round"] for r in events(rows, "READY")] == [p["round"] for p in phases], "Missing native round")
    groups = {}
    for p in phases:
        group = groups[p["name"]] = [r for r in rows if r["round"] == p["round"]]
        cases = events(group, "RESCUE_CASE")
        expected = CASES[p["name"]]
        if legacy_24:
            expected = expected - {REVIVE_FX_CASE}
        require(len(cases) == len(expected) and {r["name"] for r in cases} == expected
                and all(r["pass"] == "1" for r in cases), f"Missing or failed rescue cases in {p['name']}")
    total = sum(map(len, CASES.values())) - int(legacy_24)
    require(int(end["cases"]) == total, "Incomplete native suite")
    restored = recover(groups["recovery"])
    if legacy_24:
        pauses = restored["pause_control_ticks_by_level"]
        if pauses["2"] == pauses["3"]:
            restored["pause_control_ticks_each"] = pauses["2"]
    else:
        restored["revive_fx"] = revive_fx(groups["recovery"])
    contested = last_charge(groups["last_charge"])
    wipe = groups["last_helper"]
    ready = case(wipe, "last_helper_at_commit_boundary", progress=59)
    lethal = one(wipe, "UNIT_DIED", team="hero", target=2, kind="melee")
    ai = one(wipe, "ENEMY_MELEE", player=2)
    defeat = one(wipe, "PARTY_DEFEAT", living=0, ghosts=2)
    require(tick(ready)+1 == tick(lethal) == tick(ai) == tick(defeat) and ai["_index"] < defeat["_index"]
            and not events(wipe, "RESCUE_COMPLETE") and not events(wipe, "HERO_REVIVED"),
            "Defeat and the final channel tick were not resolved in the same simulation frame")
    departure = groups["departure"]
    require(len(events(departure, "RESCUE_START", player=1)) == 2
            and len(events(departure, "RESCUE_INTERRUPTED", player=1, reason="empty", progress=7)) == 1
            and len(events(departure, "RESCUE_INTERRUPTED", player=1, reason="left", progress=7)) == 1
            and not events(departure, "RESCUE_COMPLETE"), "Disconnect bookkeeping failed")
    return {"run": end["run"], "native_clients": 1, "max_fixture_seats": 4, "cases_passed": total,
            "recovery": restored, "last_charge": contested, "last_helper_defeat_tick": tick(defeat),
            "cases": [r["name"] for r in events(rows, "RESCUE_CASE")]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--legacy-24", action="store_true",
                        help="Read an archived 24-case suite predating the revival effect lifetime check")
    args = parser.parse_args()
    try:
        report = verify(args.log, legacy_24=args.legacy_24)
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, f"FAIL: {exc}\n")
    contents = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(contents + "\n", encoding="utf-8")
    print(contents)

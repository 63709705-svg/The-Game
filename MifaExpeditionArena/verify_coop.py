"""Cross-check the friendly-fire, ghost and solo defeat cases in a single Y3 log."""
import argparse
import json
from math import hypot
from pathlib import Path

from verify_choices import events, number, one, read_native, require


def verify(path):
    rows = read_native(path)
    phases = {r["name"]: r["round"] for r in events(rows, "COOP_PHASE")}
    require(len(phases) == len(set(phases.values())) == 3, "Expected three separate rounds")
    projectile, ghost, solo = ([r for r in rows if r["round"] == phases[key]]
                               for key in ("projectile", "ghost", "single_player_defeat"))
    tests = events(rows, "COOP_CASE")
    names = {t["name"] for t in tests}
    expected = {"only_aims_at_enemies", "first_ally_blocks_once", "outside_base_radius",
                "scaled_friendly_damage_and_radius", "nearer_enemy_blocks", "one_ghost_for_two_lethal_hits",
                "keeps_level_and_build", "ghost_cannot_attack_or_draw_aggro", "outside_pickup_radius_before_walk",
                "ghost_walks_and_collects", "ghost_can_choose_independently", "projectile_passes_real_ghost",
                "solo_last_death_ends_once", "no_pickup_on_defeat_tick", "native_revival_cannot_reopen_defeat"}
    require(names == expected and len(tests) == len(expected) and all(t["pass"] == "1" for t in tests),
            "Missing or failed coop checks")
    one(rows, "COOP_END", cases=len(expected), failures=0)
    require(not events(rows, "COOP_ERROR"), "Fixture encountered an error")
    ff = events(projectile, "FRIENDLY_FIRE")
    require(len(ff) == 2, "Expected two friendly hits")
    for item, base in zip(ff, (10, 11)):
        cast = one(projectile, "CAST_COMMITTED", key=item["key"], source=1, target=item["aim"])
        contact = one(projectile, "SPELL_CONTACT", cast=cast["cast"], source=1, target=3, relation="ally")
        damage = one(projectile, "DAMAGE_APPLIED", key=item["key"], target=3, relation="ally")
        number(item, "ratio", 0.10)
        number(item, "base", base)
        number(item, "procs", 0)
        number(damage, "amount", base / 10, 0.012)
        number(damage, "actual", float(damage["before"]) - base / 10, 0.012)
        require(int(item["aim"]) >= 10 and len(events(projectile, "DAMAGE_APPLIED", key=item["key"])) == 1
                and cast["_index"] < contact["_index"] < damage["_index"] < item["_index"],
                "Friendly hit did not resolve once along the cast path")
    enter = one(ghost, "GHOST_ENTER")
    death = one(ghost, "UNIT_DIED", target=1, team="hero", deaths=1)
    walk = next(t for t in tests if t["name"] == "ghost_walks_and_collects")
    drop = one(ghost, "XP_ORB_DROP", id=walk["id"])
    pickup = one(ghost, "XP_PICKUP", id=walk["id"], player=1)
    gain = one(ghost, "XP_TEAM", id=walk["id"], gained=4, total=14)
    pressed = one(ghost, "INPUT", source="injected", mask=1)
    released = one(ghost, "INPUT", source="injected", mask=0)
    require(drop["_index"] < death["_index"] < enter["_index"] < pressed["_index"] < pickup["_index"]
            < gain["_index"] < released["_index"], "Ghost movement/pickup did not follow death and WASD input")
    distance = hypot(float(walk["to_x"]) - float(walk["from_x"]), float(walk["to_y"]) - float(walk["from_y"]))
    require(distance > 100 and not events(ghost, "PARTY_DEFEAT"), "Unexpected ghost displacement or defeat")
    requires_ghost = one(ghost, "CHOICE_APPLIED", player=1, option="UG_008")
    require(enter["_index"] < requires_ghost["_index"], "Upgrade was not granted while a ghost")
    end = one(solo, "PARTY_DEFEAT")
    killed = one(solo, "UNIT_DIED", target=1, team="hero", kind="melee")
    require(killed["_index"] < end["_index"] and not events(solo, "HERO_REVIVED"), "Solo death did not end the round")
    require(int(killed["tick"]) % 2 == 0 and one(solo, "XP_ORB_DROP")["_index"] < killed["_index"]
            and not events(solo, "XP_PICKUP") and one(solo, "HERO_REVIVE_IGNORED")["_index"] > end["_index"],
            "Missing same-tick pickup and late native revival coverage")
    return {"run": rows[0]["run"], "native_clients": 1, "max_fixture_seats": 4, "passed": len(tests),
            "friendly_hp_loss": [float(r["amount"]) for r in ff], "ghost_walk_cm": round(distance, 2),
            "ghost_pickup_xp": int(gain["gained"]), "ghost_upgrade": requires_ghost["option"],
            "solo_defeats": 1, "cases": [r["name"] for r in tests]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = json.dumps(verify(args.log), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(result + "\n", encoding="utf-8")
    print(result)

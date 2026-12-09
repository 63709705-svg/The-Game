"""Check a single Y3 -CheckCombat player log and optionally save its evidence."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path


CASES = set("""
hero_100 no_target nearest_tie cancel_dead_target new_cast_reselects reselected_hit
range_limit flight_speed tracks_new_position friendly_rejected invulnerable_rejected
duplicate_once death_once melee_out_of_range two_attackers_one_death dead_caster_stops
old_shot_survives_caster expiry round_cleanup no_distant_damage blocks_across_rock navigates_rock
two_melee_timers moving_engagement kites_rock reject_wall reject_rock reject_safe_zone
reject_near_player candidate_paths reaches_cap holds_cap refill_on_schedule normal_opening
""".split())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(path):
    events = []
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        if "[MIFA]" in line:
            tail = line.split("[MIFA]", 1)[1]
            events.append(dict(word.split("=", 1) for word in tail.split() if "=" in word))
        require("[error]" not in line.lower() and "[fatal]" not in line.lower(), line)
    require(events and len({e["run"] for e in events}) == 1, "Expected one run")
    require({e["client"] for e in events} == {"1"}, "Expected client 1")
    by_event = defaultdict(list)
    for event in events:
        by_event[event["event"]].append(event)
    checks = {e["name"]: e for e in by_event["COMBAT_CHECK"]}
    require(CASES <= checks.keys(), f"Missing {CASES-checks.keys()}")
    require(all(e["pass"] == "1" for e in checks.values()), str([k for k,v in checks.items() if v["pass"] != "1"]))
    end = by_event["COMBAT_END"]
    require(len(end) == 1 and end[0]["failures"] == "0" and int(end[0]["cases"]) == len(checks),
            "Incomplete suite")
    require(not by_event["COMBAT_ERROR"], "Engine fixture error")
    rounds = {e["name"]: e["round"] for e in by_event["COMBAT_PHASE"]}
    require(by_event["READY"] and all(e["players"] == e["roster"] == "1" and e["encounter"] == "EN_001"
                                      for e in by_event["READY"]), "Wrong roster or encounter")

    def key(e):
        return e["round"], e["key"]

    def in_phase(kind, phase):
        return [e for e in by_event[kind] if e["round"] == rounds[phase]]

    casts = {key(e): e for e in by_event["CAST_COMMITTED"]}
    hits = by_event["HIT_RESOLVED"]
    damage = by_event["DAMAGE_APPLIED"]
    resolved = {key(e): e for e in hits}
    contacts = defaultdict(list)
    for row in by_event["SPELL_CONTACT"]:
        contacts[row["round"], row["cast"]].append(row)
    records_aim = any("aim" in row or "relation" in row for row in by_event["SPELL_CONTACT"] + damage + hits)
    deaths = by_event["UNIT_DIED"]
    require(Counter(map(key,hits)) == Counter(map(key,damage)), "Hit and HP ledgers disagree")
    require(len(set(map(key,damage))) == len(damage), "A hit was applied twice")
    require(len({(e["round"],e["target"]) for e in deaths}) == len(deaths), "Duplicate death")
    require(Counter(map(key,deaths)) == Counter(key(e) for e in damage if float(e["actual"]) == 0), "Death ledger mismatch")
    for e in damage:
        require(float(e["before"]) > float(e["after"]) == float(e["actual"]), f"HP mismatch {e}")
        require(math.isclose(float(e["before"])-float(e["actual"]),float(e["amount"])), f"Damage mismatch {e}")
        if e["cast"] != "0":
            c = casts[key(e)]
            hit = resolved[key(e)]
            require(c["cast"] == hit["cast"] == e["cast"] and c["source"] == hit["source"] == e["source"]
                    and hit["target"] == e["target"] and hit["tick"] == e["tick"]
                    and float(e["amount"]) <= 10 and int(c["tick"]) <= int(e["tick"]) < int(c["expires"]),
                    f"Unexpected projectile {e}")
            if records_aim:
                touched = contacts[e["round"], e["cast"]]
                require(len(touched) == 1, f"Expected one first contact for {c['key']}")
                contact = touched[0]
                relation = "ally" if 1 <= int(e["target"]) <= 4 else "enemy"
                require(contact["source"] == c["source"] and contact["target"] == e["target"]
                        and contact["tick"] == e["tick"] and c["source"] != e["target"]
                        and all(row.get("aim") == c["target"] and row.get("relation") == relation
                                for row in (contact, hit, e)), f"Contact/aim mismatch for {c['key']}")
            else:
                require(c["target"] == e["target"], f"Legacy cast target mismatch for {c['key']}")
    for c in casts.values():
        distance = math.hypot(float(c["tx"])-float(c["x"]),float(c["ty"])-float(c["y"]))
        require(distance <= 1250.05 and int(c["expires"])-int(c["tick"]) == 60, f"Cast range/TTL mismatch {c}")
    cancel = by_event["SHOT_CANCEL"]
    require({"expired","target_dead","reset"} <= {e["reason"] for e in cancel}, "Incomplete cancellation evidence")
    for e in cancel:
        require(key(e) in casts and not any(key(d)==key(e) for d in damage), "Cancelled shot dealt damage")
        if e["reason"] == "expired":
            require(casts[key(e)]["expires"] == e["tick"], "Flight expired at wrong time")
    rejected = {e["key"]:e["reason"] for e in by_event["HIT_REJECTED"]}
    for shot, why in {"qa-ally":"faction","qa-invulnerable":"invulnerable","qa-duplicate":"duplicate",
                      "qa-lethal-b":"target_dead","qa-two-b":"target_dead","qa-range":"range",
                      "qa-stale":"stale_actor", "qa-rock":"blocked"}.items():
        require(rejected.get(shot) == why, f"Expected {shot} rejected for {why}")
    require(any(e["source_alive"] == "0" and e["cast"] != "0" for e in in_phase("HIT_RESOLVED","damage")),
            "In-flight hit after caster death missing")
    chase_hits = in_phase("HIT_RESOLVED","chase")
    melee = defaultdict(list)
    for e in chase_hits:
        if e["kind"] == "melee":
            melee[e["source"]].append(int(e["tick"]))
    require(len(melee) == 2 and all(len(ticks) >= 2 and all(b-a >= 30 for a,b in zip(ticks,ticks[1:]))
                                   for ticks in melee.values()), "Independent melee cooldowns missing")
    chase_casts = in_phase("CAST_COMMITTED","chase")
    require(any(e["moving"] == "1" for e in chase_casts) and any(e["moving"] == "1" and e["kind"] == "spell"
                 for e in chase_hits), "No moving cast and moving hit")
    require(any(e["team"] == "enemy" and e["kind"] == "spell" for e in in_phase("UNIT_DIED","chase")),
            "No enemy kill during moving engagement")
    require(in_phase("CAST_COMMITTED","normal_opening") and in_phase("DAMAGE_APPLIED","normal_opening"),
            "Natural opening produced no cast or damage")
    beats = [e for e in events if e["event"] in {"ENEMY_SPAWN","ENEMY_SPAWN_SKIP"}
             and e["round"] == rounds["spawn_director"]]
    require([int(e["tick"]) for e in beats] == list(range(10,10+40*len(beats),40)),
            "Spawn attempts skipped a beat or ran twice")
    require([int(e["attempt"]) for e in beats] == list(range(1,len(beats)+1)), "Spawn attempt mismatch")
    require([int(e["alive"]) for e in beats[:5]] == list(range(1,6)), "Did not reach the single-player cap")
    require(len(beats) >= 8 and all(e["reason"] == "cap" and e["alive"] == "5" for e in beats[5:-1])
            and beats[-1]["event"] == "ENEMY_SPAWN" and beats[-1]["alive"] == "5", "Cap/refill mismatch")
    candidates = {e["id"]: e for e in by_event["SPAWN_POINT_CHECK"]}
    require(len(candidates) == int(checks["candidate_paths"]["total"]) and
            all(e["valid"] == "1" for e in candidates.values()), "Invalid or duplicated spawn candidate")
    for e in by_event["ENEMY_SPAWN"]:
        x, y = float(e["x"]), float(e["y"])
        require(e["point"] in candidates and x==float(candidates[e["point"]]["x"]) and
                y==float(candidates[e["point"]]["y"]), f"Spawn differs from its registered position {e}")
        require(0 < int(e["alive"]) <= int(e["cap"]) == 5 and float(e["nearest"]) >= 650 and
                e["point"] != "none" and math.hypot(x,y)>975 and max(abs(x),abs(y))<6197, f"Unsafe spawn {e}")
        for rock in by_event["ROCK"]:
            closest = math.hypot(x-float(rock["x"]),y-float(rock["y"]))
            require(closest > float(rock["radius"])+75, f"Spawn overlaps {rock['id']}")
    contacts = in_phase("ENEMY_MELEE","chase")
    require(len(contacts) == sum(map(len,melee.values())) and all(float(e["distance"]) <= float(e.get("reach_cm",150))+.01
            and int(e["next"]) == int(e["tick"])+30 and int(e["damage"]) == 6 for e in contacts),
            "Native chase contacts inconsistent with melee log")
    if "contact_edge" in rounds or any("reach_cm" in e for e in contacts):
        require({"crawler_111cm_safe","crawler_can_dodge_windup","crawler_110cm_hits","crawler_held_contact"} <= checks.keys(),
                "Missing crawler boundary checks")
        attempts = in_phase("ENEMY_MELEE_WINDUP","contact_edge")
        misses = in_phase("ENEMY_MELEE_MISS","contact_edge")
        strikes = in_phase("ENEMY_MELEE","contact_edge")
        require(len(attempts)==3 and len(misses)==1 and len(strikes)==2, "Wrong number of real crawler strikes")
        for windup,outcome in zip(attempts,[misses[0],*strikes]):
            require(int(outcome["tick"])==int(windup["tick"])+10 and outcome["player"]==windup["player"]
                    and outcome["enemy"]==windup["enemy"], "Crawler strike resolved outside its windup")
        require(float(misses[0]["distance"])==111 and all(float(e["distance"])==110
                and e["reach_cm"]=="110" and e["damage"]=="6" for e in strikes)
                and int(strikes[1]["tick"])-int(strikes[0]["tick"])==40,"Incorrect crawler contact boundary or interval")
    return {"run": events[0]["run"], "single_player": True, "checks": len(checks), "passed": True,
            "walkable_spawn_points": len(candidates),
            "spawn_ticks": [int(e["tick"]) for e in beats if e["event"]=="ENEMY_SPAWN"],
            "spawn_skipped_at_cap": [int(e["tick"]) for e in beats if e["reason"]=="cap"],
            "closest_natural_spawn_cm": min(float(e["nearest"]) for e in by_event["ENEMY_SPAWN"]),
            "opening_casts": len(in_phase("CAST_COMMITTED","normal_opening")),
            "opening_deaths": len(in_phase("UNIT_DIED","normal_opening")), "chase_melee_ticks": dict(melee),
            "moving_casts": sum(e["moving"] == "1" for e in chase_casts),
            "moving_hits": sum(e["moving"] == "1" and e["kind"] == "spell" for e in chase_hits),
            "details": {k:{a:b for a,b in e.items() if a not in {"event","client","mode","run","pass","name"}}
                        for k,e in checks.items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = json.dumps(verify(args.log), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(report+"\n", encoding="utf-8")
    print(report)

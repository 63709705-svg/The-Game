"""Recompute the native area-spell checks in round 3 of a -CheckBuild session."""
import argparse
import json
import math
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_choices import events, one, require


def approx(a, b):
    return abs(float(a) - float(b)) <= .025


def load(path):
    rows = []
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        require("[error]" not in line.lower() and "stack traceback:" not in line.lower(), "Lua error in log")
        if "[MIFA] " in line:
            rows.append(dict(re.findall(r"(\w+)=([^\s]+)", line.split("[MIFA] ", 1)[1])))
    require(rows and len({r["run"] for r in rows}) == 1 and len({r["client"] for r in rows}) == 1,
            "Supply a single native client/run per log")
    end = one(rows, "BUILD_END", failures=0)
    require(not events(rows, "BUILD_ERROR") and not events(rows, "BUILD_PROBE_ERROR"), "Incomplete native scenario")
    return rows[:rows.index(end) + 1]


def verify_rows(all_rows, owners):
    rows = [r for r in all_rows if r.get("round") == "3"]

    def case(label):
        return one([r for r in rows if r.get("name") == "area_" + label], "BUILD_CASE", **{"pass": 1})

    def cast(zone, spell):
        return one(rows, "AREA_CAST", id=zone, spell=spell)

    def targets(z, stage):
        probes = events(rows, "AREA_PROBE_TARGET", id=z["id"], stage=stage)
        require(len(probes) == len({p["actor"] for p in probes}) == 5, f"Missing native positions at {stage}")
        require(sorted(p["team"] for p in probes) == ["enemy", "enemy", "hero", "hero", "objective"],
                "Wrong set of geometrical probes")
        return probes

    def distance(z, p):
        return math.hypot(float(p["x"]) - float(z["x"]), float(p["y"]) - float(z["y"]))

    def check_pulse(z, sequence, tick, reason, alive, stage=None, only_enemy=None):
        pulse = one(rows, "AREA_PULSE", id=z["id"], spell=z["spell"], source=z["source"],
                    pulse=sequence, tick=tick, reason=reason, source_alive=int(alive))
        prefix = f"r3.a{z['id']}.p{sequence}.t"
        hits = [r for r in events(rows, "HIT_RESOLVED") if r["key"].startswith(prefix)]
        damage = [r for r in events(rows, "DAMAGE_APPLIED") if r["key"].startswith(prefix)]
        require(len({h["target"] for h in hits}) == len(hits) == len(damage), "Duplicate/missing native receipt")
        if stage:
            probes = targets(z, stage)
            expected = {p["actor"]: p for p in probes if p["actor"] != z["source"] and p["eligible"] == "1"
                        and distance(z, p) <= float(z["radius"])}
            on_trigger = [p for p in probes if p["team"] == "enemy" and p["eligible"] == "1"
                          and distance(z, p) <= float(z["trigger"])]
            if reason == "contact":
                require(on_trigger and pulse["activator"] == str(min(int(p["actor"]) for p in on_trigger)),
                        "No eligible enemy in trigger range or wrong contact activator")
            else:
                require(pulse["activator"] == "0" and (reason == "interval" or not on_trigger), "Improper mine trigger")
        else:
            expected = {only_enemy: None}
        require({h["target"] for h in hits} == set(expected), f"Actual hit set differs from geometry: {prefix}")
        for h in hits:
            target = h["target"]
            p = expected[target]
            relation = ("ally" if p["team"] == "hero" else p["team"]) if p else "enemy"
            key = prefix + target
            require(h["key"] == key and h["source"] == z["source"] and h["spell"] == z["spell"]
                    and h["source_alive"] == str(int(alive)) and h["tick"] == str(tick) and h["relation"] == relation
                    and distance(z, h) <= float(z["radius"]) + .025, "Incorrect ownership, timing or radius")
            d = one(damage, "DAMAGE_APPLIED", key=key, spell=z["spell"], tick=tick, source=z["source"],
                    target=target, relation=relation, kind="spell")
            amount = float(z["damage"]) * (.1 if relation == "ally" else 1)
            require(approx(float(d["before"]) - float(d["actual"]), amount) and approx(d["actual"], d["after"])
                    and approx(d["amount"], amount), "Native HP delta differs from cast snapshot")
            if p:
                require(approx(p["hp"], d["before"]) and approx(h["x"], p["x"]) and approx(h["y"], p["y"]),
                        "Native sample and hit target diverged")
            if relation == "ally":
                ff = one(rows, "FRIENDLY_FIRE", key=key, target=target, source=z["source"], procs=0)
                require(approx(ff["ratio"], .1) and approx(ff["amount"], amount), "Wrong friendly-fire multiplier")
        return len(hits)

    def finished(z, pulses, hits, reason):
        one(rows, "AREA_END", id=z["id"], spell=z["spell"], source=z["source"], tick=z["expires"],
            pulses=pulses, hits=hits, reason=reason)
        require(len(events(rows, "AREA_PULSE", id=z["id"])) == pulses, "Extra or missing pulse")

    m = cast(case("mark_rear_and_native_radii")["id"], "SP_007")
    tie = case("mark_contact_and_timeout_once")
    enemy = tie["enemy"]
    require(m["source"] == "1" and m["boundary_fx"] == "101492" and m["body_fx"] == "102547"
            and float(m["radius"]) == 170 and float(m["trigger"]) == 75 and int(m["expires"])-int(m["tick"]) == 40,
            "Unexpected native mine configuration")
    waiting = targets(m, "waiting")
    inner = [p["team"] for p in waiting if distance(m, p) <= float(m["trigger"])]
    require(inner.count("hero") == 2 and "objective" in inner and "enemy" not in inner,
            "Mine did not wait with non-triggering bodies inside")
    case("mark_players_and_seal_do_not_trigger")
    require(check_pulse(m, 1, int(m["expires"]), "contact", True, "contact") == 3, "Mine targets")
    finished(m, 1, 3, "contact")
    case("closed_receipt_rejected")

    z = cast(case("mark_timed_blast")["id"], "SP_007")
    case("mark_outer_band_waits")
    require(check_pulse(z, 1, int(z["expires"]), "timeout", True, "timeout") == 1, "Timed mine targets")
    finished(z, 1, 1, "timeout")

    v = cast(case("vortex_native_body_and_boundary")["id"], "SP_013")
    start = int(v["tick"])
    require(v["target"] == enemy and v["interval"] == "10" and float(v["radius"]) == 200
            and start+30 == int(v["expires"]) and v["boundary_fx"] == "101492" and v["body_fx"] == "102533",
            "Unexpected vortex placement, clock or radius")
    freeze = case("choice_pauses_effect_and_pulses")
    paused_tick = int(freeze["frozen"])
    require(start < paused_tick < start+10 and int(freeze["control"]) >= 14, "Upgrade did not pause an armed vortex")
    one(rows, "CHOICE_WORLD", paused=1, tick=paused_tick)
    one(rows, "CHOICE_WORLD", paused=0, tick=paused_tick)
    for label in ("no_per_frame_damage", "vortex_first_pulse", "vortex_exit_and_locked_center", "vortex_reentry_and_expiry"):
        case(label)
    counts = [check_pulse(v, s, start+10*s, "interval", True, f"pulse{s}") for s in (1, 2, 3)]
    require(counts == [3, 1, 2], "Exit/re-entry or temporary immunity changed the wrong pulse")
    finished(v, 3, 6, "expired")

    orphans = case("orphans_finish_without_new_casts")
    case("dead_owner_cannot_recast")
    case("independent_pulse_clocks")
    death = one(rows, "UNIT_DIED", target=1, team="hero", deaths=1)
    revive = one(rows, "HERO_REVIVED", player=1, life=2)
    require(not [r for r in rows[rows.index(death)+1:rows.index(revive)] if r.get("source") == "1"
                 and r["event"] in {"AREA_CAST", "CAST_COMMITTED"}], "Dead owner made a fresh cast")
    orphan_hits = 0
    for field in ("mark", "first", "second"):
        mine = field == "mark"
        z = cast(orphans[field], "SP_007" if mine else "SP_013")
        require(rows.index(z) < rows.index(death), "Orphan was cast after death")
        pulses = 1 if mine else 3
        for s in range(1, pulses+1):
            t = int(z["expires"]) if mine else int(z["tick"])+s*10
            orphan_hits += check_pulse(z, s, t, "timeout" if mine else "interval", False, only_enemy=enemy)
        finished(z, pulses, pulses, "timeout" if mine else "expired")
    first, second = (cast(orphans[f], "SP_013") for f in ("first", "second"))
    require(first["id"] != second["id"] and int(second["tick"]) == int(first["tick"])+2 and orphan_hits == 7,
            "Two overlapping vortices did not retain independent clocks")
    if owners < 4:
        departure = case("departed_owner_rejected")
        left = one(rows, "HERO_LEFT", player=departure["seat"], reason="area_fixture_leave")
        for field, spell in (("mark", "SP_007"), ("vortex", "SP_013")):
            zone = cast(departure[field], spell)
            one(rows, "AREA_END", id=zone["id"], source=left["player"], reason="left", pulses=0, hits=0)
        require(not [r for r in rows[rows.index(left)+1:] if r.get("source") == left["player"]
                     and r["event"] in {"AREA_CAST", "CAST_COMMITTED"}], "Departed owner made a new cast")
    case("all_native_effects_retired")
    shared = [r for r in rows if r["event"].startswith("AREA_") or r["event"] in {"HIT_RESOLVED","DAMAGE_APPLIED","FRIENDLY_FIRE"}
              and re.match(r"r3\.a\d+\.p\d+\.t\d+$",r["key"])]
    mine_native = [r for r in events(rows, "DAMAGE_APPLIED") if r["key"].startswith(f"r3.a{m['id']}.p1.t")]
    return [{k:v for k,v in r.items() if k!="client"} for r in shared], {
        "contact_on_expiry_targets":3, "timeout_targets":1, "vortex_pulse_targets":counts,
        "orphan_damage_receipts":orphan_hits, "choice_pause_control_ticks":int(freeze["control"]),
        "temporary_seat_departure_checked":owners < 4,
        "mark":{"owner":int(m["source"]), "instance":int(m["id"]), "cast_tick":int(m["tick"]),
                "contact_and_expiry_tick":int(m["expires"]), "trigger_cm":float(m["trigger"]),
                "blast_cm":float(m["radius"]), "damage":float(m["damage"]),
                "native_hp":[{"actor":int(r["target"]), "relation":r["relation"],
                              "before":float(r["before"]), "after":float(r["actual"])} for r in mine_native]},
        "vortex":{"owner":int(v["source"]), "instance":int(v["id"]), "cast_tick":start,
                  "pulse_ticks":[start+10, start+20, start+30], "radius_cm":float(v["radius"]),
                  "damage_per_pulse":float(v["damage"]), "center_cm":[float(v["x"]),float(v["y"])]},
        "after_owner_death":{"tick":int(death["tick"]), "enemy":int(enemy),
                             "native_hp_loss":float(orphans["loss"]), "overlapping_vortices":[int(first["id"]),int(second["id"])]},
    }


def verify(paths):
    owners = len(paths)
    require(1 <= owners <= 4, "Expected one native log per player")
    clients = [load(p) for p in paths]
    seats = {str(i) for i in range(1, owners+1)}
    require({r[0]["client"] for r in clients} == seats and len({r[0]["run"] for r in clients}) == 1,
            "Client logs are not distinct members of the same run")
    tokens = None
    baseline = None
    sessions = set()
    for rows in clients:
        ready = one(rows, "READY", round=3)
        sessions.add(ready["session"])
        require(ready["roster"] == ",".join(sorted(seats)), "Incorrect roster at restart")
        seen = {seat:one(rows, "PEER", round=1, source=seat)["token"] for seat in seats}
        require(len(set(seen.values())) == owners and (tokens is None or tokens == seen), "Peer tokens do not match")
        tokens = seen
        shared, summary = verify_rows(rows, owners)
        require(baseline is None or shared == baseline, "Clients disagree on area clocks, geometry or HP")
        baseline = shared
    require(len(sessions) == 1, "Different native engine sessions")
    return {"passed":True, "run":clients[0][0]["run"], "round":3, "owners":owners,
            "session":sessions.pop(), "matching_records":len(baseline), **summary}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path, nargs="+", help="One log directory per run, or a single-client log")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    reports = [verify(sorted(p.glob("*.log")) if p.is_dir() else [p]) for p in args.logs]
    require(len({r["run"] for r in reports}) == len(reports), "Duplicate run")
    output = json.dumps(reports[0] if len(reports) == 1 else {"passed":True, "runs":reports}, indent=2, ensure_ascii=False)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(output+"\n", encoding="utf-8")
    print(output)

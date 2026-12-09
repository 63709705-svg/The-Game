"""Verify a single native Y3 run using the combat log and the shared XP ledger."""
import argparse
from collections import Counter
import json
from math import hypot
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(path):
    rows = []
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        require("[error]" not in line.lower(), line)
        if "[MIFA]" in line:
            words = line.split("[MIFA]", 1)[1].split()
            rows.append(dict(w.split("=", 1) for w in words if "=" in w))

    def events(name, round_id=None):
        return [r for r in rows if r["event"] == name and (round_id is None or r["round"] == round_id)]

    require({r["client"] for r in rows} == {"1"} and len({r["run"] for r in rows}) == 1, "Unmixed single-client log required")
    require(events("READY") and all(r["roster"] == "1" and r["players"] == "1" for r in events("READY")), "Native seat mismatch")
    end, = events("GROWTH_END")
    cases = events("GROWTH_CASE")
    require(end["failures"] == "0" and len(cases) == int(end["cases"]) and all(r["pass"] == "1" for r in cases), "Failed runtime checks")
    phases = {r["name"]: r["round"] for r in events("GROWTH_PHASE")}
    solo, fixture, opening = (phases[key] for key in ("solo_combat", "four_seat_fixture", "normal_opening"))
    deaths = Counter((r["round"], r["target"]) for r in events("UNIT_DIED") if r["team"] == "enemy")
    drops = events("XP_ORB_DROP")
    require(deaths == Counter((r["round"], r["source"]) for r in drops), "Drops do not correspond one-to-one with monster deaths")
    ids = {r["id"]: r for r in drops}
    require(len(ids) == len(drops), "Drop IDs reused across rounds")
    for d in drops:
        radius = hypot(float(d["x"])-float(d["death_x"]), float(d["y"])-float(d["death_y"]))
        require(radius <= 96.1, f"Drop beyond death radius: {d}")
    pickups = events("XP_PICKUP")
    credited = events("XP_TEAM")
    require(all(r["id"] in ids for r in pickups) and len({r["id"] for r in pickups}) == len(pickups), "Duplicate/unknown pickup")
    require([r["id"] for r in pickups] == [r["id"] for r in credited], "XP without a pickup or missing pickup credit")
    balances = {}
    for r in credited:
        total = balances.get(r["round"], 0) + int(ids[r["id"]]["amount"])
        level, xp, threshold = 1, total, 10
        while xp >= threshold:
            xp -= threshold
            threshold += 5
            level += 1
        require((int(r["level"]),int(r["xp"]),int(r["total"]),int(r["threshold"])) == (level,xp,total,threshold), "Team ledger imbalance")
        balances[r["round"]] = total
    require([r["kind"] for r in events("XP_ORB_DROP",solo)] == ["EN_001","EN_005"] and
            [r["amount"] for r in events("XP_ORB_DROP",solo)] == ["4","6"], "Both real monster rewards are required")
    require(all(r["kind"] == "spell" and r["source"] == "1" for r in events("UNIT_DIED",solo)) and
            len(events("DAMAGE_APPLIED",solo)) >= 6 and events("CAST_COMMITTED",solo), "Solo kills bypassed normal player combat")
    for d, p in zip(events("XP_ORB_DROP",solo), events("XP_PICKUP",solo), strict=True):
        require(d["id"] == p["id"] and int(p["tick"])-int(d["tick"]) > 24 and
                any(int(d["tick"]) < int(r["tick"]) < int(p["tick"]) and r["source"] == "injected" and r["mask"] == "1"
                    for r in events("INPUT",solo)), "Missing walk between distant kill and pickup")
    require(balances[solo] == 10 and [(r["level"],r["xp"]) for r in events("XP_TEAM", solo)] == [("1","4"),("2","0")], "Solo level-up mismatch")
    rewards = events("XP_REWARD_QUEUED",fixture)
    require(all([r["level"] for r in rewards if r["player"] == str(p)] == ["2","3"] for p in range(1,5)), "Four independent level queues missing")
    contested = [r for r in events("XP_PICKUP",fixture) if r["count"] == "4"]
    require(len(contested) == 5 and len({r["tick"] for r in contested}) == 1 and
            all(r["contenders"] == "1,2,3,4" and r["player"] == "1" for r in contested), "Four-seat same-tick overlap not verified")
    require(events("ENEMY_SPAWN",opening) and events("CAST_COMMITTED",opening) and events("XP_PICKUP",opening)
            and events("XP_LEVEL",opening) and balances.get(opening,0) >= 10, "Natural encounter did not level up")
    required = {"outside_radius","just_outside_radius","square_corner_excluded","inclusive_edge","nearest_seat_wins",
                "wall_and_rock_drops_reachable","hud_drop","hud_progress","hud_level","hud_reset","four_reward_queues",
                "left_queue_cleared","left_cannot_pick","ghost_can_pick","clean_restart","normal_director_to_level","two_level_burst"}
    require(required <= {r["name"] for r in cases}, "Missing required coverage")
    # Logs predating the 240 cm tuning used the original 160 cm fixture.
    configured = {int(r.get("pickup_radius", 160)) for r in events("XP_RESET")}
    require(len(configured) == 1, "Pickup radius changed during the run")
    radius, = configured
    observed = {r["name"]: float(r["distance"]) for r in cases if "distance" in r}
    require(abs(observed["inclusive_edge"] - radius) < .0002 and
            abs(observed["just_outside_radius"] - radius - .001) < .0002 and
            observed["square_corner_excluded"] > radius and observed["outside_radius"] > radius,
            "Boundary fixtures did not reach the intended world distances")
    return {"run": end["run"], "native_players": 1, "cases_passed": len(cases), "passed": True,
            "pickup_radius_cm": radius, "boundary_distances_cm": observed,
            "solo_walkthrough": [{"enemy": d["kind"], "shard_xp": int(d["amount"]), "level": int(s["level"]),
                                  "xp": int(s["xp"]), "next_threshold": int(s["threshold"])}
                                 for d,s in zip(events("XP_ORB_DROP",solo),events("XP_TEAM",solo),strict=True)],
            "natural_encounter": {"kills": len(events("UNIT_DIED",opening)), "pickups": len(events("XP_PICKUP",opening)),
                                  "reached_level": int(events("XP_TEAM",opening)[-1]["level"])},
            "four_seat_fixture": {"native_players": 1, "additional_local_actors": 3, "contested_drops": len(contested),
                                  "credited_once_per_drop": True, "reward_levels_per_seat": [2,3]},
            "checked_cases": [r["name"] for r in cases]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = json.dumps(verify(args.log), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(report + "\n", encoding="utf-8")
    print(report)

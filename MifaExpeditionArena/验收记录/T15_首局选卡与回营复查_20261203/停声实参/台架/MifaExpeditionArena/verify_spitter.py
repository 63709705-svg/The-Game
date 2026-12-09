"""Reconstruct the warning, projectile and target-switch tests from one original Y3 log."""
import argparse
from collections import defaultdict
import json
from math import hypot
from pathlib import Path
from statistics import median


def require(condition, message):
    if not condition:
        raise ValueError(message)


def visible_ray(image, flight, projection):
    from PIL import Image
    def pixels(file):
        with Image.open(file) as picture:
            rgb=picture.convert("RGB")
            w,h=rgb.size
            # Inspect the central viewport for the configured solid orange core.
            inner=rgb.crop((w//8,h//8,7*w//8,7*h//8))
            colors=inner.get_flattened_data() if hasattr(inner,"get_flattened_data") else inner.getdata()
            points=[(w//8+i%inner.width,h//8+i//inner.width) for i,(r,g,b) in enumerate(colors)
                    if abs(r-254)<=4 and abs(g-157)<=4 and abs(b-38)<=4]
            return w,h,points
    w,h,points=pixels(image)
    fw,fh,after=pixels(flight)
    require(w==fw and h==fh and len(points)>400 and len(after)<len(points)*0.05,
            "Warning must be visible during aim and disappear at fire")
    ax,ay=float(projection["start_x"])*w,float(projection["start_y"])*h
    bx,by=float(projection["target_x"])*w,float(projection["target_y"])*h
    vx,vy=bx-ax,by-ay
    distance=hypot(vx,vy)
    normal_errors=[abs((x-ax)*vy-(y-ay)*vx)/distance for x,y in points]
    along=sorted(((x-ax)*vx+(y-ay)*vy)/distance for x,y in points)
    start,finish=along[len(along)//100],along[-len(along)//100]
    require(median(normal_errors)<9 and start<distance*0.4 and finish>distance*1.5,
            "Rendered warning misses the diagonal firing path or ends before the player")
    return {"visible_pixels":len(points),"after_fire_pixels":len(after),
            "median_distance_from_projected_ray_px":round(median(normal_errors),2),"image_size":[w,h]}


def verify(log, images=None):
    events = []
    for line in log.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        if "[MIFA]" in line:
            tokens = line.split("[MIFA]", 1)[1].split()
            events.append(dict(word.split("=", 1) for word in tokens if "=" in word))
        require("[error]" not in line.lower(), line)
    require(events and {e["client"] for e in events} == {"1"} and len({e["run"] for e in events}) == 1,
            "Expected an unmixed single-client log")
    grouped = defaultdict(list)
    for row in events:
        grouped[row["event"]].append(row)
    phases = {e["round"]: e["name"] for e in grouped["SPITTER_PHASE"]}
    require(grouped["READY"] and all(e["roster"] == "1" and e["players"] == "1" for e in grouped["READY"]),
            "Unexpected native player roster")
    cases = {e["name"]: e for e in grouped["SPITTER_CASE"]}
    expected = set("""
    approaches_to_range stops_to_aim standing_hit_once holds_direction_on_dodge sidestep_avoids_damage
    no_firing_from_cover rock_stops_live_projectile boundary_stops_live_projectile caster_death_cancels_warning
    committed_shot_after_caster_death round_clears_old_shot both_choose_live_nearest both_reselect_after_death
    lost_lock_cancelled living_ghost_excluded both_reselect_after_leave no_targets_idle reacquire_on_return
    normal_mixed_encounter shot_passes_through_ghost diagonal_aim_and_hit
    """.split())
    require(expected <= cases.keys(), f"Missing cases: {sorted(expected-cases.keys())}")
    require(all(e["pass"] == "1" for e in cases.values()), "Engine reported a failed case")
    require(len(grouped["SPITTER_END"]) == 1 and not grouped["SPITTER_ERROR"], "Unfinished or failed suite")
    end = grouped["SPITTER_END"][0]
    require(end["failures"] == "0" and int(end["cases"]) == len(cases), "Case total mismatch")

    def rows(name, phase):
        return [e for e in grouped[name] if phases.get(e["round"]) == phase]

    outcomes = {}
    for phase, reason in (("standing","hit"), ("diagonal","hit"), ("sidestep","timeout"), ("rock_impact","rock"),
                         ("wall_impact","wall"), ("in_flight","hit")):
        warning = rows("SPIT_WARN",phase)[0]
        def matched(name):
            return [e for e in rows(name,phase) if e["key"] == warning["key"]]
        fire, = matched("SPIT_FIRE")
        stop, = matched("SPIT_END")
        hp = matched("DAMAGE_APPLIED")
        require(int(fire["tick"])-int(warning["tick"]) == 20 and fire["source"] == warning["source"] and
                fire["target"] == warning["target"], f"Warning timing or target changed in {phase}")
        dx, dy = float(fire["dx"]), float(fire["dy"])
        require(abs(hypot(dx,dy)-1)<0.005 and warning["dx"] == fire["dx"] and warning["dy"] == fire["dy"],
                f"Firing direction changed in {phase}")
        along_x, along_y = float(stop["x"])-float(fire["x"]), float(stop["y"])-float(fire["y"])
        require(abs(along_x*dy-along_y*dx) < 1 and along_x*dx+along_y*dy >= 0 and
                stop["reason"] == reason and int(stop["tick"]) > int(fire["tick"]), f"Wrong ray endpoint in {phase}")
        if reason == "hit":
            require(len(hp) == 1 and float(hp[0]["before"]) == 100 and float(hp[0]["actual"]) == 92,
                    f"Expected one damage application in {phase}")
        else:
            require(not hp, f"Missed or blocked shot caused damage in {phase}")
        outcomes[phase] = {"end_reason": reason, "warning_ticks": int(fire["tick"])-int(warning["tick"]),
                           "flight_ticks": int(stop["tick"])-int(fire["tick"]), "damage_events": len(hp)}
    require(any(e["source"] == "injected" and e["mask"] != "0" for e in rows("INPUT","sidestep")),
            "Missing movement input for the dodge")
    require(not rows("SPIT_FIRE","caster_dies") and rows("SPIT_WARN_CANCEL","caster_dies"),
            "Dead caster completed windup")
    require(any(e["reason"] == "reset" for e in rows("SPIT_END","before_restart")), "Uncollected projectile on reset")
    require(not rows("DAMAGE_APPLIED","after_restart"), "Old damage leaked into next round")
    fire = rows("SPIT_FIRE","ghost_in_flight")[0]
    impact = next(e for e in rows("SPIT_END","ghost_in_flight") if e["key"] == fire["key"])
    require(fire["target"] == "1" and impact["hit"] == "2" and
            [e["target"] for e in rows("DAMAGE_APPLIED","ghost_in_flight")] == ["2"], "Ghost absorbed the shot")
    for enemy in ("EN_001","EN_005"):
        sequence = [int(e["player"]) for e in rows("ENEMY_TARGET","retarget") if e["kind"] == enemy]
        require(sequence == [1,2,1,0,1],
                f"Target history incomplete for {enemy}: {sequence}")
    opened = [e["kind"] for e in rows("ENEMY_SPAWN","normal_opening")]
    require(opened[:3] == ["EN_001","EN_001","EN_005"] and rows("SPIT_FIRE","normal_opening") and
            rows("CAST_COMMITTED","normal_opening"), "Missing natural combat")
    result = {"run": events[0]["run"], "players": 1, "cases": len(cases), "passed": True,
            "lateral_cm": float(cases["sidestep_avoids_damage"]["lateral"]), "projectile_checks": outcomes,
            "target_switch_scope": "P1 plus a native test unit in seat 2; leave handled by the regular seat handler",
            "completed_cases": sorted(cases)}
    if images:
        result["diagonal_visual_check"] = visible_ray(*images,rows("SPIT_SCREEN_RAY","diagonal")[0])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--images", type=Path, nargs=2, metavar=("DIAGONAL_WARNING","DIAGONAL_FLIGHT"))
    args = parser.parse_args()
    report = json.dumps(verify(args.log,args.images), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(report+"\n", encoding="utf-8")
    print(report)

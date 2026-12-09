"""Recalculate RL_019 from normal chest clicks, distinct enemy HP, local HUDs and synchronized W movement."""
import argparse
import json
from math import hypot
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_relic_chests import native_pick
from verify_relic_catalog import catalog


COMMON = [("zero", 0, 0), ("lamp", 0, 20), ("zero_again", 0, 0)]
SOLO = [
    ("one", 1, 0), ("middle", 51, 0), ("high", 51, 20), ("fallen", 51, 0),
    ("one_again", 1, 0), ("zero_final", 0, 0), ("stop400", 400, 0), ("recovered", 0, 0),
]
SHARED = set("""READY PEER ROLE_SELECT ARMOR_CATALOG ARMOR_SETUP ARMOR_CHEST_SEED CHEST_SPAWN CHEST_END
RELIC_POOL CHOICE_APPLIED CHOICE_INPUT_SYNC RELIC_ACQUIRED ARMOR_STATE ARMOR_EDGE ARMOR_WALK
INPUT CAST_COMMITTED HIT_RESOLVED DAMAGE_APPLIED ARMOR_STRIKE ARMOR_FIXTURE ENEMY_CREATED""".split())


def near(actual, expected, tolerance, label):
    require(abs(float(actual) - float(expected)) <= tolerance, f"{label}: got {actual}, expected {expected} +/- {tolerance}")


def claims(rows, seat, size):
    eligible = catalog(rows, "ARMOR_CATALOG", 7, size)
    choices = (["RL_019", "RL_005"] if size == 1 else ["RL_019" if seat == 1 else "RL_014"])
    require(len(events(rows, "CHEST_SPAWN")) == len(choices) and
            len(events(rows, "RELIC_ACQUIRED")) == len(choices)*size, "Unexpected number of actual chests or relic grants")
    result = []
    for index, target in enumerate(choices, 1):
        chest = f"ob014_{index}"
        box = one(rows, "CHEST_SPAWN", id=chest, source="natural", object="OB_014")
        seed = one(rows, "ARMOR_CHEST_SEED", chest=chest)
        opened = one(rows, "CHEST_END", id=chest, source="natural", outcome="opened", opener=1)
        pool = one(rows, "RELIC_POOL", player=seat, chest=chest, source="natural", seats=size)
        p = one(rows, "ARMOR_PANEL", seat=seat, chest=chest, reward=pool["reward"], choices=pool["options"], target=target)
        selected = native_pick(rows, seat, pool["reward"])
        award = one(rows, "RELIC_ACQUIRED", player=seat, chest=chest, reward=pool["reward"], option=target, origin="choice")
        require(set(pool["pool"].split(",")) == eligible and target in pool["options"].split(",") and selected["option"] == target,
                f"Wrong natural catalog or native recipient for {chest}")
        ordered(box, seed, opened, pool, p, selected, award)
        require(int(seed["seed"]) > 0, "Missing true Y3 seed")
        eligible.remove(target)
        result.append({"chest": chest, "option": target, "seed": int(seed["seed"]), "options": pool["options"]})
    return result


def samples(rows, seat, size, stages):
    one(rows, "ARMOR_SETUP", seat=seat, starter="SP_018", orb="SP_003", guard="AU_044")
    one(rows, "ROLE_SELECT", player=seat, role="CH_002", starter="SP_018", accepted=1)
    require([r["stage"] for r in events(rows, "ARMOR_STRIKE", seat=seat)] == [s for s, _, _ in stages],
            "Missing/reordered native strikes")
    inputs = events(rows, "INPUT", player=seat, source="injected")
    require(len(inputs) == len(stages)*2, "Each one-second measurement needs one synchronized press and release")
    require(len(events(rows, "ARMOR_HUD")) == len(stages), "Local damage HUD is missing or leaking across clients")
    result = {}
    for i, (stage, permanent, guard) in enumerate(stages):
        armor = permanent + guard
        effective = armor if seat == 1 else 0
        expected_speed = 200 * max(0, 1-.0025*effective)
        expected_orb, expected_hud = 10*(1+.01*effective), 51*(1+.01*effective)
        state = one(rows, "ARMOR_STATE", stage=stage, seat=seat, held=int(seat==1),
                    permanent=permanent, guard=guard, armor=armor)
        require((float(state["nearest"]) <= float(state["radius"])) == bool(guard), "Lamp cover distance disagrees with armor")
        a = one(rows, "ARMOR_STRIKE", stage=stage, seat=seat, target=state["target"])
        key = dict(key=a["key"], source=seat, target=state["target"], spell="SP_003")
        spawned = one(rows, "ENEMY_CREATED", target=state["target"], kind="EN_001")
        cast = one(rows, "CAST_COMMITTED", **key)
        hit = one(rows, "HIT_RESOLVED", relation="enemy", source_alive=1, **key)
        damage = one(rows, "DAMAGE_APPLIED", relation="enemy", hits=1, **key)
        hud = one(rows, "ARMOR_HUD", seat=seat, stage=stage)
        require("炽灯域" in hud["title"], "HUD shows another spell")
        ordered(spawned, state, cast, hit, damage, a, hud)
        native_loss = float(a["before"])-float(a["after"])
        for actual, tolerance, label in [
            (cast["damage"], .001, "snapshot"), (damage["amount"], .011, "damage event"),
            (native_loss, .015, "actual HP loss"), (hud["damage"], .006, "primary spell HUD"),
        ]:
            near(actual, expected_hud if label=="primary spell HUD" else expected_orb, tolerance, f"{stage} {label}")
        near(a["before"], spawned["hp"], .012, "initial target HP")
        near(a["before"], damage["before"], .012, "HP before")
        near(a["after"], damage["actual"], .012, "native HP after")
        near(hit.get("armor_edge", 0), effective, 0, "projectile armor snapshot")
        if seat == 1:
            last = [r for r in events(rows, "ARMOR_EDGE", player=seat, active=1) if r["_index"] < cast["_index"]][-1]
            near(last["armor"], armor, 0, "effect armor")
            near(last["lamp_guard"], guard, 0, "lamp armor in effect")
            near(last["damage_pct"], effective, .001, "damage percentage")
            near(last["move_pct"], max(-100, -.25*effective), .001, "speed percentage")
        else:
            require(not events(rows, "ARMOR_EDGE", player=seat, active=1), "Unentitled teammate received the modifier")

        down, up = inputs[2*i:2*i+2]
        edge = one(rows, "ARMOR_KEY_EDGE", stage=stage, seat=seat, down=1, key="W")
        release = one(rows, "ARMOR_KEY_EDGE", stage=stage, seat=seat, down=0, key="W")
        w = one(rows, "ARMOR_WALK", seat=seat, stage=stage, ticks=20)
        ordered(hud, edge, down, w, release, up)
        require((down["mask"], down["dx"], down["dy"], up["mask"]) == ("1", "0", "1", "0")
                and int(up["seq"]) > int(down["seq"]) and int(down["tick"]) < int(w["from"])
                and int(w["tick"]) == int(w["from"])+20 <= int(up["tick"]), "Incorrect synchronized one-second interval")
        near(w["road"], 0, .001, "road bonus")
        near(w["speed"], expected_speed, .02, "native speed")
        dx, dy = float(w["x2"])-float(w["x1"]), float(w["y2"])-float(w["y1"])
        distance = hypot(dx,dy)
        near(dx, expected_speed, .22, f"{stage} forward displacement")
        near(dy, 0, .10, "cross-lane displacement")
        near(w["cm"], distance, .001, "distance from native coordinates")
        result[stage] = dict(armor=armor, lamp_armor=guard, target=int(a["target"]), health_before=float(a["before"]),
                             health_after=float(a["after"]), damage=round(native_loss, 5), hud_damage=float(hud["damage"]),
                             speed=float(w["speed"]), distance_20_ticks_cm=round(distance, 5),
                             xy_start=[float(w["x1"]),float(w["y1"])], xy_end=[float(w["x2"]),float(w["y2"])])
    if size == 1:
        for high, low in (("zero_again", "one"), ("zero_final", "one_again")):
            near(result[high]["distance_20_ticks_cm"]-result[low]["distance_20_ticks_cm"], .5, .16, "one-point 20-tick difference")
        fixture = [(r["action"], r["option"], int(r["delta"])) for r in events(rows, "ARMOR_FIXTURE")]
        require(fixture == [("apply","UG_003",50),("rollback","UG_003",-50),("rollback","RL_005",-1),
                            ("apply","UG_003",400),("rollback","UG_003",-400)], "Missing explicit build reversals")
    return result


def verify(folder, suite):
    folder = Path(folder)
    size = {"armorsolo":1, "armorpair":2}[suite]
    stages = COMMON + (SOLO if size==1 else [])
    logs = sorted(folder.glob("lua_player??_*.log"))
    require(len(logs) == size, "Wrong number of independent Y3 logs")
    owners, prior = {}, None
    for seat, path in enumerate(logs, 1):
        prefix = suite.upper()
        rows = load(path, prefix)
        require(rows[0]["run"]==folder.name and rows[0]["client"]==str(seat) and not events(rows,"CHEST_FIXTURE_POOL"),
                "Wrong room, viewer or catalog")
        one(rows,"READY",players=size,roster="1" if size==1 else "1,2")
        for p in range(1,size+1):
            one(rows,"PEER",source=p)
        end = one(rows, prefix+"_END", owners=size, failures=0)
        cases = events(rows, prefix+"_CASE")
        require(len(cases)==int(end["cases"]) and all(r["pass"]=="1" for r in cases), "Incomplete native checks")
        owners[seat] = {"ordinary_chest_claims":claims(rows,seat,size), "stages":samples(rows,seat,size,stages)}
        sync = [{k:v for k,v in r.items() if k not in {"_index","client"}} for r in rows
                if r["event"] in SHARED|{prefix+"_CASE",prefix+"_END"}]
        require(prior is None or prior==sync, "Different authoritative state on the two clients")
        prior=sync
    if size==2:
        for stage, _, _ in stages:
            a, b = (owners[i]["stages"][stage] for i in (1,2))
            require(a["target"] != b["target"] and a["armor"] == b["armor"], "Two owners did not test equal armor on distinct enemies")
    return {"passed":True,"suite":suite,"room":folder.name,"cases_per_seat":len(cases),
            "authoritative_events":len(prior),"owners":owners}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("armorsolo","armorpair"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path)
    args=parser.parse_args()
    output=json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2)
    if args.out:
        args.out.write_text(output+"\n",encoding="utf-8")
    print(output)

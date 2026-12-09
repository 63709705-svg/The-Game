"""Recompute orb targeting, damage and projectile ancestry from one native CheckBuild room."""
import argparse
import hashlib
import json
import re
import sys
from math import hypot, isclose
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_choices import events, one, require


def read(path):
    rows = []
    for index, line in enumerate(Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines()):
        if "[MIFA] " in line:
            row = dict(re.findall(r"(\w+)=([^\s]+)", line.split("[MIFA] ", 1)[1]))
            row["_index"] = index
            rows.append(row)
    require(rows and len({r["run"] for r in rows}) == len({r["client"] for r in rows}) == 1, "Mixed or empty native log")
    return rows


def before(*rows):
    require(all(a["_index"] < b["_index"] for a, b in zip(rows, rows[1:])), "Out-of-order orb evidence")


def close(left, right):
    return isclose(float(left), float(right), abs_tol=.01, rel_tol=0)


def inspect(rows, seats):
    rows = [r for r in rows if r["round"] == "2"]
    end = events(rows, "ORB_CHECK_END")
    if end:
        end = one(rows, "ORB_CHECK_END", source=1, seats=seats, pending=0)
    else:
        final_case = "split_orphans_keep_source" if seats > 1 else "split_invalid_target_no_children"
        end = one([r for r in rows if r.get("name") == final_case], "BUILD_CASE")
    rows = [r for r in rows if r["_index"] <= end["_index"]]
    casts = events(rows, "CAST_COMMITTED")
    by_id = {r["cast"]: r for r in casts}
    require(len(by_id) == len(casts) and all(c["spell"] == "SP_003" and c["key"] == "r2.s"+c["cast"]
            and c["source"] == "1" and int(c["expires"]) - int(c["tick"]) == 60 for c in casts), "Invalid cast identities")
    audited = set()

    def case(name):
        return one([r for r in rows if r.get("name") == name], "BUILD_CASE")

    def hit(c, target=None, relation="enemy", alive=1):
        target = c["target"] if target is None else target
        common = dict(source=c["source"], target=target, cast=c["cast"], aim=c["target"], relation=relation)
        contact = one(rows, "SPELL_CONTACT", **common)
        resolved = one(rows, "HIT_RESOLVED", key=c["key"], source_alive=alive, spell="SP_003", **common)
        hp = one(rows, "DAMAGE_APPLIED", key=c["key"], kind="spell", spell="SP_003", **common)
        before(c, contact, resolved, hp)
        require(int(c["tick"]) < int(hp["tick"]) and contact["tick"] == resolved["tick"] == hp["tick"]
                and not events(rows, "SHOT_CANCEL", key=c["key"]), "Invalid contact tick or cancelled hit")
        damage = float(c["damage"]) * (.1 if relation == "ally" else 1)
        require(close(hp["after"], hp["actual"]) and close(float(hp["before"])-float(hp["actual"]), damage)
                and close(hp["amount"], damage), "Native health did not change by the projectile's damage")
        audited.add(c["cast"])
        return hp

    def cancelled(c, reason):
        cancel = one(rows, "SHOT_CANCEL", key=c["key"], cast=c["cast"], reason=reason)
        before(c, cancel)
        require(not events(rows, "DAMAGE_APPLIED", key=c["key"]) and not events(rows, "SPELL_CONTACT", cast=c["cast"]),
                "Cancelled projectile also hit")
        if reason == "expired":
            require(cancel["tick"] == c["expires"], "Projectile did not expire on its lifetime tick")
        audited.add(c["cast"])
        return cancel

    def family(c, cause, terminal):
        split = one(rows, "ORB_SPLIT", parent=c["cast"], source=1, generation=0, reason=cause, count=2)
        before(terminal, split)
        kids = events(rows, "CAST_COMMITTED", parent=c["cast"])
        require(c["generation"] == "0" and c["parent"] == "0" and len(kids) == 2 and terminal["tick"] == split["tick"],
                "Split did not produce two direct children at termination")
        for child in kids:
            before(split, child)
            require(child["generation"] == "1" and child["shot"] == "0" and child["tick"] == split["tick"]
                    and child["burst"] == c["burst"] and child["fx"] == c["fx"] and child["source"] == c["source"]
                    and close(child["x"], split["x"]) and close(child["y"], split["y"])
                    and all(close(child[key], float(c[key])*mult) for key,mult in (("damage",.5),("radius",.75),("scale",.75)))
                    and not events(rows, "ORB_SPLIT", parent=child["cast"])
                    and not events(rows, "CAST_COMMITTED", parent=child["cast"]), "Child ancestry, snapshot or generation is wrong")
        return kids

    hunts = {}
    for stage, name in (("current","hunt_highest_current_hp"),("tie","hunt_tie_stable_id")):
        c = by_id[case(name)["cast"]]
        snapshots = events(rows, "ORB_CANDIDATE", stage=stage)
        require(len({r["actor"] for r in snapshots}) == len(snapshots) == 4, "Incomplete native hunt candidate snapshots")
        def distance(s):
            return hypot(float(s["x"])-float(c["x"]), float(s["y"])-float(c["y"]))
        eligible = []
        for s in snapshots:
            before(s, c)
            created = one(rows, "ENEMY_CREATED", target=s["actor"])
            before(created, s)
            require(int(s["tick"]) == int(c["tick"]) and close(s["max_hp"], created["hp"]), "Stale native HP or stats snapshot")
            if s["alive"] == "1" and s["immune"] == "0" and distance(s) <= float(s["range"]):
                eligible.append(s)
        require(len(eligible) == 2 and any(s["immune"] == "1" and distance(s) <= float(s["range"]) for s in snapshots)
                and any(s["immune"] == "0" and distance(s) > float(s["range"]) for s in snapshots), "Missing independent exclusions")
        best, other = sorted(eligible, key=lambda s: (-float(s["hp"]), int(s["actor"])))
        require(c["generation"] == "0" and c["target"] == best["actor"] and distance(best) > distance(other)
                and close(hit(c)["before"], best["hp"]), "Wrong native target or pre-hit HP")
        if stage == "current":
            require(float(best["hp"]) > float(other["hp"]) and float(best["max_hp"]) < float(other["max_hp"]),
                    "Fixture did not distinguish maximum and current health")
        else:
            require(close(best["hp"],other["hp"]) and int(best["actor"]) < int(other["actor"]), "No genuine equal-HP stable-ID tie")
        hunts[stage] = {"target": int(best["actor"]), "current_hp": float(best["hp"]), "other": int(other["actor"])}

    ordinary = by_id[case("split_contact_two_children")["parent"]]
    kids = family(ordinary, "hit", hit(ordinary))
    require(len({r["target"] for r in [ordinary,*kids]}) == 3, "Split re-hit the original or duplicated child targets")
    for child in kids:
        hit(child)
    expired = by_id[case("split_expiry_two_children")["parent"]]
    fallback = family(expired, "expired", cancelled(expired, "expired"))
    require(all(c["target"] == "0" for c in fallback)
            and float(fallback[0]["ty"]) < float(fallback[0]["y"]) < float(fallback[1]["ty"])
            and all(float(c["tx"]) > float(c["x"]) for c in fallback), "Untargeted children did not fan forward")
    for child in fallback:
        cancelled(child, "expired")
    invalid = by_id[case("split_invalid_target_no_children")["cast"]]
    removed = one(rows, "ACTOR_REMOVED", target=invalid["target"], reason="orb_fixture")
    before(invalid, removed, cancelled(invalid, "target_dead"))
    orphan = None
    if seats > 1:
        shield = case("split_friendly_no_children")
        c = by_id[shield["cast"]]
        hp = hit(c, shield["ally"], "ally")
        friendly = one(rows, "FRIENDLY_FIRE", key=c["key"], procs=0, target=shield["ally"])
        require(c["target"] != hp["target"] and close(friendly["ratio"],.1) and close(friendly["amount"],hp["amount"]),
                "Friendly impact did not intercept the enemy-directed parent")
        before(hp, friendly)
        orphan = by_id[case("split_orphans_keep_source")["parent"]]
        death = one(rows, "UNIT_DIED", target=orphan["source"], team="hero")
        queued = one(rows, "BURST_QUEUED", source=1, burst=orphan["burst"])
        revoked = one(rows, "BURST_CANCEL", source=1, burst=orphan["burst"], reason="source_dead")
        orphan_hit = hit(orphan, alive=0)
        before(orphan, queued, revoked, death, orphan_hit)
        require(not events(rows, "CAST_COMMITTED", generation=0, burst=orphan["burst"], shot=2), "New cast after owner's death")
        heirs = family(orphan, "hit", orphan_hit)
        for child in heirs:
            hit(child, alive=0)
        require(len({c["target"] for c in [orphan,*heirs]}) == 3, "Orphan children did not hit separate enemies")
    parents = {ordinary["cast"], expired["cast"]}
    if orphan:
        parents.add(orphan["cast"])
    require(audited == set(by_id) and {r["parent"] for r in events(rows,"ORB_SPLIT")} == parents
            and len(events(rows,"ORB_SPLIT")) == len(parents), "Unexpected cast, recursive split or unaudited projectile")
    names = {"ORB_CANDIDATE","CAST_COMMITTED","ORB_SPLIT","SPELL_CONTACT","HIT_RESOLVED","DAMAGE_APPLIED",
             "FRIENDLY_FIRE","BURST_QUEUED","BURST_CANCEL","SHOT_CANCEL","ENEMY_CREATED","ACTOR_REMOVED","UNIT_DIED"}
    stream = [{k:v for k,v in r.items() if k not in {"client","_index"}} for r in rows if r["event"] in names]
    return {"hunts": hunts, "projectiles": len(casts), "families": sorted(map(int,parents)), "invalid_cast": int(invalid["cast"]),
            "posthumous_parent": int(orphan["cast"]) if orphan else None, "shared_events": len(stream)}, stream


def verify_paths(paths):
    logs = [read(path) for path in paths]
    seats = [str(i) for i in range(1, len(logs)+1)]
    require(1 <= len(logs) <= 4 and {rs[0]["client"] for rs in logs} == set(seats), "Expected an independent log for each native seat")
    require(len({rs[0]["run"] for rs in logs}) == 1, "Logs are from different runs")
    baseline = witnesses = None
    for rows in logs:
        ready = one(rows, "READY", round=1, roster=",".join(seats), players=len(logs))
        peers = {p["source"]: p["token"] for p in events(rows, "PEER", round=1)}
        require(set(peers) == set(seats) and all(re.fullmatch(rf"{ready['session']}-1-{key}-\d+", val) for key,val in peers.items())
                and (witnesses is None or witnesses == peers), "Different native sessions or missing peers")
        result, stream = inspect(rows,len(logs))
        require(baseline is None or baseline == stream, "Native orb evidence differs across clients")
        baseline, witnesses = stream, peers
    digest = hashlib.sha256(json.dumps(baseline,sort_keys=True).encode()).hexdigest()
    return {"run": logs[0][0]["run"], "session": ready["session"], "players": len(logs), **result, "sha256": digest}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path, nargs="+", help="Independent client logs or one run directory")
    parser.add_argument("--output", "--out", type=Path)
    args = parser.parse_args()
    paths = sorted(args.logs[0].glob("lua_player*.log")) if len(args.logs) == 1 and args.logs[0].is_dir() else args.logs
    report = json.dumps(verify_paths(paths), ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(report+"\n", encoding="utf-8")
    print(report)

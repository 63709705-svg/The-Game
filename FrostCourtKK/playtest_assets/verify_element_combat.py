"""Trace native spell snapshots into direct hits, split children, area pulses and attributed DOT kills."""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from verify_orb_mod import read
from verify_choices import events, one, require


def trace_native(rows):
    def group(name):
        return [r for r in rows if r["event"] == name]

    def case(name):
        return one([r for r in rows if r.get("name") == name], "ELEMENT_CASE")

    def ordered(*entries):
        require(all(a["_index"] < b["_index"] for a,b in zip(entries,entries[1:])), "Native spell event sequence is invalid")

    casts = {r["key"]:r for r in group("CAST_COMMITTED")}
    zones = {(r["round"],r["id"]):r for r in group("AREA_CAST")}
    require(len(casts) == len(group("CAST_COMMITTED")) and len(zones) == len(group("AREA_CAST")), "Duplicate cast identity")
    snapshots = ("instance","source","spell","element1","element2","recipe")
    splits = []
    for c in [*casts.values(),*zones.values()]:
        require(c["instance"] == f"r{c['round']}.p{c['source']}.{c['spell']}", "Owned spell changed identity")
        if c["element2"] != "none":
            require({c["element1"],c["element2"]} == {"EL_1","EL_4"} and c["recipe"] == "RX_04", "Invalid combined snapshot")
        else:
            require(c["recipe"] == "none" and c["element1"] in {"EL_1","EL_4","none"}, "Invalid first affinity")
        if "level" in c:
            threshold = 14 if c["element2"] != "none" else 7 if c["element1"] != "none" else 1
            require(threshold <= int(c["level"]) <= 14, "Cast affinity does not match its spell level")
        if c.get("generation") == "1":
            parent = casts[f"r{c['round']}.s{c['parent']}"]
            ordered(parent,c)
            require(parent["generation"] == "0" and all(c[k] == parent[k] for k in snapshots)
                    and c.get("level") == parent.get("level") and c["fx"] == parent["fx"]
                    and abs(float(c["damage"])*2-float(parent["damage"])) < .01,
                    "A split child changed parent snapshot or hit strength")
            splits.append(c["key"])
    applied = defaultdict(list)
    for r in rows:
        if r["event"] in {"ELEMENT_APPLY","ELEMENT_REFRESH"}:
            applied[(r["hit"],r["target"])].append(r)
    left = group("HERO_LEFT")
    damage = {r["key"]:r for r in group("DAMAGE_APPLIED")}
    require(len(damage) == len(group("DAMAGE_APPLIED")), "Duplicate native HP receipt")
    direct = Counter()
    used = set()
    for d in damage.values():
        if d["kind"] != "spell" or "relation" not in d:
            continue
        key,target = d["key"], d["target"]
        if key in casts:
            c = casts[key]
            contact = one(rows, "SPELL_CONTACT", round=c["round"], cast=c["cast"], target=target)
            ordered(c,contact,d)
        else:
            m = re.fullmatch(r"r(\d+)\.a(\d+)\.p(\d+)\.t(\d+)",key)
            require(m and target == m[4], "Direct area receipt carries the wrong target")
            c = zones[(m[1],m[2])]
            pulse = one(rows,"AREA_PULSE",round=m[1],id=m[2],pulse=m[3],spell=c["spell"])
            ordered(c,pulse,d)
        require(d["spell"] == c["spell"] and d["source"] == c["source"] and d["round"] == c["round"], "Unattributed spell damage")
        effects = applied[(key,target)]
        elements = {c["element1"],c["element2"]} - {"none"}
        left_before_damage = any(r["round"] == d["round"] and r["player"] == c["source"]
                                 and r["_index"] < d["_index"] for r in left)
        if d["relation"] != "enemy" or float(d["actual"]) <= 0 or left_before_damage:
            elements = set()
        require({s["element"] for s in effects} == elements and len(effects) == len(elements),
                f"{key} expected {elements}, got {[s['element'] for s in effects]}")
        for s in effects:
            ordered(d,s)
            require(all(s[k] == c[k] for k in ("source","instance","spell","round")) and s["tick"] == d["tick"],
                    "Direct hit and affinity source/snapshot differ")
            used.add(s["_index"])
        direct[c["spell"]] += 1
    require(used == {r["_index"] for name in ("ELEMENT_APPLY","ELEMENT_REFRESH") for r in group(name)},
            "A status was applied without a live direct spell hit")
    require(all(direct[s] for s in ("SP_003","SP_007","SP_013")), "No direct receipts for one of the three spells")

    neutral = casts[case("element_airborne_neutral_snapshot")["key"]]
    held = casts[case("old_orb_keeps_first_element")["shot"]]
    after = casts[case("frostash_shape_and_knock")["shot"]]
    require(neutral["element1"] == "none" and held["element1"] == "EL_1" and held["element2"] == "none"
            and after["recipe"] == "RX_04" and held["instance"] == after["instance"], "Old/new orb test lacked distinct snapshots")
    last_family = case("element_split_inherits_pre_attune_snapshot")
    parent = casts[last_family["parent"]]
    require(parent["element1"] == "EL_1" and parent["element2"] == "none"
            and all(k in splits and k in damage for k in (last_family["first"],last_family["second"])),
            "Missing direct enemy hits by split children with pre-attunement snapshot")
    row = case("element_zone_center_uses_cast_facing")
    new_zone = zones[(row["round"],row["area"])]
    old = [z for z in zones.values() if z["instance"] == new_zone["instance"] and z["_index"] < new_zone["_index"]]
    require(old and old[-1]["element1"] == "EL_4" and old[-1]["element2"] == "none" and new_zone["recipe"] == "RX_04",
            "Old/new area test lacked distinct snapshots")
    require(len(events(rows,"AREA_PULSE",round=old[-1]["round"],id=old[-1]["id"])) == 3, "Old vortex did not finish")

    ending = one(rows,"ELEMENT_MECHANICS",stage="end")
    kill_key = ending["last_key"]
    finale = damage[kill_key]
    tick = one(rows,"ELEMENT_TICK",key=kill_key,source_left=1,source_alive=0)
    death = one(rows,"UNIT_DIED",key=kill_key,kind="status",target=ending["target"],source=ending["kill_source"],deaths=1)
    orb = one(rows,"XP_ORB_DROP",round=death["round"],source=death["target"])
    leave = one(rows,"HERO_LEFT",round=death["round"],player=tick["source"],reason="element_fixture_leave")
    effect = one(rows,"ELEMENT_APPLY",round=death["round"],state=tick["state"],source=tick["source"],target=tick["target"])
    ordered(effect,leave,tick,finale,death,orb,ending)
    require(finale["kind"] == "status" and float(finale["actual"]) == 0 and float(finale["before"]) > 0
            and all(tick[k] == effect[k] == finale[k] for k in ("source","target","spell","instance"))
            and tick["tick"] == finale["tick"] == death["tick"] == orb["tick"], "Lethal DOT lost ownership or granted delayed XP")
    require(sum(d["kind"] == "status" and d["key"] == kill_key for d in damage.values()) == 1, "Duplicate lethal status damage")
    return {"direct_hits": dict(direct), "snapshot_source_checks": len(used), "child_casts": splits,
            "held_orb": held["key"], "combined_orb": after["key"], "held_vortex": old[-1]["id"], "combined_vortex": new_zone["id"],
            "departed_owner_dot_kill": {"key": kill_key, "source": int(tick["source"]), "target": int(tick["target"]),
                "instance": tick["instance"], "native_hp_before": float(finale["before"]),"native_hp_after": float(finale["actual"]),
                "death_tick": int(death["tick"]), "xp_orb": orb["id"], "xp_amount": int(orb["amount"])}}


def verify(paths):
    logs = [read(p) for p in paths]
    require(logs and len({rs[0]["run"] for rs in logs}) == 1, "Mixed or empty room")
    seats = {str(n) for n in range(1,len(logs)+1)}
    roster = ",".join(map(str,range(1,len(logs)+1)))
    require({rs[0]["client"] for rs in logs} == seats, "Missing or repeated local seat")
    results = []
    sessions = set()
    for rs in logs:
        sessions.add(one(rs,"READY",round=1,players=len(logs),roster=roster)["session"])
        one(rs,"ELEMENT_END",owners=len(logs),failures=0)
        results.append(trace_native(rs))
    require(len(sessions) == 1 and all(r == results[0] for r in results), "Independent native combat witnesses differ")
    return {"run": logs[0][0]["run"], "native_clients": len(logs), "session": sessions.pop(), **results[0]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs",type=Path,nargs="+",help="One or more native CheckElements run directories")
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    data = [verify(sorted(folder.glob("lua_player*.log"))) for folder in args.runs]
    out = json.dumps(data,ensure_ascii=False,indent=2)
    if args.out:
        args.out.write_text(out+"\n",encoding="utf-8")
    print(out)

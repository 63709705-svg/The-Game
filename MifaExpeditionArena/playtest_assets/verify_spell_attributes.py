"""Reconcile the two Y3 owners' special cards, native clicks, spell execution and isolation."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_slot_gates import native_receipt


MODELS = {
    "SP_007": (3, "SIZE", "radius", 170, 198.9, 2, 17),
    "SP_011": (13, "RANGE", "cast_range", 900, 990, 1, 10),
    "SP_010": (22, "LIFE", "duration", 4.4, 5.05, 2, 15),
}


def verify(folder):
    folder = Path(folder)
    logs = sorted(folder.glob("lua_player*.log"))
    require(len(logs) == 2, "Both original client logs are required")
    comparison, seats = None, {}
    for seat, path in enumerate(logs, 1):
        rows = load(path, "ATTRIBUTE")
        require(rows[0]["client"] == str(seat) and rows[0]["run"] == folder.name, "Wrong room or owner")
        ready = one(rows, "READY", players=2, roster="1,2")
        peers = [one(rows, "PEER", source=n)["token"] for n in (1, 2)]
        require(len(set(peers)) == 2, "Missing independent peer handshake")
        end = one(rows, "ATTRIBUTE_END", failures=0, owners=2)
        cases = events(rows, "ATTRIBUTE_CASE")
        require(len(cases) == int(end["cases"]) and all(c["pass"] == "1" for c in cases), "Incomplete native cases")
        require(len(events(rows, "ATTRIBUTE_PANEL")) == 3 and len(events(rows, "ATTRIBUTE_COMBAT")) == 6, "Incomplete native measurements")
        owner = {}
        for spell, (level, suffix, stat, before, after, tier, percent) in MODELS.items():
            batch = f"r1.level{level}"
            new = one(rows, "CHOICE_APPLIED", batch=batch, player=seat, option=spell, origin="ui")
            native_receipt(rows, seat, new["reward"])
            child = one(rows, "SPELL_UPGRADE_QUEUED", batch=batch, player=seat, spell=spell, parent=new["reward"])
            applied = native_receipt(rows, seat, child["reward"])
            expected = f"{spell}_{suffix}"
            panel = one(rows, "ATTRIBUTE_PANEL", seat=seat, spell=spell, option=expected, tier=tier, percent=percent)
            require(float(panel["before"]) == before and float(panel["after"]) == after, "Wrong displayed values")
            require(applied["option"] == (expected if seat == 1 else f"{spell}_RATE"), "Wrong selected property")
            if seat == 1:
                require(float(applied["before"]) == before and float(applied["after"]) == after, "Receipt differs from preview")
            live = one(rows, "ATTRIBUTE_ISOLATION", seat=seat, spell=spell, selected=stat if seat==1 else "frequency")
            current = after if seat == 1 else before
            require(float(live["old"]) == before and float(live["current"]) == current and int(live["unchanged"]) > 0,
                    "Control or measured property changed unexpectedly")
            fight = one(rows, "ATTRIBUTE_COMBAT", seat=seat, spell=spell)
            ordered(new, child, panel, applied, live, fight, end)
            if spell == "SP_010":
                start = one(rows, "FAMILIAR_START", source=seat, period=20)
                finished = one(rows, "FAMILIAR_END", key=start["key"], reason="expired")
                hits = events(rows, "FAMILIAR_HIT", key=start["key"])
                ticks = int(round(current * 20))
                require(int(start["lifetime"]) == int(finished["age"]) == int(fight["ticks"]) == ticks
                        and [int(h["age"]) for h in hits] == list(range(20, ticks, 20))
                        and int(fight["target_hits"]) == int(fight["attacks"]) == len(hits), "Wrong lifetime or attack sequence")
            elif spell == "SP_007":
                area = one(rows, "AREA_CAST", spell=spell, source=seat)
                finished = one(rows, "AREA_END", spell=spell, source=seat, id=area["id"], reason="contact")
                damage = events(rows, "DAMAGE_APPLIED", spell=spell, source=seat, cast=area["id"])
                enemies = [r for r in damage if r["relation"] == "enemy"]
                require(float(area["radius"]) == current and len(damage) == int(finished["hits"])
                        and len(enemies) == (2 if seat == 1 else 1),
                        "Wrong cast radius or number of actual victims")
            else:
                shot = one(rows, "CAST_COMMITTED", spell=spell, source=seat)
                cancel = one(rows, "SHOT_CANCEL", key=shot["key"], reason="range")
                ordered(shot, cancel, fight)
                hit = events(rows, "HIT_RESOLVED", spell=spell, source=seat, cast=shot["cast"], relation="enemy")
                require([float(h["x"]) for h in hit] == ([160.,950.] if seat == 1 else [160.])
                        and float(fight["traveled"]) == float(fight["reach"]) == current,
                        "Projectile travel or enemy impacts disagree")
            if spell != "SP_010":
                require(int(fight["edge"]) == int(seat == 1) and fight["outside"] == "0" and fight["core"] == "1",
                        "Boundary targets disagree")
            owner[spell] = {"card": panel["preview"], "applied": applied["option"], "live_value": current,
                            "other_values_checked": int(live["unchanged"]),
                            "combat": {k:v for k,v in fight.items() if k not in {"event","client","_index","run","round","tick","seat","spell"}}}
        shared = [dict((k,v) for k,v in r.items() if k not in {"client","_index"}) for r in rows
                  if r["event"] in {"ATTRIBUTE_COMBAT","ATTRIBUTE_ISOLATION","CHOICE_APPLIED","SPELL_UPGRADE_QUEUED",
                                    "AREA_CAST","AREA_END","FAMILIAR_START","FAMILIAR_HIT","FAMILIAR_END","DAMAGE_APPLIED","SHOT_CANCEL"}]
        witness = (ready["session"], peers, shared)
        require(comparison is None or witness == comparison, "Different synchronized decisions or combat outcomes")
        comparison = witness
        seats[seat] = owner
    return {"passed": True, "run": folder.name, "session": ready["session"],
            "matched_events": len(shared), "cases_per_client": len(cases), "seats": seats}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = json.dumps(verify(args.folder), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(result+"\n", encoding="utf-8")
    print(result)

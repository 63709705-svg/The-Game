"""Reconcile each seat's paired native combat and movement samples with its accepted cards."""
from math import hypot, isclose

from verify_piercing import require


def verify_combat(events, count, cards):
    """Verify one client's observations of every player in a 2-, 3-, or 4-seat room."""
    require(count in (2, 3, 4), "unsupported party size")

    def rows(event, **fields):
        return [e for e in events if e["event"] == event
                and all(str(e.get(k)) == str(v) for k, v in fields.items())]

    def one(event, **fields):
        result = rows(event, **fields)
        require(len(result) == 1, f"{event} {fields}: expected one event, got {len(result)}")
        return result[0]

    def equal(a, b, label, tolerance=.02):
        require(isclose(float(a), float(b), rel_tol=0, abs_tol=tolerance), f"{label}: {a} vs {b}")

    require(len(rows("COMMONPARTY_DAMAGE")) == len(rows("COMMONPARTY_SPEED")) == 2*count,
            "each seat needs one before and one after measurement per property")
    result = {}
    hit_keys = set()
    for seat in range(1, count+1):
        damage_bonus = cards[seat].get("UG_006", 0)
        speed_bonus = cards[seat].get("UG_005", 0)
        require((damage_bonus > 0) == (seat == 1) and (speed_bonus > 0) == (seat == 2),
                f"wrong strong/move owner for seat {seat}")
        damage, walking = {}, {}
        for phase in ("before", "after"):
            changed = phase == "after"
            d = one("COMMONPARTY_DAMAGE", seat=seat, phase=phase, owner=int(changed))
            cast = one("CAST_COMMITTED", key=d["hit"], source=seat, target=d["target"], spell="SP_003", level=1)
            applied = one("DAMAGE_APPLIED", key=d["hit"], source=seat, target=d["target"], spell="SP_003",
                          kind="spell", relation="enemy", hits=1)
            one("HIT_RESOLVED", key=d["hit"], source=seat, target=d["target"], spell="SP_003")
            require(d["hit"] not in hit_keys and int(cast["tick"]) <= int(applied["tick"]) <= int(d["tick"]),
                    f"duplicate or out-of-order shot {d['hit']}")
            hit_keys.add(d["hit"])
            equal(d["bonus"], damage_bonus if changed else 0, "awarded damage bonus")
            equal(d["hp_before"], applied["before"], "target starting HP")
            equal(d["hp_before"], 1200, "independent full-health target")
            equal(d["hp_after"], applied["actual"], "target remaining HP")
            measured_loss = float(applied["before"]) - float(applied["actual"])
            equal(d["native_loss"], measured_loss, "native target HP loss")
            equal(applied["amount"], measured_loss, "damage applied")
            equal(cast["damage"], measured_loss, "normal hit and launch snapshot")
            damage[phase] = {"hp_before": float(d["hp_before"]), "hp_after": float(d["hp_after"]),
                             "damage": measured_loss, "target": int(d["target"]), "cast": d["hit"]}

            s = one("COMMONPARTY_SPEED", seat=seat, phase=phase, owner=2 if changed else 0)
            equal(s["bonus"], speed_bonus if changed else 0, "awarded move bonus")
            ticks = int(s["tick"])-int(s["start_tick"])
            require(int(s["ticks"]) == ticks == 40, "walking intervals must both be 40 battle ticks")
            x1, y1, x2, y2 = [float(s[k]) for k in ("x1", "y1", "x2", "y2")]
            require(1000 <= x1 < 1140 and x2 > x1 and abs(y1+350) < 2 and abs(y2+350) < 2,
                    "walk must use the same unobstructed off-road segment")
            moved = hypot(x2-x1, y2-y1)
            equal(moved, s["moved_cm"], "displacement from native coordinates")
            speed = float(s["native_speed"])
            equal(moved/(ticks/20), speed, "native speed against observed travel", speed*.035)
            walking[phase] = {"speed_cm_s": speed, "moved_cm": moved, "ticks": ticks,
                              "from": [x1, y1], "to": [x2, y2]}
        equal(damage["before"]["damage"], 10, "unmodified starter projectile")
        equal(damage["after"]["damage"]/damage["before"]["damage"], 1+damage_bonus/100, "damage card ratio", .002)
        equal(walking["before"]["speed_cm_s"], 200, "off-road native base speed")
        equal(walking["after"]["speed_cm_s"]/walking["before"]["speed_cm_s"], 1+speed_bonus/100, "native speed ratio", .002)
        equal(walking["after"]["moved_cm"]/walking["before"]["moved_cm"], 1+speed_bonus/100, "actual distance ratio", .035)
        result[seat] = {"damage": damage, "movement": walking}
    return result

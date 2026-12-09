"""Reconcile the dodge roll, actual HP loss on ordinary hits, healing and replay from each native client."""
from verify_companion import near
from verify_imprint import events, one, ordered, require


def verify(rows, seat, count):
    expected = ["noarmor_hit", "noarmor_dodge", *(f"peer_{i}" for i in range(2, count + 1)),
                "noarmor_lethal_dodge", "armor_hit", "armor_dodge", "ranged_dodge", "cap_dodge", "full_dodge"]
    probes = events(rows, "DODGE_HEAL_PROBE")
    require([p["stage"] for p in probes] == expected, f"Incomplete dodge cases on P{seat}")
    grants = events(rows, "RELIC_ACQUIRED", option="RL_009")
    require(len(grants) == 1 and grants[0]["player"] == "1", "Dodge heal must belong to one actual recipient")
    outcomes = {}
    for p in probes:
        stage, key = p["stage"], p["key"]
        owned = p["seat"] == "1"
        landed = stage.endswith("_hit")
        dodge = events(rows, "HIT_DODGED", key=key)
        damage = events(rows, "DAMAGE_APPLIED", key=key)
        heals = events(rows, "RELIC_DODGE_HEAL", key=key)
        armor = float(p["armor"])
        raw = float(p["raw"])
        avoided = raw * .99 ** armor
        before, after, maximum = (float(p[field]) for field in ("before", "after", "max"))
        require(raw == 40 and p["owned"] == str(int(owned)) and int(p["face"]) == (100 if landed else 1), stage)
        if owned:
            require(armor == (0 if stage.startswith("noarmor") else 16), stage)
        reject_reason = "closed_projectile" if p["kind"] == "ranged" else "duplicate"
        rejected = one(rows, "HIT_REJECTED", key=key, reason=reject_reason)
        replay = one(rows, "DODGE_HEAL_REPLAY", stage=stage, key=key, seat=p["seat"], accepted=0, reason=reject_reason)
        ordered(grants[0], p, rejected, replay)
        near(replay["hp"], after, 1e-6, stage + " replay")
        if landed:
            require(not dodge and not heals and len(damage) == 1 and p["result"] == "applied", stage + " landed")
            strike = damage[0]
            require(strike["target"] == p["seat"] and strike["source"] == p["source"] and strike["dodge_roll"] == "100", stage)
            near(strike["armor"], armor, 0, stage + " armor")
            near(strike["amount"], avoided, .02, stage + " normal loss")
            near(after - before, -avoided, .02, stage + " unit normal loss")
            ordered(strike, p)
        else:
            require(not damage and len(dodge) == 1 and len(heals) == int(owned) and p["result"] == "dodged", stage + " dodge")
            require(dodge[0]["roll"] == "1" and dodge[0]["source"] == p["source"]
                    and dodge[0]["target"] == p["seat"] and dodge[0]["kind"] == p["kind"], stage + " same roll")
            gain = min(maximum - before, avoided * .2) if owned else 0
            near(after - before, gain, .02, stage + " actual heal")
            if owned:
                event = heals[0]
                require(event["player"] == p["seat"] and event["source"] == p["source"], stage + " owner")
                for field, value in (("raw", raw), ("rate_pct", 20), ("armor", armor), ("avoided", avoided),
                                     ("before", before), ("after", after), ("restored", after - before), ("max", maximum)):
                    near(event[field], value, .000001, stage + " " + field)
                ordered(dodge[0], event, p)
            else:
                ordered(dodge[0], p)
        outcomes[stage] = dict(seat=int(p["seat"]), key=key, raw=raw, armor=armor, before=before,
                               after=after, delta=round(after - before, 9), roll=int(p["face"]))
    near(outcomes["armor_dodge"]["delta"], -outcomes["armor_hit"]["delta"] * .2, .02, "armored observed loss as healing basis")
    near(outcomes["noarmor_dodge"]["delta"], -outcomes["noarmor_hit"]["delta"] * .2, .02, "unarmored observed loss as healing basis")
    near(outcomes["noarmor_lethal_dodge"]["before"], 2, .001, "raw impact would kill this unit")
    near(outcomes["noarmor_lethal_dodge"]["after"], 10, .02, "would-be lethal impact heals from mitigated damage")
    if count > 1:
        require(len({p["tick"] for p in probes if p["stage"] == "noarmor_dodge" or p["stage"].startswith("peer_")}) == 1,
                "Owner and peers did not dodge on the same battle tick")
    return outcomes

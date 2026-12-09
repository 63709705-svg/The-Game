"""Check each ordinary, bonus and extra pool against the released catalog and the owner's prior picks."""
from verify_relic_catalog import catalog
from verify_imprint import events, one, ordered, require
from verify_relic_chests import native_pick


def check_pools(rows, seat, size, prefix, required):
    event = prefix+"_CATALOG"
    declared = one(rows, event)["cards"].split(",")
    require(set(required) <= set(declared), "Missing relic catalog entries")
    eligible = catalog(rows, event, 0, size)
    owned = set()
    seen = []
    for r in rows:
        if r.get("player") != str(seat):
            continue
        if r["event"] in ("RELIC_POOL", "RELIC_SCROLL_BONUS"):
            extra = r["event"] == "RELIC_SCROLL_BONUS" or r["source"] == "extra"
            current = eligible - owned - ({"RL_016"} if extra else set())
            require(set(r["pool"].split(",")) == current, f"Unexpected eligible list {r}")
            if r["event"] == "RELIC_POOL":
                reward = r["reward"]
                native = one(rows, prefix+"_PANEL", reward=reward, seat=seat)
                selected = native_pick(rows, seat, reward)
                require(r["options"] == native["cards"] and native["picked"] == selected["option"], "Card panel mismatch")
                ordered(r, native, selected)
                seen.append(r["source"])
            else:
                require(r["option"] in current, "Invalid scroll grant")
                seen.append("scroll_bonus")
        elif r["event"] == "RELIC_ACQUIRED":
            require(r["option"] not in owned, "Repeated relic")
            owned.add(r["option"])
    if size == 1:
        require(set(seen) == {"natural", "scroll_bonus", "extra"}, "Missing solo eligibility test")
    return seen

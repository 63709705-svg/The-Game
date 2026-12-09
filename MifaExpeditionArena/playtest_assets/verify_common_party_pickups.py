"""Reconcile native enemy deaths, shard arbitration and team XP for one 2–4-player client."""
from collections import defaultdict
from math import ceil, hypot, isclose

from verify_piercing import require


def verify_pickups(events, count, cards):
    seats = list(range(1, count + 1))
    require(count in (2, 3, 4), "Unsupported party size")
    range_owners = [s for s in seats if cards[s].get("UG_011", 0)]
    xp_owners = [s for s in seats if cards[s].get("UG_012", 0)]
    require(len(range_owners) == len(xp_owners) == 1 and range_owners != xp_owners,
            "Magnet and XP must have distinct native card owners")
    range_owner, xp_owner = range_owners[0], xp_owners[0]
    xp_pct = int(cards[xp_owner]["UG_012"])
    by_kind = defaultdict(list)
    by_orb = defaultdict(list)
    deaths = defaultdict(list)
    xp_bonuses = defaultdict(int)
    team = defaultdict(lambda: (0, 0))
    ledger = {}
    for pos, event in enumerate(events):
        kind, round_id = event["event"], event["round"]
        by_kind[kind].append(event)
        if "id" in event:
            by_orb[(kind, event["id"])].append((pos, event))
        if kind == "UNIT_DIED" and event["team"] == "enemy":
            deaths[round_id, event["target"], event["life"]].append((pos, event))
        if kind == "CHOICE_APPLIED" and event["option"] == "UG_012":
            xp_bonuses[round_id, int(event["player"])] += int(float(event["delta"]))
        if kind == "XP_TEAM":
            orb = event["id"]
            seat, base = int(event["player"]), int(event["base"])
            pct = xp_bonuses[round_id, seat]
            total, before = team[round_id]
            gained, after = divmod(before + base * (100 + pct), 100)
            require(orb not in ledger and (gained, total + gained, after, pct) ==
                    tuple(int(event[k]) for k in ("gained", "total", "remainder", "bonus_percent")),
                    f"Shared XP mismatch with P{seat}'s actual awards or duplicate credit for {orb}")
            team[round_id] = total + gained, after
            ledger[orb] = (total, before, total + gained, after, gained)

    def one(kind, orb):
        rows = by_orb[kind, orb]
        require(len(rows) == 1, f"Expected exactly one {kind} for {orb}, found {len(rows)}")
        return rows[0]

    probes = by_kind["PARTY_XP"]
    require(probes and len({e["id"] for e in probes}) == len(probes), "Repeated or missing probe shards")
    ranges, contests, rotation = [], [], []
    for probe in probes:
        orb, stage = probe["id"], probe["stage"]
        seat, killer = int(probe["collector"]), int(probe["killer"])
        require(seat in seats and killer in seats and seat != killer, f"Missing distinct killer for {orb}")
        dp, drop = one("XP_ORB_DROP", orb)
        death = deaths[drop["round"], drop["source"], orb.rsplit(".l", 1)[1]]
        require(len(death) == 1 and int(death[0][1]["source"]) == killer and drop["source"] == probe["source"],
                f"Native kill attribution mismatch for {orb}")
        ap, attract = one("XP_ATTRACT", orb)
        pp, pickup = one("XP_PICKUP", orb)
        tp, credit = one("XP_TEAM", orb)
        require(death[0][0] < dp < ap < pp < tp and int(credit["tick"]) == int(attract["tick"]) + 6,
                f"Unexpected native death, flight or arrival order for {orb}")
        candidates = list(map(int, attract["contenders"].split(",")))
        require(attract["contenders"] == pickup["contenders"] and seat in candidates and
                int(attract["count"]) == len(candidates) == int(pickup["count"]) and
                all(int(e["player"]) == seat for e in (attract, pickup, credit)), f"Unexpected winner for {orb}")
        base = int(credit["base"])
        require(base == int(drop["amount"]) == int(pickup["amount"]) == int(probe["base"]), f"Changed shard face value {orb}")
        expected_pct = xp_pct if stage != "baseline" and seat == xp_owner else 0
        require(int(probe["bonus_percent"]) == expected_pct == int(credit["bonus_percent"]), f"Wrong owner's bonus {orb}")
        require(ledger[orb] == tuple(int(probe[k]) for k in
                ("total_before", "remainder_before", "total_after", "remainder_after", "gained")),
                f"Probe disagrees with complete native ledger at {orb}")
        lock_distance = hypot(float(attract["x"]) - float(attract["target_x"]),
                              float(attract["y"]) - float(attract["target_y"]))

        if stage in ("baseline", "edge"):
            _, edge = one("PARTY_RANGE", orb)
            radius = 240 * (1 + (cards[seat].get("UG_011", 0) if stage == "edge" else 0) / 100)
            require(edge["stage"] == stage and int(edge["seat"]) == int(edge["collector"]) == seat and
                    base == 4 and candidates == [seat] and
                    isclose(float(edge["outside"]), radius + 1, abs_tol=.005) and
                    all(isclose(v, radius, abs_tol=.005) for v in (float(edge["inside"]),float(edge["radius"]),lock_distance)) and
                    int(attract["tick"]) - int(drop["tick"]) >= 7, f"Unproven pickup radius {orb}")
            ranges.append({"stage": stage, "seat": seat, "outside_cm": float(edge["outside"]),
                           "collected_cm": round(lock_distance, 3), "orb": orb})
        elif stage in ("tie", "nearest"):
            _, contest = one("PARTY_CONTEST", orb)
            a, b = int(contest["a"]), int(contest["b"])
            da, db = float(contest["distance_a"]), float(contest["distance_b"])
            require(contest["stage"] == stage and (a, b) == (range_owner, xp_owner) and sorted(candidates) == sorted([a, b])
                    and int(contest["collector"]) == seat and isclose(lock_distance, min(da, db), abs_tol=.005) and
                    ((stage == "tie" and da == db and seat == min(a,b)) or (stage == "nearest" and db < da and seat == b)),
                    f"Contested shard awarded to wrong seat {orb}")
            contests.append({"stage": stage, "a": a, "b": b, "distance_a_cm": da, "distance_b_cm": db,
                             "collector": seat, "orb": orb})
        else:
            require(stage == "rotation" and base == 6 and candidates == [seat] and
                    isclose(lock_distance, 150, abs_tol=.005), f"Unexpected rotation conditions {orb}")
            total0, rem0, total1, rem1, gained = ledger[orb]
            require(not rotation or (total0, rem0) == (rotation[-1]["total_after"], rotation[-1]["remainder_after"]),
                    f"Unrelated credit interrupted the alternating series at {orb}")
            rotation.append({"turn": int(probe["turn"]), "cycle": int(probe["cycle"]), "killer": killer,
                             "collector": seat, "orb": orb, "base": base, "bonus_pct": expected_pct, "gained": gained,
                             "total_before": total0, "total_after": total1, "remainder_before": rem0, "remainder_after": rem1})

    require([(r["stage"],r["seat"]) for r in ranges] == [(stage,s) for stage in ("baseline","edge") for s in seats]
            and [r["stage"] for r in contests] == ["nearest","tie"], "Missing native boundary or arbitration checks")
    laps = max(2, ceil(100 / (6 * xp_pct)))
    require([r["collector"] for r in rotation] == seats * laps and
            all(r["turn"] == i and r["cycle"] == (i - 1)//count + 1 for i,r in enumerate(rotation,1)),
            "Seats did not take consecutive turns across all laps")
    first,last = rotation[0],rotation[-1]
    cents = (last["total_after"] - first["total_before"])*100 + last["remainder_after"] - first["remainder_before"]
    extra = sum(r["gained"] > r["base"] for r in rotation)
    summaries = by_kind["PARTY_XP_SUMMARY"]
    require(len(summaries) == 1 and extra > 0 and cents == laps * 6 * (100*count + xp_pct), "Wrong rotation total")
    summary = summaries[0]
    require(tuple(int(summary[k]) for k in ("seats","cycles","pickups","base_each","xp_owner","xp_percent","cents",
            "total_before","total_after","remainder_before","remainder_after","extra_whole_payouts")) ==
            (count,laps,len(rotation),6,xp_owner,xp_pct,cents,first["total_before"],last["total_after"],first["remainder_before"],
             last["remainder_after"],extra), "Summary diverged from native team ledger")
    per_seat = []
    for seat in seats:
        rows = [r for r in rotation if r["collector"] == seat]
        cents_earned = sum(r["gained"]*100+r["remainder_after"]-r["remainder_before"] for r in rows)
        per_seat.append({"seat":seat,"pickups":len(rows),"base":sum(r["base"] for r in rows),"credited_cents":cents_earned})
    return {"range":ranges,"contests":contests,"rotation":rotation,"per_seat":per_seat,"cycles":laps,
            "xp_owner":xp_owner,"range_owner":range_owner,"xp_pct":xp_pct,"credited_cents":cents,"extra_whole_payouts":extra}

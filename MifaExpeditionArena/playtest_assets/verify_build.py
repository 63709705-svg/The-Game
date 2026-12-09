"""Reconcile native owner inputs, shared XP, spell damage and round transitions in a CheckBuild room."""
import argparse
import hashlib
import json
import re
from math import isclose
from pathlib import Path

from verify_imprint import events, one, ordered, require


def fixture(rows, label):
    return one([r for r in rows if r.get("name") == label], "BUILD_CASE")


SPELLS = ("SP_003", "SP_007", "SP_013")
SHARED = set("""
READY HERO XP_PICKUP XP_TEAM XP_LEVEL XP_REWARD_QUEUED SEAL_REWARD_QUEUED CHOICE_OPEN CHOICE_APPLIED
CHOICE_CLOSE CHOICE_INPUT_SYNC SEAL_OPEN SEAL_SPAWN SEAL_BREAK SEAL_END CAST_COMMITTED SHOT_CANCEL
DAMAGE_APPLIED UNIT_DIED ORB_SPLIT AREA_CAST AREA_PULSE AREA_END BUILD_AUTO_BEGIN BUILD_AUTO_END
TRAINING_LOCK BUILD_CASE BUILD_END SPELL_UPGRADE_QUEUED CHOICE_OFFER SPECIAL_CONFIRMED SPELL_RANGE_FIXTURE
""".split())
POOL_CASES = """
slots_acquire_and_upgrade slots_full_preserves_existing slots_max_level_filtered imprint_normal_unlocks
imprint_three_and_one_per_owner imprint_owner_and_replay imprint_general_fallback imprint_both_pools_empty
isolated_build_unchanged
""".split()


def load(path, prefix="BUILD"):
    rows = []
    for index, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        require("[error]" not in line.lower() and "stack traceback:" not in line.lower(), f"Lua error at {path}:{index}")
        if "[MIFA] " in line:
            row = {"_index": index}
            for key, value in re.findall(r"(\w+)=([^\s]+)", line.split("[MIFA] ", 1)[1]):
                row.setdefault(key, value)  # Keep the envelope when a payload repeats its round or event.
            rows.append(row)
    require(rows and len({r["client"] for r in rows}) == len({r["run"] for r in rows}) == 1, "Mixed or empty log")
    require(not events(rows, prefix+"_ERROR") and not events(rows, prefix+"_PROBE_ERROR"), "Native fixture error")
    return rows


def native_cards(first, owner, seats, followups):
    labels = [f"level{i}" for i in range(2, 8)] + ["imprint"]
    offers = events(first, "BUILD_OFFER", seat=owner)
    require([o["label"] for o in offers] == labels, "Missing or duplicate owner offer")
    require([int(x["level"]) for x in events(first, "XP_LEVEL")] == list(range(2, 8)), "Shared level sequence")
    require(len(events(first, "CHOICE_APPLIED")) == len(events(first, "CHOICE_INPUT_SYNC")) == (7+followups)*len(seats),
            "Missing or extra shared decision")
    odd = int(owner) % 2 == 1
    mark, vortex = ("SP_007", "SP_013") if odd else ("SP_013", "SP_007")
    imprint = "AU_008" if len(seats) == 1 or not odd else "AU_009"
    selected = ["UG_006", mark, "UG_007", vortex, "UG_008", "SP_003", imprint]
    options = ["UG_006,UG_007,UG_008", "SP_007,SP_013,SP_003"] * 3
    options.append("AU_007,AU_008" if len(seats) == 1 else "AU_007,AU_008,AU_009")
    decisions = []
    for n, (offer, ids, option) in enumerate(zip(offers, options, selected), 1):
        batch = "r1.EV_002" if n == 7 else f"r1.level{n+1}"
        require(offer["ids"] == ids and int(offer["buttons"]) == len(ids.split(",")), "Wrong visible cards")
        reward = one(first, "SEAL_REWARD_QUEUED" if n == 7 else "XP_REWARD_QUEUED", player=owner, batch=batch)
        opened = one(first, "CHOICE_OPEN", batch=batch)
        closed = one(first, "CHOICE_CLOSE", batch=batch)
        identity = dict(batch=batch, reward=reward["reward"], option=option, origin="ui")
        sent = one(first, "CHOICE_INPUT_SENT", source=owner, **identity)
        probes = [r for r in events(first, "CHOICE_NATIVE_PROBE", source=owner, touch=0)
                  if offer["_index"] < r["_index"] < sent["_index"]]
        require(len(probes) == 1 and probes[0]["button"] == probes[0]["resolved"] and
                probes[0]["resolved"] not in {"0", "nil"} and probes[0]["path"], "Unresolved native card")
        applied = one(first, "CHOICE_APPLIED", player=owner, **identity)
        ack = one(first, "CHOICE_INPUT_SYNC", source=owner, accepted=1, reason="applied", **identity)
        ordered(reward, opened, offer, probes[0], sent, applied, ack)
        ordered(applied, closed)
        require(float(applied["after"]) > float(applied["before"]), "Card failed to advance")
        if option in SPELLS:
            require((float(applied["before"]), float(applied["after"])) ==
                    ((1, 2) if option == "SP_003" else (0, 1)), "Wrong individual spell level")
        decisions.append({"batch": batch, "offered": ids.split(","), "selected": option,
                          "rank": int(applied["rank"]), "native_button": probes[0]["resolved"]})
    return decisions


def native_upgrades(rows, owner, cards, check_stats):
    result = []
    for level, slot in ((3, 2), (5, 3)):
        batch = f"r1.level{level}"
        spell = cards[level-2]["selected"]
        parent = one(rows, "XP_REWARD_QUEUED", player=owner, batch=batch)["reward"]
        first = one(rows, "CHOICE_APPLIED", player=owner, batch=batch, reward=parent, option=spell)
        queued = one(rows, "SPELL_UPGRADE_QUEUED", player=owner, batch=batch, parent=parent, spell=spell)
        reward = queued["reward"]
        require(reward == parent+".special", "Wrong personal follow-up identity")
        offer = one(rows, "CHOICE_OFFER", player=owner, batch=batch, reward=reward, kind="spell_upgrade")
        choices = offer["options"].split(",")
        require(choices == [spell+"_"+attr for attr in ("DAMAGE","RATE","SIZE")], "Wrong eligible properties")
        pick = one(rows, "SPECIAL_NATIVE_PICK", stage=f"level{level}", seat=owner, slot=slot,
                   batch=batch, parent=parent, reward=reward, spell=spell)
        stat = "damage" if int(owner)%2 and spell=="SP_007" else "frequency"
        option = spell+("_DAMAGE" if stat=="damage" else "_RATE")
        require(pick["stat"]==stat and pick["option"]==option, "Wrong owner or attribute")
        identity = dict(batch=batch, reward=reward, option=option, origin="ui")
        probe = one(rows, "CHOICE_NATIVE_PROBE", source=owner, batch=batch, reward=reward,
                    offer_kind="spell_upgrade", touch=0)
        require(probe["resolved"]==probe["button"] and probe["resolved"] not in {"nil","0"} and probe["path"],
                "Special button did not resolve")
        sent = one(rows, "CHOICE_INPUT_SENT", source=owner, **identity)
        applied = one(rows, "CHOICE_APPLIED", player=owner, **identity)
        ack = one(rows, "CHOICE_INPUT_SYNC", source=owner, accepted=1, reason="applied", **identity)
        ordered(first, queued, offer, pick, probe, sent, applied, ack)
        ordered(applied, one(rows, "CHOICE_CLOSE", batch=batch))
        require(applied["seq"]==first["seq"] and applied["rank"]=="1" and float(applied["delta"])==10
                and all(isclose(float(pick[k]),float(applied[k]),abs_tol=.00005) for k in ("before","after"))
                and float(pick["after"])>float(pick["before"]), "Preview and application disagree")
        if check_stats:
            confirmed = one(rows, "SPECIAL_CONFIRMED", seat=owner, stage=f"level{level}", spell=spell,
                            stat=stat, level=int(float(first["after"])), slots=slot)
            ordered(applied, confirmed)
            require(isclose(float(confirmed["value"]),float(pick["after"]),abs_tol=.000001),
                    "Actual combat state differs from the card")
        result.append(dict(slot=slot, spell=spell, offered=choices, chosen=option, native_button=probe["resolved"],
                           before=float(pick["before"]), after=float(pick["after"])))
    return result


def combat_report(first):
    pickups = events(first, "XP_PICKUP")
    totals = events(first, "XP_TEAM")
    require(len(pickups) == len({r["id"] for r in pickups}) == len(totals), "Duplicate or missing shard")
    total = 0
    for pickup in pickups:
        applied = one(totals, "XP_TEAM", id=pickup["id"], gained=pickup["amount"], player=pickup["player"])
        total += int(pickup["amount"])
        require(int(applied["total"]) == total, "XP does not reconcile")
    seal = one(first, "SEAL_OPEN", id="EV_002", count=3)
    breaks = events(first, "SEAL_BREAK")
    require([r["left"] for r in breaks] == ["2", "1", "0"], "Three seals did not break in order")
    seal_spells = []
    for slot, broken in enumerate(breaks, 1):
        spawned = one(first, "SEAL_SPAWN", slot=slot, object="OB_009", actor=broken["actor"])
        hit = one(first, "DAMAGE_APPLIED", key=broken["cast"], relation="objective", target=broken["actor"])
        require(float(hit["before"]) > float(hit["actual"]) == 0, "Missing lethal seal damage")
        ordered(seal, spawned, hit, broken)
        seal_spells.append(hit["spell"])
    require(seal_spells == ["SP_013", "SP_003", "SP_003"], "Unexpected seal breakers")
    vortex_hits = events(first, "DAMAGE_APPLIED", target=breaks[0]["actor"], relation="objective", spell="SP_013")
    require(len(vortex_hits) == 3 and all(int(b["tick"])-int(a["tick"]) == 10 for a,b in zip(vortex_hits,vortex_hits[1:])),
            "Vortex did not resolve three independent pulses on the seal")
    ordered(breaks[-1], one(first, "SEAL_END", outcome="success"))
    overlap = fixture(first, "three_live_at_once")
    fired = one(first, "CAST_COMMITTED", key=overlap["shot"], source=1)
    before = [r for r in first if r["_index"] <= overlap["_index"]]
    ended = {r["id"] for r in events(before, "AREA_END")}
    require({r["spell"] for r in events(before, "AREA_CAST", source=1) if r["id"] not in ended} == set(SPELLS[1:])
            and not events(before, "SHOT_CANCEL", key=fired["key"])
            and not events(before, "DAMAGE_APPLIED", key=fired["key"]), "Three spells were not concurrently live")
    auto = one(first, "BUILD_AUTO_BEGIN")
    end = one(first, "BUILD_AUTO_END")
    window = [r for r in first if auto["_index"] < r["_index"] < end["_index"]]
    require(int(end["tick"])-int(auto["tick"]) == 110, "Wrong autocast window")
    automatic = {}
    for spell in SPELLS:
        casts = (events(window, "CAST_COMMITTED", source=1, spell=spell, generation=0) if spell == "SP_003"
                 else events(window, "AREA_CAST", source=1, spell=spell))
        cast_ids = {r.get("id", r.get("cast")) for r in casts}
        hits = [r for r in events(window, "DAMAGE_APPLIED", source=1, spell=spell, relation="enemy")
                if r["cast"] in cast_ids and float(r["before"]) > float(r["actual"])]
        require(casts and hits, f"No automatic native enemy damage from {spell}")
        automatic[spell] = {"casts": len(casts), "enemy_hits": len(hits), "first_hit": hits[0]["key"],
                            "first_hp": [float(hits[0][k]) for k in ("before", "actual")]}
    require({r["spell"] for r in events(first, "AREA_END", reason="round_ended")} == set(SPELLS[1:])
            and events(first, "SHOT_CANCEL", reason="round_ended"), "Live spells did not cancel at terminal")
    return {"unique_xp_shards": len(pickups), "team_xp": total, "team_level": 7, "seal_breakers": seal_spells,
            "vortex_seal_hp": [float(vortex_hits[0]["before"])] + [float(h["actual"]) for h in vortex_hits],
            "overlap_tick": int(overlap["tick"]), "auto_ticks": 110, "auto_source": 1, "automatic": automatic}


def verify(directory, require_special=False):
    paths = sorted(directory.glob("lua_player*.log"))
    require(1 <= len(paths) <= 4, "Expected 1–4 native clients")
    seats = [str(i+1) for i in range(len(paths))]
    decisions, specials, reference = {}, {}, None
    for path in paths:
        rows = load(path)
        owner = rows[0]["client"]
        require(owner in seats and owner not in decisions and rows[0]["run"] == directory.name, "Duplicate or wrong client")
        ending = one(rows, "BUILD_END", round=4, owners=len(seats), failures=0)
        cases = events(rows, "BUILD_CASE")
        require(len(cases) == int(ending["cases"]) and all(r["pass"] == "1" for r in cases), "Failed fixture")
        ready = events(rows, "READY")
        require([r["round"] for r in ready] == ["1","2","3","4"] and len({r["session"] for r in ready}) == 1
                and all(r["roster"] == ",".join(seats) and int(r["players"]) == len(seats) for r in ready), "Room changed")
        first = [r for r in rows if r["round"] == "1"]
        peer_tokens = [one(first, "PEER", source=s)["token"] for s in seats]
        require(len(set(peer_tokens)) == len(seats), "Peers shared an identity")
        for label in POOL_CASES + ["individual_spell_hud", "objects_before_terminal"]:
            fixture(first, label)
        for round_id in range(1, 4):
            clean = fixture(rows, f"all_objects_cleared_{round_id}")
            ordered(fixture(rows, f"new_round_no_old_objects_{round_id}"),
                    one(rows, "TRAINING_LOCK", round=round_id, reason="all_down"), clean, ready[round_id])
        new_cards = bool(events(first, "SPELL_UPGRADE_QUEUED"))
        require(new_cards or not require_special, "Missing personal upgrades")
        decisions[owner] = native_cards(first, owner, seats, 2 if new_cards else 0)
        if new_cards:
            specials[owner] = native_upgrades(first, owner, decisions[owner],
                                              require_special or bool(events(first,"SPECIAL_CONFIRMED")))
        combat = combat_report(first)
        shared = [{k:v for k,v in r.items() if k not in {"_index","client"}} for r in rows if r["event"] in SHARED]
        if reference is not None:
            require(reference == (shared, peer_tokens), f"Shared simulation or peer tokens diverged at P{owner}")
        reference = (shared, peer_tokens)
    digest = hashlib.sha256(json.dumps(shared, sort_keys=True).encode()).hexdigest()
    return {"passed": True, "run": directory.name, "session": ready[0]["session"], "native_clients": len(paths),
            "slot_rules": "prescribed_rank_one_damage_range" if events(rows,"SPELL_RANGE_FIXTURE") else "historical",
            "cases_per_client": len(cases), "shared_events": len(shared), "shared_sha256": digest,
            "owners": decisions, "personal_upgrades": specials, "first_round": combat, "isolated_pool_cases": POOL_CASES,
            "rounds_completed": 3, "returned_to_preparation": 4}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--require-special", action="store_true", help="Require both personal offers and real combat-stat readbacks")
    args = parser.parse_args()
    report = json.dumps(verify(args.directory, args.require_special), indent=2, ensure_ascii=False)
    if args.out:
        args.out.write_text(report+"\n", encoding="utf-8")
    print(report)

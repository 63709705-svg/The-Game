"""Reconstruct RL_016 inventory, native receipts and physical chest lineage from both Y3 logs."""
import argparse
import json
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_relic_chests import case, native_pick


SCROLL = "RL_016"
NAMES = {"RL_004": "履约甲", "RL_005": "历练壁", "RL_014": "进境回息"}
CATALOG = set(NAMES) | {SCROLL}
SHARED = set("""
READY PEER CHEST_SPAWN CHEST_END CHEST_EXTRA_RESERVED CHEST_EXTRA_SKIP
RELIC_CHEST_QUEUED RELIC_REWARD_QUEUED RELIC_ACQUIRED RELIC_SCROLL_BONUS RELIC_SCROLL_CHEST
CHOICE_BANISHED CHOICE_OFFER CHOICE_APPLIED CHOICE_UNAVAILABLE CHOICE_OPEN CHOICE_CLOSE CHOICE_INPUT_SYNC
SCROLL_BASELINE SCROLL_INVENTORY
""".split())


def items(value):
    return [] if value in {"none", ""} else value.split(",")


def physical_round(rows, number, ids, extra_parent=None):
    require([r["id"] for r in events(rows, "CHEST_SPAWN")] == ids, "Unexpected physical chest sequence")
    require([r["id"] for r in events(rows, "CHEST_END")] == ids, "Unexpected physical chest settlements")
    require([r["chest"] for r in events(rows, "RELIC_CHEST_QUEUED")] == ids, "Unexpected entitlement batches")
    for chest in ids:
        extra = chest.endswith("_extra")
        source = "extra" if extra else "natural"
        spawn = one(rows, "CHEST_SPAWN", id=chest, source=source, object="OB_014", hp=16)
        end = one(rows, "CHEST_END", id=chest, source=source, outcome="opened")
        fact = one(rows, "RELIC_CHEST_QUEUED", chest=chest, source=source, parent=extra_parent if extra else "none",
                   batch=f"r{number}.chest.{chest}")
        if extra:
            require(spawn["parent"] == end["parent"] == extra_parent, "Lost extra chest's physical parent")
        require(end["tick"] == fact["tick"] and end["opener"] == fact["opener"], "Entitlement disagrees with opening")
        ordered(spawn, end, fact)
        for owner in (1, 2):
            entitlement = one(rows, "RELIC_REWARD_QUEUED", player=owner, chest=chest, batch=fact["batch"])
            ordered(fact, entitlement)


def full_restart(rows, seat):
    """Rebuild the second run with no exclusions apart from holding all ordinary relics."""
    ids = [f"ob014_{n}" for n in range(1, 5)]
    parent = ids[-1]
    extra = parent + "_extra"
    physical_round(rows, 2, ids + [extra], parent)
    require(not events(rows, "CHOICE_BANISHED"), "Second run must earn all ordinary relics without banishing")
    collected = set()
    panels = {}
    reward = None
    for chest, stage in zip(ids, ("fresh", "fresh_2", "fresh_3", "empty_parent")):
        ent = one(rows, "RELIC_REWARD_QUEUED", chest=chest, player=seat)
        reward = ent["reward"]
        offer = one(rows, "CHOICE_OFFER", player=seat, kind="relic", reward=reward)
        panel = one(rows, "SCROLL_PANEL", player=seat, chest=chest, stage=stage, source="natural", parent="none", reward=reward)
        cards = items(panel["cards"])
        legal = CATALOG - collected
        require(cards == sorted(set(cards)) and set(cards) <= legal and len(cards) == min(len(legal), 3)
                and offer["options"] == panel["cards"], "Second-run native offer disagrees with legal inventory")
        chosen = native_pick(rows, seat, reward)
        option = chosen["option"]
        gained = one(rows, "RELIC_ACQUIRED", player=seat, reward=reward, chest=chest, option=option, origin="choice")
        require(option in cards and (option in NAMES if chest != parent else cards == [SCROLL] and collected == set(NAMES)),
                "Both owners must receive all three distinct ordinary relics before selecting their only remaining card")
        ordered(ent, offer, panel, chosen, gained)
        collected.add(option)
        panels[chest] = cards
    require(len(events(rows, "RELIC_ACQUIRED", player=seat)) == 4 and len(events(rows, "CHOICE_APPLIED", player=seat)) == 4
            and not events(rows, "RELIC_ACQUIRED", origin="scroll_bonus"), "Extra inventory credit from an empty bonus pool")
    bonus = one(rows, "RELIC_SCROLL_BONUS", player=seat, chest=parent, reward=reward, eligible=0, count=0, option="none", pool="none")
    notice = one(rows, "SCROLL_NOTICE", player=seat, chest=parent, reward=reward, bonus="none", message="已获续铭_·_没有可补领的铭物")
    ack = one(rows, "CHOICE_INPUT_SYNC", source=seat, reward=reward, origin="ui", option=SCROLL, accepted=1, reason="already_submitted")
    ordered(chosen, bonus, notice, ack)
    scrolls = events(rows, "CHOICE_APPLIED", option=SCROLL)
    needs = events(rows, "RELIC_SCROLL_CHEST")
    require(len(scrolls) == len(needs) == len(events(rows, "RELIC_SCROLL_BONUS")) == 2
            and len({r["reward"] for r in scrolls}) == 2 and {r["reward"] for r in scrolls} == {r["reward"] for r in needs}
            and {r["chest"] for r in needs} == {parent}
            and {(r["accepted"], r["reason"]) for r in needs} == {("1", "reserved"), ("0", "duplicate_source")},
            "Empty personal pools must reserve exactly one physical extra for two distinct parent claims")
    reservation = one(rows, "CHEST_EXTRA_RESERVED", parent=parent, pending=1)
    ordered(reservation, one(rows, "CHEST_SPAWN", id=extra))
    batch = "r2.chest." + extra
    denied = one(rows, "CHOICE_UNAVAILABLE", player=seat, batch=batch, kind="relic", reason="relic_empty")
    require(not events(rows, "CHOICE_OFFER", batch=batch) and not events(rows, "CHOICE_OPEN", batch=batch)
            and not events(rows, "RELIC_ACQUIRED", chest=extra), "All-empty extra must resolve without a panel or award")
    inventory = one(rows, "SCROLL_INVENTORY", stage="all_empty", player=seat, banned="none")
    require(set(items(inventory["owned"])) == collected == CATALOG, "Empty-pool final inventory does not reconcile")
    resumed = case(rows, "SCROLLEMPTY", "empty_extra_resumed")
    ordered(denied, inventory, resumed)
    require(int(resumed["tick"]) > int(denied["tick"]), "Combat clock did not resume")
    return {"fresh_cards": panels["ob014_1"], "physical_round_two": ids + [extra], "second_run_candidates": panels,
            "second_run_bonus_pool": [], "second_run_bonus_count": 0, "second_run_extra_candidates": [],
            "second_run_granted": [r["option"] for r in events(rows, "RELIC_ACQUIRED", player=seat)],
            "second_run_confirmation": notice["message"].replace("_", " "), "second_run_scroll_reward": reward}


def verify_owner(rows, seat, full, archived_short_restart):
    prefix = "SCROLLEMPTY" if full else "SCROLLPAIR"
    first = [r for r in rows if r["round"] == "1"]
    later = [r for r in rows if r["round"] == "2"]
    count = 3 if full else 2
    naturals = [f"ob014_{n}" for n in range(1, count + 1)]
    parent = naturals[-1]
    extra = parent + "_extra"
    physical_round(first, 1, naturals + [extra], parent)
    for fixture in events(rows, "CHEST_FIXTURE_POOL"):
        require(fixture["cards"] == "RL_004,RL_005,RL_014,RL_016", "Renewal reference room requires its original four relics")
    ban = one(first, "CHOICE_BANISHED", player=1, pool="relic", before=1, after=0)
    one(first, "CHOICE_CARD_ACTION_SYNC", source=1, action="banish", accepted=1, reason="banished", option=ban["option"])
    require(ban["option"] in NAMES, "Prerequisite must ban an ordinary relic")
    unavailable = {ban["option"]} if seat == 1 else set()
    inventory = set()
    panels = {}
    reward = None
    for index, chest in enumerate(naturals):
        queued = one(first, "RELIC_REWARD_QUEUED", chest=chest, player=seat)
        reward = queued["reward"]
        offer = one(first, "CHOICE_OFFER", kind="relic", player=seat, reward=reward)
        stage = "parent" if chest == parent else ("first" if index == 0 else "second")
        panel = one(first, "SCROLL_PANEL", stage=stage, player=seat, reward=reward, source="natural", parent="none")
        cards = items(panel["cards"])
        legal = CATALOG - inventory - (unavailable if index else set())
        require(offer["options"] == panel["cards"] and cards == sorted(set(cards))
                and set(cards) <= legal and len(cards) == min(3, len(legal)), "Incorrect visible ordinary chest candidates")
        panels[stage] = cards
        pick = native_pick(first, seat, reward)
        require(pick["option"] in cards and pick["option"] not in unavailable, "UI selection unavailable")
        earned = one(first, "RELIC_ACQUIRED", player=seat, reward=reward, chest=chest, origin="choice", option=pick["option"])
        ordered(offer, panel, pick, earned)
        if chest != parent:
            require(pick["option"] in NAMES and pick["option"] not in inventory, "Invalid ordinary prerequisite")
            inventory.add(pick["option"])
        else:
            require(pick["option"] == SCROLL, "Parent selection did not earn RL_016")

    eligible = set(NAMES) - inventory - unavailable
    base = one(first, "SCROLL_BASELINE", player=seat, chest=parent, count=len(eligible))
    require(set(items(base["owned"])) == inventory and set(items(base["banned"])) == unavailable
            and set(items(base["eligible"])) == eligible and len(eligible) == seat - int(full),
            "Bonus eligibility mismatch against reconstructed prior inventory")
    bonus = one(first, "RELIC_SCROLL_BONUS", player=seat, chest=parent, reward=reward,
                eligible=len(eligible), count=int(bool(eligible)))
    require(set(items(bonus["pool"])) == eligible, "Producer bonus pool includes owned, banned or scroll cards")
    inventory.add(SCROLL)
    paid = events(first, "RELIC_ACQUIRED", origin="scroll_bonus", player=seat)
    bonus_id = bonus["option"]
    require(len(paid) == int(bool(eligible)), "Repeated or missing bonus")
    if eligible:
        require(bonus_id in eligible and paid[0]["reward"] == reward and paid[0]["option"] == bonus_id,
                "Bonus outside owner's eligible pool")
        ordered(bonus, paid[0])
        inventory.add(bonus_id)
    else:
        require(bonus_id == "none", "Empty pool paid a bonus")
    notice = one(first, "SCROLL_NOTICE", player=seat, reward=reward, chest=parent, bonus=bonus_id)
    expected = "已获续铭_·_" + ("补领" + NAMES[bonus_id] if eligible else "没有可补领的铭物")
    require(notice["message"] == expected, "Visible receipt disagrees with actual reward")
    repeated = one(first, "CHOICE_INPUT_SYNC", source=seat, reward=reward, option=SCROLL, origin="ui",
                   accepted=1, reason="already_submitted")
    ordered(pick, bonus, notice, repeated)

    scroll_picks = events(first, "CHOICE_APPLIED", option=SCROLL, origin="ui")
    require(len(scroll_picks) == len({r["reward"] for r in scroll_picks}) == 2
            and {r["player"] for r in scroll_picks} == {"1", "2"} and len({r["tick"] for r in scroll_picks}) == 1
            and len({r["clock"] for r in scroll_picks}) == len({r["batch"] for r in scroll_picks}) == 1,
            "Missing two distinct parent awards on the same combat and selection ticks")
    require(len(events(first, "RELIC_SCROLL_BONUS")) == 2, "Unexpected extra bonus resolution")
    requests = events(first, "RELIC_SCROLL_CHEST")
    require(len(requests) == 2 and {r["reward"] for r in requests} == {r["reward"] for r in scroll_picks}
            and {r["chest"] for r in requests} == {parent}
            and {(r["accepted"], r["reason"]) for r in requests} == {("1", "reserved"), ("0", "duplicate_source")},
            "Physical extra entitlement did not deduplicate both valid claims")
    reservation = one(first, "CHEST_EXTRA_RESERVED", parent=parent, pending=1)
    ordered(reservation, one(first, "CHEST_SPAWN", id=extra))
    left = set(NAMES) - inventory - unavailable
    batch = "r1.chest." + extra
    if left:
        require(not full and seat == 2 and len(left) == 1, "Unexpected extra chest candidates")
        extra_offer = one(first, "CHOICE_OFFER", player=seat, kind="relic", batch=batch)
        panel = one(first, "SCROLL_PANEL", player=seat, stage="extra", parent=parent, source="extra", reward=extra_offer["reward"])
        require(items(panel["cards"]) == items(extra_offer["options"]) == sorted(left), "Extra chest filter mismatch")
        pick_extra = native_pick(first, seat, extra_offer["reward"])
        require(pick_extra["option"] in left, "Extra chest selection unavailable")
        one(first, "RELIC_ACQUIRED", player=seat, chest=extra, origin="choice", option=pick_extra["option"])
        inventory.add(pick_extra["option"])
    else:
        one(first, "CHOICE_UNAVAILABLE", player=seat, kind="relic", batch=batch)
        require(not events(first, "CHOICE_OFFER", player=seat, batch=batch)
                and not events(first, "RELIC_ACQUIRED", player=seat, chest=extra), "Empty seat received an extra reward")
        if full:
            require(not events(first, "CHOICE_OPEN", batch=batch), "Opened an all-empty extra panel")
        else:
            one(first, "SCROLL_PANEL", player=seat, stage="extra", parent=parent, source="extra", reward="none", cards="none")
    snapshot = one(first, "SCROLL_INVENTORY", stage="resolved", player=seat)
    collected = [r["option"] for r in events(first, "RELIC_ACQUIRED", player=seat)]
    require(set(items(snapshot["owned"])) == set(collected) == inventory and len(collected) == len(inventory),
            "Unexpected or duplicate inventory credit after replay/extra pickup")
    case(first, prefix, "no_chain")
    report = {"parent_cards": panels["parent"], "prior_candidates": panels, "bonus_pool": sorted(eligible),
              "bonus": bonus_id, "display_text": notice["message"].replace("_", " "), "extra_cards": sorted(left),
              "granted_round_one": collected, "scroll_reward": reward, "shared_combat_tick": int(scroll_picks[0]["tick"]),
              "selection_clock": {r["player"]: int(r["clock"]) for r in scroll_picks},
              "physical_round_one": naturals + [extra]}
    if full:
        case(later, prefix, "reset")
        case(later, prefix, "fresh_pool")
        require(case(later, prefix, f"old_round_{seat}")["reason"] == "wrong_round", "Stale reward accepted after restart")
        if not archived_short_restart:
            report.update(full_restart(later, seat))
            case(rows, prefix, "resumed")
            return report
        physical_round(later, 2, ["ob014_1"])
        panel = one(later, "SCROLL_PANEL", player=seat, stage="fresh", source="natural", parent="none", chest="ob014_1")
        fresh = items(panel["cards"])
        offered = one(later, "CHOICE_OFFER", player=seat, reward=panel["reward"])
        require(fresh == sorted(set(fresh)) and len(fresh) == 3 and set(fresh) <= CATALOG
                and offered["options"] == panel["cards"], "Fresh expedition candidates invalid")
        chosen = native_pick(later, seat, panel["reward"])
        require(chosen["option"] in fresh and chosen["option"] != SCROLL and len(events(later, "RELIC_ACQUIRED", player=seat)) == 1
                and not events(later, "CHEST_EXTRA_RESERVED"), "New expedition inherited an old extra award")
        report["fresh_cards"] = fresh
        report["physical_round_two"] = ["ob014_1"]
    case(rows, prefix, "resumed")
    return report


def verify(folder, suite, archived_short_restart=False):
    folder = Path(folder)
    full = suite == "scrollempty"
    logs = sorted(folder.glob("lua_player??_*.log"))
    require(len(logs) == 2, "Two native client logs required")
    owners, prior = {}, None
    prefix = suite.upper()
    for seat, path in enumerate(logs, 1):
        rows = load(path, prefix)
        require(rows[0]["run"] == folder.name and rows[0]["client"] == str(seat), "Mixed room/seat")
        peers = [one(rows, "PEER", round=1, source=p)["token"] for p in (1, 2)]
        require(len(set(peers)) == 2, "Missing two independent accounts")
        sessions = [one(rows, "READY", round=number, players=2, roster="1,2")["session"]
                    for number in range(1, 3 if full else 2)]
        require(len(set(sessions)) == 1, "Expedition restart changed the Y3 session")
        end = one(rows, prefix + "_END", owners=2, failures=0)
        cases = events(rows, prefix + "_CASE")
        require(len(cases) == int(end["cases"]) and all(r["pass"] == "1" for r in cases), "Incomplete native cases")
        owners[seat] = verify_owner(rows, seat, full, archived_short_restart)
        sync = [{k: v for k, v in r.items() if k not in ("client", "_index")} for r in rows
                if r["event"] in SHARED | {prefix + "_CASE", prefix + "_END"}]
        require(prior is None or prior == sync, "Authoritative event sequences disagree")
        prior = sync
    round_totals = {}
    for number in sorted({r["round"] for r in events(rows, "CHEST_SPAWN")}):
        subset = [r for r in rows if r["round"] == number]
        round_totals[number] = {
            "natural_chests": len(events(subset, "CHEST_SPAWN", source="natural")),
            "extra_chests": len(events(subset, "CHEST_SPAWN", source="extra")),
            "scroll_choices": len(events(subset, "CHOICE_APPLIED", option=SCROLL)),
            "bonus_grants": len(events(subset, "RELIC_ACQUIRED", origin="scroll_bonus")),
            "replayed_scroll_receipts": len(events(subset, "CHOICE_INPUT_SYNC", option=SCROLL, reason="already_submitted")),
            "all_relic_grants": len(events(subset, "RELIC_ACQUIRED")),
        }
    return {"passed": True, "room": folder.name, "suite": suite, "cases_per_seat": len(cases),
            "matching_events": len(sync), "round_totals": round_totals, "owners": owners}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("scrollpair", "scrollempty"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--archived-short-restart", action="store_true",
                        help="Validate the historical empty-room fixture that stopped after its first post-restart chest.")
    args = parser.parse_args()
    output = json.dumps(verify(args.folder, args.suite, args.archived_short_restart), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")
    print(output)

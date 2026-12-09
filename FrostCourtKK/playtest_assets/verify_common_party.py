"""Reconcile native owner clicks, per-seat effects and the shared ledger across one party."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from verify_common_party_combat import verify_combat
from verify_common_party_pickups import verify_pickups
from verify_piercing import read_native_rows, require


SYNC = {"ROLE_SELECT", "CHOICE_APPLIED", "CHOICE_INPUT_SYNC", "XP_TEAM",
        "COMMONPARTY_CARD", "COMMONPARTY_DAMAGE", "COMMONPARTY_SPEED", "PARTY_RANGE",
        "PARTY_CONTEST", "PARTY_XP", "PARTY_XP_SUMMARY", "COMMONPARTY_END"}


def inspect_room(folder, count):
    require(count in (2, 3, 4), "Expected a multiplayer room")
    logs = sorted(folder.glob("lua_player??_*.log"))
    require(len(logs) == count, "Wrong number of native clients")
    target_owners = {"UG_006": 1, "UG_005": 2, "UG_011": 1 if count == 2 else 3,
                     "UG_012": 4 if count == 4 else 2}
    panels, reference = [], None
    for seat, log in enumerate(logs, 1):
        require(log.name.startswith(f"lua_player{seat:02}_"), "Missing seat log")
        events = read_native_rows(log, folder.name)
        groups = defaultdict(list)
        for index, event in enumerate(events):
            groups[event["event"]].append((index, event))
        endings = [e for _, e in groups["COMMONPARTY_END"]]
        require(len(endings) == 1 and endings[0]["failures"] == "0" and
                int(endings[0]["owners"]) == count and int(endings[0]["client"]) == seat, "Incomplete room")
        cards = {i: {} for i in range(1, count+1)}
        awards = {e["reward"]: e for _, e in groups["CHOICE_APPLIED"]}
        syncs = {e["reward"]: e for _, e in groups["CHOICE_INPUT_SYNC"] if e["accepted"] == "1"}
        offers = {e["reward"]: e for _, e in groups["CHOICE_OFFER"]}
        require(len(awards) == len(groups["CHOICE_APPLIED"]) == len(groups["COMMONPARTY_CARD"])
                == len(syncs) == sum(e["accepted"] == "1" for _, e in groups["CHOICE_INPUT_SYNC"]), "Duplicate or missing award")
        for _, sel in groups["COMMONPARTY_CARD"]:
            who, option, reward = int(sel["player"]), sel["option"], sel["reward"]
            offer, award, sync = offers[reward], awards[reward], syncs[reward]
            require(offer["options"].split(",")[int(sel["slot"])-1] == option
                    and award["option"] == sync["option"] == option
                    and award["batch"] == sync["batch"] == sel["batch"] == offer["batch"]
                    and offer["player"] == award["player"] == sync["source"] == str(who)
                    and award["origin"] == sync["origin"] == "ui", "Wrong card, owner or input source")
            if option in target_owners:
                require(who == target_owners[option] and option not in cards[who] and
                        award["tier"] == sel["tier"] and float(award["delta"]) == float(sel["delta"]) > 0,
                        "Incorrect or extra target card")
                cards[who][option] = int(sel["delta"])
        require(all(option in cards[owner] for option,owner in target_owners.items()), "Missing target selection")
        local_ui = {}
        for index, panel in groups["COMMONPARTY_PANEL"]:
            reward = panel["reward"]
            require(int(panel["player"]) == seat and reward not in local_ui, "Panel not local to seat")
            sent = [(i,e) for i,e in groups["CHOICE_INPUT_SENT"] if e["reward"] == reward]
            require(len(sent) == 1 and sent[0][1]["source"] == str(seat) and
                    sent[0][1]["option"] == panel["option"] == awards[reward]["option"], "Wrong native sender")
            touches = [e for i,e in groups["CHOICE_NATIVE_PROBE"] if index < i < sent[0][0]]
            require(any(e["source"] == str(seat) and e["button"] == e["resolved"] and e["touch"] == "0"
                        for e in touches), "Missing native control handle for UI event")
            local_ui[reward] = panel["option"]
        require(set(local_ui) == {r for r,e in awards.items() if int(e["player"]) == seat}, "Missing owner UI")
        sync = [{k:v for k,v in e.items() if k != "client"} for e in events if e["event"] in SYNC]
        combat, pickups = verify_combat(events,count,cards), verify_pickups(events,count,cards)
        if reference is None:
            reference = sync
            report = {"run": folder.name, "clients": count, "target_cards": cards,
                      "combat": combat, "pickups": pickups, "synced_events": len(sync),
                      "native_cases_per_client": int(endings[0]["cases"]),
                      "synced_event_counts": dict(Counter(e["event"] for e in sync))}
        else:
            require(reference == sync and combat == report["combat"] and pickups == report["pickups"],
                    f"Different outcomes on client {seat}")
        panels.append(len(local_ui))
    report["native_ui_selections_per_owner"] = panels
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("players", type=int)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = json.dumps(inspect_room(args.folder, args.players), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(result+"\n", encoding="utf-8")
    else:
        print(result)

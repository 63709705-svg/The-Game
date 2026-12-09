"""Check the BLD-07 reroll policy in two fresh native two-player rooms."""
import argparse
import json
from pathlib import Path

from verify_build import load
from verify_card_actions import verify as verify_pin
from verify_event_pin import verify as verify_event
from verify_imprint import events, one, ordered, require


def passed_case(rows, prefix, name, **criteria):
    return one([r for r in rows if r.get("name") == name], prefix + "_CASE", **{"pass": 1}, **criteria)


def verify(event_room, pin_room):
    event_result = verify_event(event_room, "eventpinpair")
    pin_result = verify_pin(pin_room, "pin")
    event_checks = {}
    for seat, path in enumerate(sorted(event_room.glob("lua_player??_*.log")), 1):
        rows = load(path, "EVENTPINPAIR")
        refreshed = one(rows, "EVENT_PIN_PANEL", stage="refreshed", seat=seat)
        fallback = one(rows, "EVENT_PIN_PANEL", stage="fallback", seat=seat)
        first, replay = [passed_case(rows, "EVENTPINPAIR", f"denied_imprint_redraw_{i}",
                                     reason="wrong_kind") for i in (1, 2)]
        denied = passed_case(rows, "EVENTPINPAIR", "denied_event_fallback_redraw",
                             reason="wrong_kind", option="UG_009")
        release = one(rows, "CHOICE_PIN_RELEASED", player=1)
        ordered(refreshed, first, replay, release, fallback, denied)
        require(all(first[k] == replay[k] for k in ("options", "rev", "fixed", "slot")),
                "Duplicated request changed the hand")
        if seat == 1:
            require(first["options"] == refreshed["ids"] and first["rev"] == refreshed["rev"]
                    and first["fixed"] == refreshed["fixed"] and first["slot"] == refreshed["slot"]
                    and denied["rev"] == fallback["rev"], "Denied requests altered the owner's offer")
        require(not events(rows, "CHOICE_REROLLED"), "A disabled reward debited a reroll")
        event_checks[str(seat)] = {"fixed": first["fixed"], "imprint_revision": int(first["rev"]),
                                   "fallback_revision": int(denied["rev"])}

    positions = []
    for seat, path in enumerate(sorted(pin_room.glob("lua_player??_*.log")), 1):
        rows = load(path, "PIN")
        banished = one(rows, "CHOICE_BANISHED", player=1, before=1, after=0)
        draws = events(rows, "CHOICE_REROLLED", player=1)
        replay = one(rows, "CHOICE_REROLL_SYNC", source=1, accepted=0, reason="stale_offer")
        require(len(draws) == 2 and all(banished["option"] not in r["options"].split(",") for r in draws),
                "A redraw returned an excluded card")
        ordered(banished, draws[0], replay, draws[1])
        for stage in ("locked", "shrunk", "redraw1", "redraw2"):
            passed_case(rows, "PIN", f"position_{stage}", owners=2)
        if seat == 1:
            panels = [one(rows, "PIN_POSITION", stage=stage, seat=1) for stage in
                      ("locked", "shrunk", "redraw1", "redraw2")]
            ordered(*panels)
            initial = panels[0]
            require(int(initial["slot"]) >= 2 and initial["blocked"] == banished["option"],
                    "No earlier slot was excluded")
            require([int(p["count"]) for p in panels] == [3, 2, 3, 3]
                    and [int(p["remaining"]) for p in panels] == [2, 2, 1, 0], "Wrong card count or balance")
            for p in panels:
                require(all(p[k] == initial[k] for k in ("slot", "tier", "option", "blocked"))
                        and all(abs(float(p[k]) - float(initial[k])) <= .1 for k in ("x", "y")),
                        "Pinned card moved or changed rarity")
                positions.append({k: p[k] for k in ("stage", "count", "slot", "option", "tier", "blocked", "x", "y", "remaining")})
    return {"passed": True, "event_room": event_result["room"], "event_cases_per_seat": event_result["cases_per_seat"],
            "event_checks": event_checks, "pin_room": pin_result["room"], "pin_cases_per_seat": pin_result["cases_per_seat"],
            "pin_positions": positions}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event_room", type=Path)
    parser.add_argument("pin_room", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = json.dumps(verify(args.event_room, args.pin_room), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(report + "\n", encoding="utf-8")
    print(report)

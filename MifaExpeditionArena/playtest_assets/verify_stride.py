"""Reconcile RL_017 party eligibility, native chest awards, both owners' speed layers and real walking."""
import argparse
import json
from math import hypot, isclose
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_relic_chests import native_pick
from verify_relic_catalog import RELIC_ORDER, catalog
from verify_renewal_scroll import NAMES, items


SCROLL, STRIDE, SHARD = "RL_016", "RL_017", "RL_018"
LIVE_NAMES = {**NAMES, SHARD: "拾屑回生"}
CURRENT_NAMES = {**LIVE_NAMES, "RL_019": "负甲锋", "RL_020": "定期奇遇", "RL_022": "静候疾行", "RL_023": "背水甲", "RL_024": "暴击回流", "RL_001": "调律余势", "RL_002": "定息", "RL_003": "危步", "RL_006": "蓄运", "RL_007": "共饮", "RL_008": "余露", "RL_009": "避伤回息", "RL_010": "惊步", "RL_011": "援手之力", "RL_012": "履约回响", "RL_013": "险中求知", "RL_015": "素炼"}
SHARED = set("""READY PEER CHEST_SPAWN CHEST_END RELIC_CHEST_QUEUED RELIC_REWARD_QUEUED RELIC_POOL CHOICE_OFFER
CHOICE_APPLIED CHOICE_UNAVAILABLE RELIC_SCROLL_BONUS RELIC_SCROLL_CHEST RELIC_ACQUIRED
CHOICE_INPUT_SYNC DUO_STRIDE_TRIGGER DUO_STRIDE_SPEED STRIDE_NATIVE STRIDE_WALK STRIDE_ROAD_BASE
STRIDE_KEY_FIXTURE_CARD STRIDE_KEY_WALK STRIDE_CATALOG INPUT""".split())


def catalog_order(cards):
    return [card for card in RELIC_ORDER if card in cards]


def chest(rows, seat, size, name, legal):
    source = "extra" if name.endswith("_extra") else "natural"
    spawn = one(rows, "CHEST_SPAWN", source=source, id=name)
    opened = one(rows, "CHEST_END", source=source, id=name, outcome="opened")
    batch = one(rows, "RELIC_CHEST_QUEUED", source=source, chest=name)
    ent = one(rows, "RELIC_REWARD_QUEUED", player=seat, chest=name, batch=batch["batch"])
    pool = one(rows, "RELIC_POOL", player=seat, chest=name, source=source, seats=size, reward=ent["reward"])
    visible = items(pool["options"])
    require(items(pool["pool"]) == catalog_order(legal) and visible == catalog_order(visible)
            and set(visible) <= legal and len(visible) == min(3, len(legal)), "Full relic eligibility or sampling mismatch")
    ordered(spawn, opened, batch, ent, pool)
    if not legal:
        one(rows, "CHOICE_UNAVAILABLE", kind="relic", player=seat, reward=ent["reward"])
        require(not events(rows, "CHOICE_OPEN", batch=ent["batch"]) and not events(rows, "RELIC_ACQUIRED", chest=name), "Empty box paid")
        return None
    panel = one(rows, "STRIDE_PANEL", player=seat, chest=name, source=source, reward=ent["reward"])
    require(panel["cards"] == pool["options"], "Owner's real panel differs from authoritative pool")
    pick = native_pick(rows, seat, ent["reward"])
    gained = one(rows, "RELIC_ACQUIRED", player=seat, origin="choice", chest=name, reward=ent["reward"], option=pick["option"])
    require(pick["option"] in visible, "Native choice absent from panel")
    ordered(pool, panel, pick, gained)
    return pick["option"]


def solo(rows, ordinary):
    legal = ordinary | {SCROLL}
    held = set()
    parent_number = min(4, len(ordinary)-1)
    for n in range(1, parent_number):
        picked = chest(rows, 1, 1, f"ob014_{n}", legal - held)
        require(picked in ordinary - held, "An ordinary prerequisite was not actually collected")
        held.add(picked)
    parent = f"ob014_{parent_number}"
    require(chest(rows, 1, 1, parent, legal - held) == SCROLL, "No native scroll purchase")
    pool = ordinary - held
    bonus = one(rows, "RELIC_SCROLL_BONUS", chest=parent, player=1, eligible=len(pool), count=1, seats=1)
    picked = bonus["option"]
    require(items(bonus["pool"]) == catalog_order(pool) and picked in pool, "Team relic leaked into the real solo bonus pool")
    one(rows, "RELIC_ACQUIRED", player=1, origin="scroll_bonus", reward=bonus["reward"], option=picked)
    one(rows, "STRIDE_BONUS_NOTICE", message="已获续铭_·_补领" + CURRENT_NAMES[picked])
    extra_pool = pool - {picked}
    extra = chest(rows, 1, 1, parent + "_extra", extra_pool)
    extra_empty_verified = len(ordinary) <= 4
    if extra_empty_verified:
        chest(rows, 1, 1, f"ob014_{len(ordinary)}", set())
    else:
        require(len(events(rows, "CHEST_SPAWN", source="natural")) == 4, "Expedition supports four natural chests")
    all_items = [r["option"] for r in events(rows, "RELIC_ACQUIRED")]
    expected = held | {SCROLL, picked, extra}
    require(len(all_items) == len(expected) == min(6, len(legal)) and set(all_items) == expected <= legal
            and not events(rows, "DUO_STRIDE_TRIGGER"), "Unexpected solo reward or speed trigger")
    report = {"natural_eligible": sorted(legal), "bonus_eligible": sorted(pool), "bonus": picked,
              "extra_eligible": sorted(extra_pool), "extra_award": extra, "earned": all_items}
    if extra_empty_verified:
        report["final_natural_eligible"] = []
    else:
        report["remaining_after_fourth_natural_and_extra"] = sorted(legal - set(all_items))
    return report


def key_walks(rows, seat, baseline, trigger):
    cards = events(rows, "STRIDE_KEY_FIXTURE_CARD", seat=seat)
    require(len(cards) == 4, "Incorrect number of legal high-speed setup cards")
    expected = baseline
    for index, r in enumerate(cards, 1):
        require(r["option"] == "UG_005" and int(r["n"]) == index and int(r["tier"]) == 3 and int(r["delta"]) == 18
                and isclose(float(r["speed_before"]), expected, abs_tol=.05), "Invalid speed card precondition")
        expected += baseline * .18
        require(isclose(float(r["speed_after"]), expected, abs_tol=.05), "Speed card did not change native speed")
    high_tick = int(trigger["tick"])
    one(rows, "PARTNER_SPRINT_NOTICE", owner=1, ally=2, viewer=seat, tick=high_tick)
    directions = events(rows, "INPUT", player=seat, source="injected")
    require(len(directions)==6, "Missing or repeated synchronized W input")
    previous_sequence = 0
    result = {}
    for i, (stage, factor) in enumerate((("stacked", 1), ("boosted", 1.25), ("restored", 1))):
        down, up = directions[2*i:2*i+2]
        edge = one(rows,"STRIDE_KEY_EDGE",stage=stage,seat=seat,key="W",down=1)
        release = one(rows,"STRIDE_KEY_EDGE",stage=stage,seat=seat,key="W",down=0)
        r = one(rows,"STRIDE_KEY_WALK",stage=stage,seat=seat,ticks=20)
        require(int(down["seq"])>previous_sequence and int(up["seq"])>int(down["seq"])
                and (down["mask"], down["dx"], down["dy"], up["mask"]) == ("1","0","1","0"), "Invalid W input ingress")
        previous_sequence = int(up["seq"])
        ordered(edge, down, r, release, up)
        start, finish = int(r["from"]), int(r["tick"])
        require(int(down["tick"]) < start and finish == start+20 and finish <= int(up["tick"]), "Input did not span all 20 ticks")
        speed = float(r["speed"])
        dx, dy = float(r["x2"])-float(r["x1"]), float(r["y2"])-float(r["y1"])
        distance = hypot(dx, dy)
        require(float(r["road"]) == 0 and isclose(float(r["stride"]), expected*(factor-1), abs_tol=.05)
                and isclose(speed, expected*factor, abs_tol=.05) and isclose(float(r["cm"]), distance, abs_tol=.005)
                and isclose(distance/speed, 1, abs_tol=.035), "High-speed keyboard travel capped or mixed with road")
        if stage == "boosted":
            require(speed >= 400 and high_tick <= start < finish < high_tick+100, "No sustained boosted interval above the old cap")
        if stage == "restored":
            require(start >= high_tick+100, "Movement did not return to stacked baseline after expiry")
        result[stage] = {"speed":speed, "actual_cm":round(distance,3), "sample_ticks":20, "input_sequence":int(down["seq"])}
    return result


def pair(rows, seat, archived_direct_walk, ordinary):
    catalog = ordinary | {STRIDE, SCROLL}
    held = set()
    boxes = events(rows, "CHEST_SPAWN")
    require(1 <= len(boxes) <= min(4, len(catalog)-2), "Unexpected number of ordinary chests before acquiring stride")
    for index, box in enumerate(boxes, 1):
        name = f"ob014_{index}"
        require(box["source"] == "natural" and box["id"] == name, "Stride must be collected in an ordinary field chest")
        picked = chest(rows, seat, 2, name, catalog - held)
        require(picked != SCROLL, "Additional source obscured the acquisition")
        held.add(picked)
    paid = one(rows, "RELIC_ACQUIRED", option=STRIDE, origin="choice")
    require(paid["player"] == "1" and ((STRIDE in held) == (seat == 1)), "Both heroes must benefit from only one owner's relic")
    triggers = events(rows, "DUO_STRIDE_TRIGGER")
    total = 2 if archived_direct_walk else 3
    require(len(triggers) == total, "Unexpected proc count after repeated re-entry")
    t = int(triggers[0]["tick"])
    for trigger, tick in zip(triggers, (t, t + 200)):
        require(trigger["owner"] == "1" and trigger["ally"] == "2" and int(trigger["tick"]) == tick
                and int(trigger["expires"]) == tick + 100 and int(trigger["ready_at"]) == tick + 200
                and isclose(float(trigger["distance"]), 120, abs_tol=.05), "Incorrect contact or effective tick window")
        one(rows, "PARTNER_SPRINT_NOTICE", viewer=seat, owner=1, ally=2, tick=tick)
    require(len(events(rows, "PARTNER_SPRINT_NOTICE")) == total, "Local sprint notification went to another seat or repeated")
    onroad = one(rows, "STRIDE_ROAD_BASE", seat=seat)
    flat = one(rows, "STRIDE_NATIVE", stage="off_road", seat=seat)
    baseline = float(flat["speed"])
    require(baseline > 0 and float(onroad["road"]) > 0 and float(onroad["stride"]) == 0
            and isclose(float(onroad["speed"]), baseline + float(onroad["road"]), abs_tol=.1), "Road and relic baseline mixed")
    checks = (("trigger", 0, 1.25, 120), ("early_reentry", 60, 1.25, 120),
              ("last_active", 99, 1.25, 120), ("expired", 100, 1, 120),
              ("late_reentry", 198, 1, 120), ("last_cooldown", 199, 1, 121),
              ("retrigger", 200, 1.25, 120), ("second_last_active", 299, 1.25, 120), ("second_expired", 300, 1, 120))
    outside = one(rows, "STRIDE_NATIVE", stage="outside", seat=seat)
    require(isclose(float(outside["distance"]), 121, abs_tol=.05) and float(outside["stride"]) == 0, "Outside contact precondition")
    sample = {}
    for label, offset, factor, distance in checks:
        r = one(rows, "STRIDE_NATIVE", stage=label, seat=seat, tick=t+offset)
        speed = float(r["speed"])
        require(float(r["road"]) == 0 and isclose(speed, baseline * factor, abs_tol=.1)
                and isclose(float(r["stride"]), (factor - 1) * baseline, abs_tol=.1)
                and isclose(float(r["distance"]), distance, abs_tol=.05), "Wrong native speed/contact at " + label)
        expires = (t + 100 if offset < 100 else t + 300) if factor > 1 else 0
        require(int(r["expires"]) == expires and int(r["ready"]) == ((t + (200 if offset < 200 else 400)) if seat == 1 else 0),
                "Re-entry refreshed a timer or transferred ownership")
        sample[label] = speed
    walks = {}
    for label, factor in (("baseline", 1), ("boosted", 1.25), ("restored", 1)):
        r = one(rows, "STRIDE_WALK", stage=label, seat=seat, ticks=20)
        dx, dy = float(r["x2"]) - float(r["x1"]), float(r["y2"]) - float(r["y1"])
        cm = hypot(dx, dy)
        require(dx>0 and abs(dy)<2 and int(r["tick"]) - int(r["start"]) == 20 and float(r["road"]) == 0
                and isclose(float(r["cm"]), cm, abs_tol=.005) and isclose(float(r["speed"]), baseline * factor, abs_tol=.1)
                and isclose(cm, baseline * factor, rel_tol=.055), "Native movement did not apply expected speed")
        walks[label] = round(cm, 3)
    require(isclose(walks["boosted"] / walks["baseline"], 1.25, abs_tol=.06)
            and isclose(walks["restored"] / walks["baseline"], 1, abs_tol=.06), "Measured displacement ratio disagrees")
    report = {"earned": sorted(held), "native_flat_speed": baseline, "native_road_speed": float(onroad["speed"]),
            "contact_ticks": [t, t+200], "native_speed_samples": sample, "actual_centimeters_per_20_ticks": walks,
            "owner_screen_notifications": total}
    if not archived_direct_walk:
        require(int(triggers[2]["tick"]) >= t+400, "Third contact happened before the owner's cooldown")
        report["high_speed_contact_tick"] = int(triggers[2]["tick"])
        report["high_speed_key_samples"] = key_walks(rows, seat, baseline, triggers[2])
        report["high_speed_setup"] = {"card":"UG_005", "tier":3, "count":4, "total_move_percent":72,
                                      "input":"local W key edges via synchronized movement intents"}
    return report


def verify(folder, suite, archived_direct_walk=False):
    folder = Path(folder)
    size = 1 if suite == "stridesolo" else 2
    logs = sorted(folder.glob("lua_player??_*.log"))
    require(len(logs) == size, "Wrong number of independent native player logs")
    prior, owners = None, {}
    for seat, path in enumerate(logs, 1):
        rows = load(path, suite.upper())
        require(rows[0]["run"] == folder.name and rows[0]["client"] == str(seat) and not events(rows, "CHEST_FIXTURE_POOL"),
                "Mixed room, player or reference catalog")
        one(rows, "READY", players=size, roster="1" if size == 1 else "1,2")
        for source in range(1, size + 1):
            one(rows, "PEER", source=source)
        end = one(rows, suite.upper()+"_END", owners=size, failures=0)
        cases = events(rows, suite.upper()+"_CASE")
        require(len(cases) == int(end["cases"]) and all(r["pass"] == "1" for r in cases), "Missing native case")
        ordinary = catalog(rows, "STRIDE_CATALOG", 5, size) - {SCROLL, STRIDE}
        owners[seat] = solo(rows, ordinary) if size == 1 else pair(rows, seat, archived_direct_walk, ordinary)
        sync = [{k:v for k,v in r.items() if k not in {"_index", "client"}} for r in rows
                if r["event"] in SHARED | {suite.upper()+"_CASE", suite.upper()+"_END"}]
        require(prior is None or prior == sync, "Clients disagree on authoritative combat or rewards")
        prior = sync
    return {"passed": True, "room": folder.name, "suite": suite, "cases_per_seat": len(cases),
            "authoritative_events": len(sync), "owners": owners}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("suite", choices=("stridesolo", "stridepair"))
    ap.add_argument("folder", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--archived-direct-walk", action="store_true",
                    help="Validate the original two-contact native room, before the extra high-speed W-key stage.")
    args = ap.parse_args()
    output = json.dumps(verify(args.folder, args.suite, args.archived_direct_walk), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")
    print(output)

"""Check independent native Y3 logs from one -CheckImprint room (one to four owners)."""
import argparse
import json
import re
import sys
from itertools import zip_longest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_choices import events, one, require


SHARED = set("""
READY HERO SEAL_OPEN SEAL_SPAWN SEAL_BREAK SEAL_REMOVED SEAL_END XP_ORB_DROP XP_PICKUP XP_TEAM XP_LEVEL
XP_REWARD_QUEUED SEAL_REWARD_QUEUED CHOICE_OPEN CHOICE_APPLIED CHOICE_INPUT_SYNC CHOICE_CLOSE CHOICE_WORLD
CAST_COMMITTED BURST_QUEUED BURST_CANCEL SHOT_CANCEL SPELL_CONTACT HIT_RESOLVED DAMAGE_APPLIED UNIT_DIED
TRAINING_LOCK IMPRINT_END
""".split())


def ordered(*rows):
    require(all(a["_index"] < b["_index"] for a, b in zip(rows, rows[1:])),
            "Wrong event order: " + " < ".join(r["event"] for r in rows))


def read(path):
    rows = []
    for index, line in enumerate(path.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1):
        require("[error]" not in line.lower() and "stack traceback:" not in line.lower(), f"Lua error in {path.name}:{index}")
        if "[MIFA] " in line:
            fields = re.findall(r"(\w+)=([^\s]+)", line.split("[MIFA] ", 1)[1])
            row = dict(fields)
            row["_index"] = index
            rows.append(row)
    require(rows and len({r["client"] for r in rows}) == len({r["run"] for r in rows}) == 1, "Empty or mixed client log")
    require(not events(rows, "IMPRINT_ERROR") and not events(rows, "IMPRINT_PROBE_ERROR"), "Imprint check recorded an error")
    ending = one(rows, "IMPRINT_END", failures=0)
    return rows[0]["client"], [r for r in rows if r["_index"] <= ending["_index"]]


def fixture(rows, label):
    return one([r for r in rows if r.get("name") == label], "IMPRINT_CASE", **{"pass": 1})


def spell(rows, cast, relation, source_alive=1):
    key, source, target = cast["key"], cast["source"], cast["target"]
    contact = one(rows, "SPELL_CONTACT", cast=cast["cast"], source=source, target=target, aim=target, relation=relation)
    resolved = one(rows, "HIT_RESOLVED", key=key, cast=cast["cast"], target=target, source=source, source_alive=source_alive)
    hit = one(rows, "DAMAGE_APPLIED", key=key, cast=cast["cast"], target=target, source=source, kind="spell", relation=relation)
    ordered(cast, contact, resolved, hit)
    prior, damage, actual = float(hit["before"]), float(cast["damage"]), float(hit["actual"])
    require(int(cast["tick"]) < int(contact["tick"]) and contact["tick"] == resolved["tick"] == hit["tick"]
            and abs(max(0, prior-damage)-actual) < .015 and float(hit["after"]) == actual
            and abs(prior-actual-float(hit["amount"])) < .015, f"Missed native HP change {key}")
    return hit


def seal_and_rewards(rows, seats):
    roster = ",".join(seats)
    spawn = events(rows, "SEAL_SPAWN", object="OB_009", tick=400)
    breaks = events(rows, "SEAL_BREAK")
    require(len(spawn) == len(breaks) == 3 and [r["left"] for r in breaks] == ["2","1","0"]
            and len({s["unit"] for s in spawn}) == len({s["actor"] for s in spawn}) == 3, "Wrong native seal population or count")
    for slot, s in enumerate(spawn, 1):
        actor = s["actor"]
        receipt = one(breaks, "SEAL_BREAK", actor=actor, slot=slot)
        require(not events(rows, "XP_ORB_DROP", source=actor), "Seal granted ordinary monster XP")
        hit = spell(rows, one(rows, "CAST_COMMITTED", key=receipt["cast"], target=actor, shots=1), "objective")
        removed = one(rows, "SEAL_REMOVED", target=actor, reason="destroyed", tick=hit["tick"])
        ordered(s, hit, removed, receipt)
        require(float(hit["after"]) == 0 and hit["tick"] == receipt["tick"], "Seal destruction lacks native lethal hit")
    if len(seats) > 1:
        first = breaks[0]
        cast = one(rows, "CAST_COMMITTED", key=first["cast"], source=1)
        peer = one(rows, "CAST_COMMITTED", target=first["actor"], source=2, tick=cast["tick"])
        cancel = one(rows, "SHOT_CANCEL", key=peer["key"], reason="target_dead", tick=first["tick"])
        ordered(cast, peer, first, cancel)
        require(not events(rows, "DAMAGE_APPLIED", key=peer["key"]), "Concurrent cast damaged a destroyed statue")
    success = one(rows, "SEAL_END", id="EV_002", outcome="success", left=0)
    ordered(breaks[-1], success)
    tick = success["tick"]
    level = one(rows, "XP_LEVEL", level=2, tick=tick)
    require(breaks[-1]["tick"] == tick and int(tick) < 2200, "Imprint and upgrade did not coincide")
    pickups = events(rows, "XP_PICKUP", tick=tick)
    require(len(pickups) == 2 and {p["amount"] for p in pickups} == {"4","6"}, "Missing both same-tick pickups")
    for pickup in pickups:
        drop = one(rows, "XP_ORB_DROP", id=pickup["id"], amount=pickup["amount"])
        death = one(rows, "UNIT_DIED", target=drop["source"], team="enemy")
        credit = one(rows, "XP_TEAM", id=pickup["id"], player=pickup["player"], gained=pickup["amount"], tick=tick)
        ordered(death, drop, pickup, credit)
    require({int(r["total"]) for r in events(rows, "XP_TEAM", tick=tick)} in ({4,10},{6,10}),
            "Two real pickups must increase shared XP to exactly ten")
    rewards = events(rows, "SEAL_REWARD_QUEUED")
    require(len(rewards) == len(seats) and {r["player"] for r in rewards} == set(seats)
            and len({r["batch"] for r in rewards}) == 1, "Event queue omitted or duplicated an owner")
    event_batch, level_batch = rewards[0]["batch"], level["batch"]
    upgrade_open = one(rows, "CHOICE_OPEN", batch=level_batch, seats=roster)
    upgrade_close = one(rows, "CHOICE_CLOSE", batch=level_batch)
    event_open = one(rows, "CHOICE_OPEN", batch=event_batch, seats=roster)
    event_close = one(rows, "CHOICE_CLOSE", batch=event_batch)
    ordered(level, upgrade_open, upgrade_close, event_open, event_close)
    require(all(r["tick"] == tick for r in [upgrade_open, upgrade_close, event_open, event_close]), "Reward UI advanced battle time")
    owners = {}
    for owner in seats:
        ug = one(rows, "XP_REWARD_QUEUED", player=owner, batch=level_batch, tick=tick)
        ev = one(rewards, "SEAL_REWARD_QUEUED", player=owner, tick=tick)
        ordered(ug, ev)
        ordered(success, ev, event_open)
        opts = ["UG_006","UG_007","UG_008"]
        opt = opts[(int(owner)-1) % len(opts)]
        up = one(rows, "CHOICE_APPLIED", player=owner, batch=level_batch, reward=ug["reward"], option=opt, origin="ui")
        event = one(rows, "CHOICE_APPLIED", player=owner, batch=event_batch, reward=ev["reward"], option="AU_007", origin="ui", rank=1)
        ordered(upgrade_open, up, upgrade_close, event_open, event, event_close)
        require(float(event["before"]) == 1 and float(event["after"]) == 2 and int(ug["seq"])+1 == int(ev["seq"]),
                "Bad projectile count change or reward sequence")
        keys = dict(batch=event_batch, reward=ev["reward"], option="AU_007", source=owner, origin="ui", accepted=1)
        ack = one(rows, "CHOICE_INPUT_SYNC", reason="applied", **keys)
        replay = one(rows, "CHOICE_INPUT_SYNC", reason="already_submitted", **keys)
        ordered(event, ack, replay)
        ordered(event_close, replay)
        one(rows, "CHOICE_INPUT_SYNC", batch=level_batch, reward=ug["reward"], option=opt, source=owner, origin="ui", accepted=1, reason="applied")
        fixture(rows, "one_rank_P"+owner)
        owners[owner] = {"upgrade": opt, "reward": ev["reward"], "seq": int(ev["seq"]), "imprint_rank": 1}
    require(len(events(rows, "CHOICE_APPLIED", option="AU_007")) == len(seats)
            and len(events(rows, "CHOICE_INPUT_SYNC", option="AU_007")) == 2*len(seats), "Wrong imprint application/replay count")
    return int(tick), owners, level_batch, event_batch


def native_input(rows, owner, level, imprint, option):
    buttons = events(rows, "CHOICE_NATIVE_PROBE")
    sent = events(rows, "CHOICE_INPUT_SENT")
    require(len(buttons) == len(sent) == 2 and all(r["source"] == owner for r in buttons+sent), "Expected two local owner's clicks")
    for probe, request, batch, selected in zip(buttons, sent, (level,imprint), (option,"AU_007")):
        applied = one(rows, "CHOICE_APPLIED", player=owner, reward=request["reward"], batch=batch, option=selected)
        ordered(probe, request, applied)
        require(probe["touch"] == "0" and probe["button"] == probe["resolved"] and probe["resolved"] not in {"0","nil"}
                and probe["path"] and request["batch"] == batch and request["option"] == selected
                and request["origin"] == "ui", "The owner's native button did not submit this reward")


def bursts(rows):
    pair = fixture(rows, "burst_native_effect_and_gap")
    source, group = pair["source"], pair["burst"]
    first = one(rows, "CAST_COMMITTED", burst=group, shot=1, source=source, shots=2)
    second = one(rows, "CAST_COMMITTED", burst=group, shot=2, source=source, shots=2)
    require(first["key"] == pair["first"] and second["key"] == pair["second"] and first["key"] != second["key"]
            and first["fx"] == second["fx"] == pair["fx"] == one(rows, "READY")["fx"]
            and all(first[k] == second[k] for k in ("source","damage","scale","radius","target")), "Second spell lost first-shot template or stats")
    queued = one(rows, "BURST_QUEUED", source=source, burst=group, due=second["tick"])
    require(int(second["tick"])-int(first["tick"]) == 3 and not events(rows, "BURST_CANCEL", burst=group), "Gap must be exactly three combat ticks")
    frozen = fixture(rows, "burst_choice_holds_gap")
    paused = one(rows, "CHOICE_WORLD", paused=1, tick=frozen["tick"])
    resume = one(rows, "CHOICE_WORLD", paused=0, tick=frozen["tick"])
    pause_open = one(rows, "CHOICE_OPEN", tick=frozen["tick"])
    pause_close = one(rows, "CHOICE_CLOSE", batch=pause_open["batch"])
    require(int(first["tick"]) < int(paused["tick"]) < int(second["tick"]) and frozen["burst"] == group
            and int(pause_close["clock"])-int(pause_open["clock"]) >= int(frozen["control_elapsed"]) >= 16,
            "Choice did not hold the remaining burst delay")
    ordered(first, queued, paused, frozen, resume, second)
    h1, h2 = spell(rows, first, "enemy"), spell(rows, second, "enemy")
    require(h1["hits"] == "1" and h2["hits"] == "2" and h1["after"] == h2["before"], "Expected independent native hits")
    ordered(h1, h2)
    orphan = fixture(rows, "burst_airborne_survives_death")
    orphan_first = one(rows, "CAST_COMMITTED", source=source, burst=orphan["burst"], shot=1)
    orphan_hp = spell(rows, orphan_first, "enemy", 0)
    death = one(rows, "UNIT_DIED", target=source, team="hero")
    require(orphan_hp["hits"] == "3" and orphan_hp["before"] == h2["after"], "First live projectile did not finish after owner death")
    final = fixture(rows, "burst_terminal_cleanup")
    final_first = one(rows, "CAST_COMMITTED", source=source, burst=final["burst"], shot=1, tick=2399)
    boundary = one(rows, "TRAINING_LOCK", tick=2400, outcome="win", reason="survived")
    in_flight = one(rows, "SHOT_CANCEL", key=final_first["key"], reason="round_ended", tick=2400)
    for cast, why in ((orphan_first,"source_dead"),(final_first,"round_ended")):
        pending = one(rows, "BURST_QUEUED", source=source, burst=cast["burst"], due=int(cast["tick"])+3)
        cancel = one(rows, "BURST_CANCEL", source=source, burst=cast["burst"], reason=why, due=pending["due"])
        ordered(cast, pending, cancel)
        require(not events(rows, "CAST_COMMITTED", source=source, burst=cast["burst"], shot=2), "Cancelled shot still fired")
    ordered(h2, orphan_first, death, orphan_hp, final_first, boundary)
    ordered(final_first, in_flight, final)
    require(not events(rows, "DAMAGE_APPLIED", key=final_first["key"]), "Expired projectile dealt damage")
    return {"first_tick": int(first["tick"]), "second_tick": int(second["tick"]), "fx": int(first["fx"]),
            "damage_each": float(first["damage"]), "paused_control_ticks": int(frozen["control_elapsed"]),
            "posthumous_first_hit_tick": int(orphan_hp["tick"]), "terminal_tick": int(in_flight["tick"])}


def verify(paths):
    players = dict(read(path) for path in paths)
    count = len(paths)
    seats = [str(i) for i in range(1, count+1)]
    require(1 <= count <= 4 and set(players) == set(seats), "Supply exactly one log per owner, seats 1 through N")
    run = players["1"][0]["run"]
    require(re.fullmatch(r"[0-9a-f]{32}", run) and all(rows[0]["run"] == run for rows in players.values()), "Different runs")
    roster = ",".join(seats)
    baseline = reference_peers = None
    for seat in seats:
        rows = players[seat]
        ready = one(rows, "READY", roster=roster, players=count)
        require(int(ready["session"]) > 0, "Missing native session")
        peers = {r["source"]:r["token"] for r in events(rows, "PEER")}
        require(set(peers) == set(seats) and all(re.fullmatch(rf"{ready['session']}-1-{k}-\d+", v) for k,v in peers.items()),
                "Native session does not include every owner")
        if reference_peers is not None:
            require(reference_peers == peers, "Peer identities differ")
        reference_peers = peers
        stream = [{k:v for k,v in r.items() if k not in {"client","_index"}} for r in rows if r["event"] in SHARED]
        if baseline is None:
            baseline = stream
        else:
            for index,(left,right) in enumerate(zip_longest(baseline,stream),1):
                require(left == right, f"Shared event divergence at position {index} for P{seat}: {left} / {right}")
        cases = events(rows, "IMPRINT_CASE")
        require(len({r["name"] for r in cases}) == len(cases) and all(r["pass"] == "1" for r in cases), "Repeated or failed native checks")
        one(rows, "IMPRINT_END", cases=len(cases), owners=count, failures=0)
        fixture(rows, "single_centered_imprint")
        if count > 1:
            fixture(rows, "owner_waits_for_team")
        tick, owners, level, imprint = seal_and_rewards(rows, seats)
        native_input(rows, seat, level, imprint, owners[seat]["upgrade"])
        volley = bursts(rows)
    return {"run": run, "session": ready["session"], "native_clients": count, "shared_events": len(baseline),
            "fixture_checks_per_client": len(cases), "seal_and_level_tick": tick, "dual_seal_hit": count>1,
            "owners": owners, "burst": volley}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path, nargs="+", help="Client logs or one native run directory")
    parser.add_argument("--out", type=Path, help="Optional JSON output")
    args = parser.parse_args()
    paths = sorted(args.logs[0].glob("lua_player*.log")) if len(args.logs)==1 and args.logs[0].is_dir() else args.logs
    report = json.dumps(verify(paths), ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(report+"\n", encoding="utf-8")
    print(report)

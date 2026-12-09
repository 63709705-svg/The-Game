"""Cross-check two independent Y3 clients playing the same eleven training matches."""

import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_choices import events, one, require
from verify_training_save import receipt
from verify_test_save import snapshot
from verify_round import NO_COMBAT


def read_client(path):
    rows = []
    for index, line in enumerate(path.read_text(encoding="utf-8-sig", errors="replace").splitlines()):
        require("[error]" not in line.lower() and "stack traceback:" not in line.lower(), "Native Lua error")
        if "[MIFA] " not in line:
            continue
        fields = re.findall(r"(\w+)=([^\s]+)", line.split("[MIFA] ", 1)[1])
        row = dict(fields)
        # UI acknowledgements echo the requested round. After a return it can
        # precede the current simulation round by one. Preserve both numbers.
        actual_rounds = [v for k, v in fields if k == "round"]
        ticks = [v for k, v in fields if k == "tick"]
        modes = [v for k,v in fields if k == "mode"]
        require(actual_rounds and ticks and len(set(ticks)) == 1 and modes and modes[0] == "manual"
                and (len(modes)==1 or row["event"]=="ROUND_PAIR_ROUTE")
                and len(fields)-len(row) == len(actual_rounds)+len(ticks)+len(modes)-3, "Malformed native event")
        row["_round"], row["_index"] = actual_rounds[0], index
        rows.append(row)
    clients = {r["client"] for r in rows}
    require(len(clients) == 1 and clients <= {"1", "2"}, "One log must represent exactly one real participant")
    require(len({r["run"] for r in rows}) == 1, "Mixed native runs")
    require(not events(rows, "ROUND_PAIR_ERROR"), "Native two-client exercise reported an error")
    end = one(rows, "ROUND_PAIR_END", failures=0)
    return clients.pop(), [r for r in rows if r["_index"] <= end["_index"]]


def check_peer(rows, session):
    received = events(rows, "PEER")
    require(len(received) == 2 and {r["source"] for r in received} == {"1", "2"},
            "Each receiver must observe both native peers")
    peers = {r["source"]: r["token"] for r in received}
    for seat, token in peers.items():
        require(re.fullmatch(rf"{session}-1-{seat}-\d+", token), "Peer token unrelated to engine session or sender")
    require(len(set(peers.values())) == 2, "Peers supplied the same token")
    return peers


SHARED = {"READY", "HERO", "XP_RESET", "ROUND_INPUT_SYNC", "TRAINING_PHASE", "TRAINING_LOCK", "TRAINING_PAYLOAD",
          "TRAINING_SAVE_REQUEST", "TRAINING_SAVE", "UNIT_DIED", "GHOST_ENTER", "PARTY_DEFEAT", "XP_PICKUP",
          "XP_TEAM", "XP_LEVEL", "CHOICE_APPLIED", "CHOICE_CLOSE", "CAST_COMMITTED", "DAMAGE_APPLIED", "SHOT_CANCEL",
          "ACTOR_REMOVED", "ENEMY_CREATED", "RESCUE_COMPLETE", "XP_REWARD_QUEUED", "CHOICE_OPEN", "CHOICE_INPUT_SYNC"}


def shared(rows):
    return [dict((k, v) for k, v in r.items() if k not in ("client", "_index")) for r in rows if r["event"] in SHARED]


def verify_local(rows, client, run):
    ready = events(rows, "READY")
    require([r["_round"] for r in ready] == [str(n) for n in range(1, 13)] and
            all((r["players"], r["roster"]) == ("2", "1,2") for r in ready), "Expected twelve native two-seat lobbies")
    require(all(row["source"] == client for row in events(rows, "ROUND_NATIVE_PROBE") + events(rows, "ROUND_INPUT_SENT")),
            "Local input was logged as another player")
    reports = events(rows, "ROUND_PAIR_VIEW")
    require(len(reports) == 11 and [r["match"] for r in reports] == [f"{run}.r{n}" for n in range(1, 12)]
            and all(r["player"] == client for r in reports), "Missing per-owner result UI/readback")
    for n, report in enumerate(reports, 1):
        guard = "1" if client == "1" else "0"
        match = f"{run}.r{n}"
        prep = one(rows, "ROUND_PAIR_PREP", player=client, match=match)
        require(prep["start_visible"] == prep["start_enabled"] == guard and int(prep["heroes"]) == 2,
                f"Incorrect local start permissions or roster in round {n}")
        grant = one(rows, "TRAINING_PAYLOAD", match=match, player=client)
        for field in ("outcome", "reason", "ticks", "kills", "personal_kills", "level", "xp", "total_xp", "reward"):
            require(report.get(field) == grant.get(field), f"Owner result differs from locked {field}")
        require(report["ui_kills"] == grant["personal_kills"] and report["ui_level"] == grant["level"]
                and report["ui_reward"] == grant["reward"], "Local UI disagrees with persisted result")
        require(report["return_visible"] == report["return_enabled"] == guard
                and report["saved"] == report["clean"] == report["saving_seen"] == "1", "Local result controls/cleanup failed")
        require(report["receipt"] == receipt(grant), "Native per-player receipt does not contain its owner's locked payload")
    recovery = one(rows, "ROUND_PAIR_RECOVERY", player=client, match=run+".r1")
    require(recovery["attempt"] == "1" and recovery["retry_visible"] == ("1" if client == "1" else "0")
            and recovery["retry_enabled"] == recovery["retry_visible"] and recovery["saving_seen"] == "1"
            and recovery["status"] == ("failed" if client == "1" else "saved"), "Save failure affected the wrong player")
    option = "UG_006" if client == "1" else "UG_007"
    choice = one(rows, "ROUND_PAIR_CHOICE", player=client, round=11, option=option)
    applied = one(rows, "CHOICE_APPLIED", player=client, option=option, round=11)
    native = one(rows, "CHOICE_NATIVE_PROBE", source=client, round=11)
    ingress = one(rows, "CHOICE_INPUT_SYNC", source=client, option=option, round=11, accepted=1, origin="ui")
    require(int(choice["control_elapsed"]) >= 22 and choice["tick"] == applied["tick"] == ingress["tick"]
            and choice["_index"] < native["_index"] < applied["_index"] < ingress["_index"],
            "Missing owner-specific native choice, paused clock, or accepted upgrade")
    one(rows, "ROUND_PAIR_ROUTE", mode="stationary", spawn="off", ai="off", survivors=2, limit=2400)
    cases = events(rows, "ROUND_PAIR_CASE")
    stages = []
    for n in range(1, 12):
        stages += ["prepare", "native_start"]
        if n == 1:
            stages += ["separate_save_status", "native_retry"]
        if n == 11:
            stages += ["choice_clock", "native_choice"]
        stages += ["result_and_receipt", "native_return"]
    stages.append("prepare")
    require([c["stage"] for c in cases] == stages and [c["seq"] for c in cases] == [str(n) for n in range(1,len(stages)+1)]
            and all(c["pass"] == "1" for c in cases) and one(rows, "ROUND_PAIR_END")["cases"] == str(len(cases)),
            "Incomplete or failed two-owner barriers")
    return reports, cases


def check_growth(rows):
    won = [r for r in rows if r["_round"] == "11"]
    contested = events(won, "XP_PICKUP")
    require(len(contested) == 2 and {r["amount"] for r in contested} == {"4", "6"}
            and all(r["contenders"] == "1,2" and r["count"] == "2" for r in contested)
            and len({r["id"] for r in contested}) == 2, "Missing contested pickups by both live clients")
    amounts = {}
    for r in contested:
        credited = one(won, "XP_TEAM", id=r["id"], player=r["player"], gained=r["amount"])
        require(credited["_index"] > r["_index"], "Experience credited before pickup")
        amounts[r["player"]] = int(r["amount"])
    require(amounts.keys() == {"1", "2"} and len(events(won, "XP_TEAM")) == 2
            and events(won, "XP_TEAM")[-1]["total"] == "10", "Missing or duplicate team XP award")
    level = one(won, "XP_LEVEL", level=2, xp=0)
    opened = one(won, "CHOICE_OPEN", batch=level["batch"], seats="1,2")
    closed = one(won, "CHOICE_CLOSE", batch=level["batch"])
    for seat, option, prior, after in ((1, "UG_006", 10, 11), (2, "UG_007", 40, 44.8)):
        applied = one(won, "CHOICE_APPLIED", batch=level["batch"], player=seat, option=option)
        require(opened["_index"] < applied["_index"] < closed["_index"] and float(applied["before"]) == prior
                and abs(float(applied["after"])-after) < .001, "Independent upgrades did not update the correct builds")
    return {"contested_shards": 2, "awarded_xp_by_seat": amounts, "team_xp": 10, "level": 2,
            "upgrades": {"1": "UG_006", "2": "UG_007"}}


def archive_receipts(path, run, owners):
    data = snapshot(path)
    prefix = "t" + run + "r"
    counts = {"1": 0, "2": 0}
    for role in data.values():
        seat = str(role.get("role_id"))
        payload = role["archive"].get("1", {}).get("data_value", {})
        if not isinstance(payload, dict):
            continue
        matches = {k: v for k, v in payload.items() if k.startswith(prefix)}
        if matches:
            require(seat in owners and not counts[seat], "Receipts appeared in an unrelated player's archive")
            expected = {f"{prefix}{n}p{seat}": r["receipt"] for n,r in enumerate(owners[seat],1)}
            require(matches == expected, "Durable archive differs from native per-owner receipts")
            counts[seat] = len(matches)
    require(counts == {"1": 11, "2": 11}, "Missing native archive records for a player")
    return counts


def verify(path1, path2, archive=None):
    require(not path1.samefile(path2), "Two separate native client logs are required")
    players = dict([read_client(path1), read_client(path2)])
    require(players.keys() == {"1", "2"}, "Cannot substitute two logs from the same client")
    a, b = players["1"], players["2"]
    run = a[0]["run"]
    require(re.fullmatch("[0-9a-f]{32}", run) and b[0]["run"] == run, "Native run IDs do not match")
    sessions = {r["session"] for rows in players.values() for r in events(rows, "READY")}
    require(len(sessions) == 1 and int(next(iter(sessions))) > 0, "Native multiplayer sessions do not match")
    session = sessions.pop()
    require(check_peer(a, session) == check_peer(b, session), "Independent peers did not receive identical owner tokens")
    first, second = shared(a), shared(b)
    require(len(first) == len(second), "Clients disagree on the number of authoritative events")
    for i, (x, y) in enumerate(zip(first, second)):
        require(x == y, f"Authoritative divergence at event {i+1} ({x['event']} / {y['event']})")

    reports1, cases1 = verify_local(a, "1", run)
    reports2, cases2 = verify_local(b, "2", run)
    require([(c.get("stage"), c.get("seq")) for c in cases1] == [(c.get("stage"), c.get("seq")) for c in cases2],
            "Independent clients did not finish the same synchronized checks")
    require(len(events(a, "TRAINING_LOCK")) == 11 and len(events(a, "TRAINING_PAYLOAD")) == 22,
            "Expected eleven unique locks and two grants per match")
    all_units = set()
    for n in range(1, 13):
        rows = [r for r in a if r["_round"] == str(n)]
        match = f"{run}.r{n}"
        heroes = events(rows, "HERO")
        require(len(heroes) == 2 and {h["player"] for h in heroes} == {"1", "2"}
                and all(h["unit"] not in all_units for h in heroes) and heroes[0]["unit"] != heroes[1]["unit"],
                "Missing, duplicated or retained native hero")
        all_units.update(h["unit"] for h in heroes)
        one(rows, "XP_RESET", previous=n-1, level=1, xp=0)
        one(rows, "TRAINING_PHASE", match=match, phase="prepare")
        for seat, stream in players.items():
            observed = one(stream, "ROUND_PAIR_PREP", player=seat, match=match)
            require(all(observed["hero"+h["player"]] == h["unit"] for h in heroes),
                    "Real client's lobby references different native hero units")
        if n == 12:
            require(not events(rows, "TRAINING_LOCK") and not events(rows, "CAST_COMMITTED"), "Final preparation entered battle")
            break
        for action in ("start", "return"):
            ok = one(a, "ROUND_INPUT_SYNC", round=n, action=action, accepted=1)
            require(ok["source"] == "1" and ok["origin"] == "ui", "Non-host or non-UI start/return accepted")
            probe = one(a, "ROUND_NATIVE_PROBE", action=action, source=1, round=n)
            sent = one(a, "ROUND_INPUT_SENT", action=action, source=1, round=n, origin="ui")
            require(probe["path"].startswith("GameHUD.") and probe["_index"] < sent["_index"] < ok["_index"],
                    "Host command did not traverse native UI and authority")
        outcome = "loss" if n <= 10 else "win"
        lock = one(rows, "TRAINING_LOCK", match=match, outcome=outcome, reason="all_down" if n <= 10 else "survived")
        require(int(lock["tick"]) < 2400 if n <= 10 else int(lock["tick"]) == 2400, "Incorrect round duration")
        for stream in players.values():
            cut = one(stream, "TRAINING_LOCK", match=match)["_index"]
            next_start = (one(stream, "TRAINING_PHASE", match=f"{run}.r{n+1}", phase="battle") if n < 11
                          else one(stream, "ROUND_PAIR_END"))["_index"]
            require(not any(cut < r["_index"] < next_start and r["event"] in NO_COMBAT for r in stream),
                    "Combat or upgrades advanced between result lock and the next battle")
        deaths = events(rows, "UNIT_DIED", team="enemy")
        require(len(deaths) == int(lock["kills"]) and sum(int(g["gained"]) for g in events(rows, "XP_TEAM")) == int(lock["total_xp"]),
                "Team statistics disagree with recorded deaths or pickups")
        if n <= 10:
            one(rows, "PARTY_DEFEAT", living=0, ghosts=2)
        else:
            require(not events(rows, "PARTY_DEFEAT"), "Victory also produced defeat")
        created = {"1", "2"} | {x["target"] for x in events(rows, "ENEMY_CREATED")}
        removed = events(rows, "ACTOR_REMOVED")
        require({x["target"] for x in removed} == created and len(removed) == len(created), "Round leaked a combat actor")
        for seat, report in ((1, reports1[n-1]), (2, reports2[n-1])):
            payload = one(rows, "TRAINING_PAYLOAD", match=match, player=seat)
            require(all(payload[k] == lock[k] for k in ("outcome", "reason", "ticks", "kills", "level", "xp", "total_xp"))
                    and int(payload["personal_kills"]) == sum(d["source"] == str(seat) for d in deaths),
                    "Team lock and owner statistics differ")
            requests = events(rows, "TRAINING_SAVE_REQUEST", match=match, player=seat)
            answers = events(rows, "TRAINING_SAVE", match=match, player=seat)
            expected = [("failed", "upload_failed"), ("saved", "already_present")] if n == seat == 1 else [("saved", "submitted")]
            require([(v["status"], v["code"]) for v in answers] == expected and len(requests) == len(expected),
                    "Unexpected cross-player save retry or acknowledgement")
            for i, (request, ack) in enumerate(zip(requests, answers), 1):
                require(request["attempt"] == ack["attempt"] == str(i) and request["_index"] < ack["_index"],
                        "Invalid save acknowledgement order")
                owner = players[str(seat)]
                sent = one(owner, "TRAINING_ACK_SENT", match=match, player=seat, attempt=i, code=ack["code"])
                applied = one(owner, "TRAINING_SAVE", match=match, player=seat, attempt=i, code=ack["code"])
                require(sent["_index"] < applied["_index"] and not events(players[str(3-seat)], "TRAINING_ACK_SENT",
                        match=match, player=seat, attempt=i), "Save acknowledgement was not sent by the native owner")
            require(report["receipt"] != (reports2 if seat == 1 else reports1)[n-1]["receipt"],
                    "Two players received an identical owner receipt")
            require(int(report["attempt"]) == len(expected), "Owner UI refers to a different save attempt")
    report = {"passed": True, "run": run, "session": session, "native_clients": [1, 2],
            "confirmed_network_peers": 2, "shared_events_compared": len(first), "independent_matches": 11,
            "losses": 10, "wins": 1, "native_receipts_read_by_owners": 22,
            "unique_hero_units": len(all_units), "training_points_per_player": 1,
            "per_client_barrier_checks": len(cases1), "quiet_terminal_windows_per_client": 11,
            "shared_growth": check_growth(a)}
    if archive:
        report["durable_receipts_per_owner"] = archive_receipts(archive, run, {"1": reports1, "2": reports2})
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--archive", type=Path, help="native archive_storage.json saved after both clients exit")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.first, args.second, args.archive)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(1, f"FAIL: {exc}\n")
    contents = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(contents + "\n", encoding="utf-8")
    print(contents)

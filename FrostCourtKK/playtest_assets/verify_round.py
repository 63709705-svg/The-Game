"""Independently verify the full single-client Y3 training lifecycle."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_choices import events, one, read_native, require


def case(rows, label, **fields):
    return one([r for r in rows if r.get("name") == label], "ROUND_CASE", **fields)


def ordered(*rows):
    indexes = [r["_index"] for r in rows]
    require(all(a < b for a, b in zip(indexes, indexes[1:])), "Unexpected event order: " +
            " / ".join(r["event"] for r in rows))


def button(rows, n, action, attempt):
    match = {"action": action, "source": 1, "round": n}
    probe = one(rows, "ROUND_NATIVE_PROBE", **match)
    sent = one(rows, "ROUND_INPUT_SENT", **match, attempt=attempt, origin="ui")
    ack = one(rows, "ROUND_INPUT_SYNC", **match, attempt=attempt, origin="ui", accepted=1, reason="ok")
    require(probe["path"].startswith("GameHUD."), "Missing native GameHUD button")
    ordered(probe, sent, ack)
    return sent, ack


NO_COMBAT = {"CAST_COMMITTED", "SPELL_CONTACT", "HIT_RESOLVED", "DAMAGE_APPLIED", "ENEMY_SPAWN", "ENEMY_CREATED",
             "UNIT_DIED", "XP_PICKUP", "XP_TEAM", "XP_ORB_DROP", "XP_REWARD_QUEUED", "XP_LEVEL", "CHOICE_OPEN",
             "CHOICE_APPLIED", "SPIT_WARN", "SPIT_FIRE", "ENEMY_MELEE", "RESCUE_START", "RESCUE_COMPLETE"}


def verify_match(rows, run, n):
    segment = [r for r in rows if r["round"] == str(n)]
    match = f"{run}.r{n}"
    expected = ["prepare", "battle", "confirm", "saving", "result"]
    phases = events(rows, "TRAINING_PHASE", match=match)
    require([r["phase"] for r in phases] == expected + (["saving", "result"] if n <= 2 else []),
            f"Invalid training phase transitions for round {n}")
    hero = one(segment, "HERO", player=1)
    ready = one(segment, "READY", players=1, roster=1)
    reset = one(segment, "XP_RESET", previous=n-1, level=1, xp=0)
    fresh = case(segment, "fresh_preparation", expected_round=n)
    own = case(segment, "one_controlled_hero", unit=hero["unit"])
    sent, ack = button(rows, n, "start", 0)
    ordered(reset, hero, ready, phases[0], fresh, sent, phases[1], ack, own)
    require(all(r["tick"] == "0" for r in (hero, ready, phases[0], sent)), "Preparation advanced battle time")
    require(not any(r["event"] in NO_COMBAT and r["_index"] < phases[1]["_index"] for r in segment),
            "Combat ran before start")

    outcome, reason = ("loss", "all_down") if n <= 10 else ("win", "survived")
    lock = one(segment, "TRAINING_LOCK", match=match, outcome=outcome, reason=reason)
    payload = one(segment, "TRAINING_PAYLOAD", match=match, player=1, outcome=outcome, reason=reason)
    summary = case(segment, "result_and_cleanup", match=match, outcome=outcome)
    terminal = case(segment, "terminal_quiet")
    deaths = events(segment, "UNIT_DIED", team="enemy")
    xp_gains = events(segment, "XP_TEAM")
    earnings = sum(int(r["gained"]) for r in xp_gains)
    require(len({(r["target"], r["life"]) for r in deaths}) == len(deaths) == int(payload["kills"])
            and sum(d["source"] == "1" for d in deaths) == int(payload["personal_kills"]),
            "Locked kills do not match unique native enemy deaths")
    require(int(payload["total_xp"]) == earnings and len(events(segment, "XP_PICKUP")) == len(xp_gains)
            and payload["level"] == (xp_gains[-1]["level"] if xp_gains else "1")
            and payload["xp"] == (xp_gains[-1]["xp"] if xp_gains else "0"), "Locked XP differs from pickup history")
    require(all(payload[k] == lock[k] for k in ("ticks", "kills", "level", "xp", "total_xp"))
            and all(payload[k] == summary[k] for k in ("ticks", "kills", "level", "reward"))
            and int(payload["reward"]) == int(n == 11), "Displayed result disagrees with locked statistics")
    require(int(lock["ticks"]) == int(lock["tick"]) and (int(lock["tick"]) < 2400 if n <= 10 else lock["tick"] == "2400"),
            "Result locked at the wrong battle time")
    if n <= 10:
        died = one(segment, "UNIT_DIED", target=1, team="hero", kind="melee")
        defeat = one(segment, "PARTY_DEFEAT", reason="all_down", living=0)
        cancel = one(segment, "SHOT_CANCEL", reason="round_ended")
        unfinished = one(segment, "CAST_COMMITTED", key=cancel["key"])
        ordered(unfinished, died, defeat, phases[2], lock, cancel)
        require(not events(segment, "DAMAGE_APPLIED", key=cancel["key"]), "Cancelled shot applied damage")
        require(len(events(segment, "GHOST_ENTER", player=1)) == 1, "Repeated ghost life on defeat")
    else:
        require(not events(segment, "PARTY_DEFEAT"), "Victory also generated a defeat")
    removed = events(segment, "ACTOR_REMOVED")
    created_ids = {r["target"] for r in events(segment, "ENEMY_CREATED")} | {"1"}
    require(len(removed) == len(created_ids) and {r["target"] for r in removed} == created_ids,
            "Unreleased or repeatedly released native combat actor")
    ordered(phases[2], lock, payload, one(segment, "ACTOR_REMOVED", target=1, team="hero"), phases[3])
    require(not any(r["event"] in NO_COMBAT and r["_index"] > lock["_index"] for r in segment),
            "Combat or rewards advanced after the terminal lock")

    requests, answers = events(segment, "TRAINING_SAVE_REQUEST"), events(segment, "TRAINING_SAVE")
    expect = ([("failed", "write_failed"), ("saved", "submitted")] if n == 1 else
              [("failed", "upload_failed"), ("saved", "already_present")] if n == 2 else [("saved", "submitted")])
    require(len(requests) == len(answers) == len(expect), "Unexpected number of archive attempts")
    for i, (req, answer, pair) in enumerate(zip(requests, answers, expect), 1):
        require(req["match"] == answer["match"] == match and req["player"] == answer["player"] == "1"
                and req["attempt"] == answer["attempt"] == str(i) and (answer["status"], answer["code"]) == pair,
                "Save attempt or retry returned unexpected status")
        ordered(req, answer)
    if n <= 2:
        failure = case(segment, "recoverable_save_failure", status=expect[0][1])
        retry, retry_ack = button(rows, n, "retry", 1)
        ordered(answers[0], phases[4], failure, retry, phases[5], retry_ack, requests[1])
    if n in (1, 11):
        immutable = case(segment, "immutable_receipt", match=match)
        ordered(summary, immutable, terminal)
    back, back_ack = button(rows, n, "return", len(expect))
    next_prep = one(rows, "TRAINING_PHASE", match=f"{run}.r{n+1}", phase="prepare")
    ordered(answers[-1], phases[-1], summary, terminal, back, next_prep, back_ack)
    require(all(r["tick"] == lock["tick"] for r in (payload, phases[-1], summary, terminal, back)),
            "Battle clock advanced during result handling")
    return hero["unit"], payload


def boundary(rows):
    win = [r for r in rows if r["round"] == "11"]
    paused = case(win, "clock_frozen_for_choice", control_elapsed=32)
    opens = events(win, "CHOICE_WORLD", paused=1)
    resumes = events(win, "CHOICE_WORLD", paused=0)
    require(opens and len(opens) == len(resumes) and opens[0]["tick"] == paused["tick"] == paused["battle_tick"],
            "Missing frozen combat clock evidence")
    ordered(opens[0], paused, resumes[0])
    for op, close in zip(opens, resumes):
        require(op["tick"] == close["tick"] and any(r["event"] == "CHOICE_INPUT_SYNC" and r.get("accepted") == "1"
                and r.get("origin") == "ui" and r["tick"] == close["tick"] for r in win),
                "Upgrade pause advanced battle time or resumed without native selection")
    edge = one(win, "ROUND_EDGE", tick=2399)
    level = one(win, "XP_LEVEL", tick=2400)
    queued = one(win, "XP_REWARD_QUEUED", tick=2400, player=1, batch=level["batch"])
    lock = one(win, "TRAINING_LOCK", tick=2400, outcome="win")
    require(int(edge["pending"]) >= 1 and int(edge["shards"]) >= 1 and int(level["level"]) > int(edge["prior_level"])
            and lock["level"] == level["level"], "Final-frame pickups did not reach the locked result")
    cast = one(win, "CAST_COMMITTED", tick=2399)
    cancel = one(win, "SHOT_CANCEL", key=cast["key"])
    require(cancel["reason"] == "round_ended" and not events(win, "DAMAGE_APPLIED", key=cast["key"])
            and not events(win, "CHOICE_OPEN", batch=level["batch"]), "Final shot or queued level escaped cleanup")
    ordered(cast, edge, level, queued, lock, cancel)
    return len(opens)


def verify(path):
    rows = read_native(path)
    end = one(rows, "ROUND_END", failures=0)
    rows = [r for r in rows if r["_index"] <= end["_index"]]
    require(not events(rows, "ROUND_ERROR"), "Native scenario reported an error")
    required = {"fresh_preparation": 11, "one_controlled_hero": 11, "result_and_cleanup": 11, "terminal_quiet": 11,
                "old_projectile_and_targets_gone": 10, "recoverable_save_failure": 2, "immutable_receipt": 2,
                "stale_return_rejected": 1, "clock_frozen_for_choice": 1, "final_tick_priority": 1,
                "ready_after_ten_restarts": 1}
    cases = events(rows, "ROUND_CASE")
    require(Counter(r["name"] for r in cases) == required and len(cases) == int(end["cases"])
            and all(r["pass"] == "1" for r in cases), "Incomplete lifecycle cases")
    run = end["run"]
    ready = events(rows, "READY")
    require([r["round"] for r in ready] == [str(n) for n in range(1, 13)] and len(events(rows, "TRAINING_LOCK")) == 11
            and len(events(rows, "TRAINING_PAYLOAD")) == 11, "Repeated result lock or missing reset")
    records = [verify_match(rows, run, n) for n in range(1, 12)]
    ids = {v[0] for v in records} | {one(rows, "HERO", round=12, player=1)["unit"]}
    require(len(ids) == 12 and len(events(rows, "HERO")) == 12, "A preparation leaked or duplicated a player unit")
    denied = one(rows, "ROUND_INPUT_SYNC", source=1, round=1, action="return", accepted=0, reason="stale")
    ordered(one(rows, "TRAINING_PHASE", match=run+".r2", phase="prepare"), denied, case(rows, "stale_return_rejected"))
    check = case(rows, "ready_after_ten_restarts")
    require(check["round"] == "12" and check["tick"] == "0", "Final state was not a fresh preparation")
    pauses = boundary(rows)
    win = records[-1][1]
    return {"passed": True, "run": run, "native_clients": 1, "cases": len(cases), "early_defeats": 10,
            "full_length_victories": 1, "victory_ticks": int(win["ticks"]), "battle_seconds": 120,
            "unique_results": 11, "preparations": 12, "unique_player_units": len(ids), "upgrade_pauses": pauses,
            "win_team_kills": int(win["kills"]), "win_team_level": int(win["level"]), "win_team_xp": int(win["total_xp"]),
            "save_failures_retried": ["write_failed", "upload_failed"], "stale_return_rejected": True,
            "final_pickup_included": True, "final_reward_closed": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.log)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(1, f"FAIL: {exc}\n")
    contents = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(contents + "\n", encoding="utf-8")
    print(contents)

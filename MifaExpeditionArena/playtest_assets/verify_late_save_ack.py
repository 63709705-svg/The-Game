"""Reconcile the P2 owner's delayed acknowledgement, the original save and both physical accounts."""
import argparse
import json
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_peer_loss import disk_accounts, physical_ledger, signature


def verify(folder, *, retry=False, require_presence=False):
    folder = Path(folder)
    run = folder.name
    match = run + ".r1"
    paths = sorted(folder.glob("lua_player??_*.log"))
    require(len(paths) == 2, "Two independent native owners are required")
    disk = disk_accounts(folder, run)["after"]["seats"]
    receipts = {}
    shared = None
    duration = None
    session = None
    expected_cases = ["accounts_ready", "native_start", "both_timeout"]
    expected_cases += ["native_retry","release_original","old_ack_still_waiting","release_retry"] if retry else ["release_original"]
    expected_cases += ["both_saved", "native_return", "both_camp", "original_owners"]
    for seat, path in enumerate(paths, 1):
        rows = load(path, "LATEACK")
        require(rows[0]["run"] == run and rows[0]["client"] == str(seat), "Unexpected owner or room")
        ready = one(rows, "READY", round=1, players=2, roster="1,2")
        require(int(ready["session"]) > 0 and session in (None, ready["session"]), "Wrong native room or roster")
        session = ready["session"]
        end = one(rows, "LATEACK_END", failures=0, owners=2)
        cases = events(rows, "LATEACK_CASE")
        require([r["name"] for r in cases] == expected_cases and len(cases) == int(end["cases"])
                and all(r["pass"] == "1" for r in cases), "Incomplete or failed native cases")
        require(not events(rows, "FAULT_PEER_ARMED") and
                all(r["_index"] > end["_index"] for r in events(rows, "HERO_LEFT")), "A peer left before completion")
        grant = one(rows, "TRAINING_PAYLOAD", match=match, player=seat, reward=40, outcome="loss", reason="all_down")
        for owner in (1, 2):
            attempts = 2 if retry and owner==2 else 1
            require(len(events(rows, "TRAINING_SAVE_REQUEST", match=match, player=owner)) == attempts, "Wrong number of save requests")
            require(len(events(rows, "ACCOUNT_OPERATION", action="settle", seat=owner)) == attempts, "Wrong number of account operations")
            one(rows, "ACCOUNT_OPERATION", action="settle", seat=owner, status="submitted", balance=40, revision=1)
        original = one(rows, "TRAINING_SAVE_REQUEST", match=match, player=2, attempt=1)
        timeout = one(rows, "TRAINING_SAVE", match=match, player=2, attempt=1, status="failed", code="timeout")
        if retry:
            late = one(rows, "TRAINING_SAVE", match=match, player=2, attempt=2, status="saved", code="already_present")
        else:
            late = one(rows, "TRAINING_SAVE", match=match, player=2, attempt=1, status="saved", code="submitted", late=1)
        require(len(events(rows, "TRAINING_SAVE", match=match, player=2)) == 2, "Wrong P2 timeout or confirmation count")
        waiting = one(rows, "LATEACK_OWNER", stage="timeout", seat=seat, match=match, balance=40, revision=1,
                      attempt=1, status="failed" if seat == 2 else "saved", retry_visible=int(seat == 2), return_visible=0)
        presence = events(rows, "LATEACK_PRESENCE_ALIVE")
        if require_presence or retry or presence:
            confirmed = one(rows, "LATEACK_PRESENCE_ALIVE", match=match, wait_ticks=320, roster=2, return_ready=0)
            ordered(waiting, confirmed, late)
            require(not events(rows, "TRAINING_SEAT_UNRESPONSIVE"), "Live owner incorrectly released")
        saved = one(rows, "LATEACK_OWNER", stage="saved", seat=seat, match=match, balance=40, revision=1,
                    attempt=2 if retry and seat==2 else 1, status="saved", retry_visible=0, return_visible=int(seat == 1))
        camp = one(rows, "LATEACK_OWNER", stage="camp", seat=seat, match=match, balance=40, revision=1)
        positive_return = one(rows, "ROUND_INPUT_SYNC", action="return", source=1, origin="ui", accepted=1)
        reload = one(rows, "ACCOUNT_OPERATION", action="load", seat=seat, status="loaded", balance=40, revision=1)
        if retry:
            click = one(rows, "ROUND_INPUT_SYNC", action="retry", source=2, origin="ui", attempt=1, accepted=1)
            request = one(rows, "TRAINING_SAVE_REQUEST", match=match, player=2, attempt=2)
            replay = one(rows, "ACCOUNT_OPERATION", action="settle", seat=2, status="already_present", match_id=match, balance=40, revision=1)
            stale = one(rows, "TRAINING_STALE_ACK", match=match, player=2, received=1, current=2, status="saving")
            protected = one([r for r in cases if r["name"]=="old_ack_still_waiting"], "LATEACK_CASE")
            ordered(confirmed, click, request, replay, stale, protected, late)
        else:
            require(not events(rows, "ROUND_INPUT_SYNC", action="retry"), "A manual retry replaced the original attempt")
        ordered(grant, original, timeout, waiting, late, saved, positive_return, camp, end)
        ordered(saved, reload, camp)
        if seat == 2:
            held = one(rows, "LATEACK_HELD", match=match, source=2, attempt=1, status="submitted")
            sent = one(rows, "LATEACK_RELEASED", match=match, source=2, attempt=1, status="submitted")
            ordered(original, held, timeout, waiting, sent, late)
            if retry:
                native_retry = one(rows, "ROUND_NATIVE_PROBE", source=2, action="retry")
                held_retry = one(rows, "LATEACK_HELD", match=match, source=2, attempt=2, status="already_present")
                released_retry = one(rows, "LATEACK_RELEASED", match=match, source=2, attempt=2, status="already_present")
                ordered(confirmed, native_retry, click, held_retry, sent, stale, protected, released_retry, late)
            duration = round((int(sent["counter_ns"]) - int(held["counter_ns"])) / 1e9, 3)
            require(duration > 0, "Original acknowledgement was not held for the timeout")
        else:
            require(not events(rows, "LATEACK_HELD") and not events(rows, "LATEACK_RELEASED"), "Host supplied the owner's packet")
        trace = [{k:v for k,v in r.items() if k not in ("client", "_index")} for r in rows if r["event"] in
                 {"TRAINING_PHASE", "TRAINING_PAYLOAD", "TRAINING_SAVE", "TRAINING_SAVE_REQUEST", "ACCOUNT_OPERATION",
                  "TRAINING_STALE_ACK", "LATEACK_CASE", "LATEACK_END"}]
        require(shared is None or shared == trace, "Synchronized account operations or controls diverged")
        shared = trace
        physical = disk[str(seat)]
        if physical["fields"]:
            ledger = physical_ledger(physical["fields"], run, seat, 40, signature(grant, 40))
        else:
            ledger = {"balance": None, "revision": None, "settlements": 0}
        receipts[str(seat)] = {**ledger, "owner_present": physical["owner_present"], "slot_present": physical["slot_present"]}
    complete = all(s["settlements"] == 1 for s in receipts.values())
    return {"passed": complete, "owner_confirmation_verified": True, "both_physical_ledgers_verified": complete,
            "room": run, "cases_per_seat": len(cases), "shared_events": len(shared), "ack_held_seconds": duration,
            "match": match, "session": session, "accounts": receipts, "manual_retry": retry,
            "old_ack_rejected_after_retry": retry, "presence_window_verified": bool(presence)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--retry", action="store_true")
    parser.add_argument("--require-presence", action="store_true")
    args = parser.parse_args()
    result = verify(args.folder, retry=args.retry, require_presence=args.require_presence)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(report + "\n", encoding="utf8")
    print(report)
    raise SystemExit(0 if result["passed"] else 1)

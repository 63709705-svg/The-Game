"""Check both native clients' per-seat offers, account purchase and redraw receipts."""
import argparse
import json
from collections import Counter
from pathlib import Path

from verify_piercing import read_native_rows, require


def verify(folder):
    logs = sorted(folder.glob("lua_player??_*.log"))
    require(len(logs) == 2, "Missing native client")
    panels, reference = {}, None
    for seat, log in enumerate(logs, 1):
        rows = read_native_rows(log, folder.name)
        require(log.name.startswith(f"lua_player{seat:02}_"), "Missing owner")
        def select(name, **fields):
            return [r for r in rows if r["event"] == name and all(r.get(k) == str(v) for k,v in fields.items())]
        end = select("REROLL_END", client=seat, owners=2, failures=0)
        require(len(end) == 1, "Incomplete scenario")
        cases = select("REROLL_CASE", **{"pass": 1})
        require(len(cases) == int(end[0]["cases"]) and
                {"study_cost", "purchase_persisted", "depart_allowances", "replay", "new_personal_offer",
                 "other_offer_intact", "select_both", "resumed"} <= {c["name"] for c in cases}, "Unchecked branch")
        require(len(select("META_UI_SYNC", player=1, action="buy_reroll", accepted=1)) == 1, "Missing purchase")
        debits = select("CHOICE_REROLLED")
        require(len(debits) == 1 and debits[0]["player"] == "1" and debits[0]["before"] == "1"
                and debits[0]["after"] == "0", "Unexpected debit")
        requests = Counter((r["source"],r["reason"],r["accepted"]) for r in select("CHOICE_REROLL_SYNC"))
        require(requests == {("1","rerolled","1"): 1, ("1","stale_offer","0"): 1, ("2","insufficient","0"): 1},
                "Unexpected owner or duplicate handling")
        local = {r["stage"]: r for r in select("REROLL_PANEL", seat=seat)}
        require(set(local) == {"before","after"} and len(select("REROLL_PANEL")) == 2, "Missing owner panels")
        before, after = local["before"], local["after"]
        require(before["remaining"] == str(2-seat) and after["remaining"] == "0" and
                int(after["revision"]) - int(before["revision"]) == 2-seat and
                (before["offer"] != after["offer"]) == (seat == 1), "Owner offer mismatch")
        require(len(set(c.split(":")[0] for c in after["offer"].split(","))) == 3, "Duplicate card")
        touches = select("CHOICE_NATIVE_PROBE", source=seat)
        require(len(touches) == (3 if seat == 1 else 2) and all(t["button"] == t["resolved"] for t in touches),
                "Missing double-click or unresolved native button")
        require(touches[0]["button"] != touches[-1]["button"] and
                (seat == 2 or touches[0]["button"] == touches[1]["button"]), "Wrong redraw or selection control")
        awards = select("CHOICE_APPLIED")
        chosen = after["offer"].split(",")[0].split(":")[0]
        require(len(awards) == 2 and len(select("CHOICE_APPLIED", player=seat, origin="ui", option=chosen)) == 1,
                "Current card did not apply")
        sync_kinds = {"CHOICE_REROLLED","CHOICE_APPLIED","CHOICE_REROLL_SYNC","META_UI_SYNC"}
        sync = [{k:v for k,v in r.items() if k != "client"} for r in rows if r["event"] in sync_kinds]
        if reference is not None:
            require(sync == reference, "Client receipts diverged")
        reference = sync
        panels[seat] = {"before": before["offer"], "after": after["offer"], "applied": chosen}
    return {"run":folder.name, "clients":2, "first_rank_cost":250, "debits":1,
            "old_request":"stale_offer", "zero_balance":"insufficient", "panels":panels}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(verify(parser.parse_args().folder), ensure_ascii=False, indent=2))

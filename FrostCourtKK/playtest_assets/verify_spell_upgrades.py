"""Check native follow-up choices on both seats before validating the original scenario rewards."""
from collections import defaultdict
from functools import wraps
import math
from pathlib import Path
import re


def need(ok, detail):
    if not ok:
        raise ValueError("Spell upgrade: " + detail)


def verified_followups(rows):
    current = any(r["event"] in {"SPELL_UPGRADE_QUEUED", "SPECIAL_NATIVE_PICK"}
                  or r.get("offer_kind") == "spell_upgrade" or r.get("kind") == "spell_upgrade"
                  or r["event"] == "CHOICE_NATIVE_PROBE" and "reward" in r
                  or r.get("reward", "").endswith(".special") for r in rows)
    if not current:
        return rows, None
    seats = {r["client"] for r in rows}
    need(len(seats) == 1, "mixed clients")
    viewer, = seats
    rank_one_range = any(r["event"]=="SPELL_RANGE_FIXTURE" and r.get("slot_rules")=="prescribed" for r in rows)
    by_reward = defaultdict(lambda: defaultdict(list))
    parents, children, removed = {}, set(), set()
    rate_bonuses = defaultdict(int)
    transactions = []
    confirmations = {}
    for i, row in enumerate(rows):
        event, receipt = row["event"], row.get("reward", "")
        if event == "SPECIAL_CONFIRMED":
            key = row["round"], row["seat"], row["spell"]
            need(key not in confirmations, "duplicate confirmed spell " + str(key))
            confirmations[key] = i, row
            transactions.append(tuple(sorted((k,v) for k,v in row.items() if k != "client")))
        if event == "CHOICE_NATIVE_PROBE":
            need(row.get("offer_kind") and receipt and row.get("batch"), "untagged native button")
        if not receipt:
            continue
        by_reward[receipt][event].append((i, row))
        option = row.get("option", "")
        if event == "CHOICE_APPLIED" and option == "UG_008":
            rate_bonuses[(row["round"], row["player"])] += int(row["delta"])
        if event == "CHOICE_APPLIED" and re.fullmatch(r"SP_\d{3}",option) and float(row["before"]) == 0:
            need(float(row["after"]) in (1,3,4) and receipt not in parents and row["origin"] == "ui",
                 "invalid or repeated acquisition " + receipt)
            parents[receipt] = i, row, rate_bonuses[(row["round"], row["player"])]
        special = receipt.endswith(".special")
        if event in {"SPELL_UPGRADE_QUEUED","SPECIAL_NATIVE_PICK"} or row.get("kind") == "spell_upgrade" or row.get("offer_kind") == "spell_upgrade":
            need(special, "wrong follow-up receipt " + receipt)
        if special:
            children.add(receipt)
            if event in {"CHOICE_NATIVE_PROBE","CHOICE_OFFER","CHOICE_APPLIED"}:
                removed.add(i)
            if event in {"SPELL_UPGRADE_QUEUED","CHOICE_OFFER","CHOICE_APPLIED","CHOICE_INPUT_SYNC"}:
                transactions.append(tuple(sorted((k,v) for k,v in row.items() if k != "client")))
    need(children == {p + ".special" for p in parents}, "missing or orphan follow-up")

    def one(receipt, event, **fields):
        hits = by_reward[receipt][event]
        need(len(hits) == 1, f"expected one {event} for {receipt}, got {len(hits)}")
        i, row = hits[0]
        need(all(row.get(k) == v for k,v in fields.items()), f"bad {event} {receipt}: {fields}")
        return i, row

    for parent, (learn_at, learn, generic_rate) in parents.items():
        receipt, spell, seat, batch = parent + ".special", learn["option"], learn["player"], learn["batch"]
        order = [learn_at]
        qi, _ = one(receipt, "SPELL_UPGRADE_QUEUED", parent=parent, player=seat, spell=spell, batch=batch)
        oi, offer = one(receipt, "CHOICE_OFFER", player=seat, batch=batch, kind="spell_upgrade")
        options = offer["options"].split(",")
        allowed = {spell+"_"+tag for tag in ("DAMAGE","RATE","SIZE","RANGE","LIFE")}
        need(2 <= len(options) == len(set(options)) <= 3 and set(options) <= allowed
             and spell+"_RATE" in options, "invalid or foreign options " + receipt)
        order.extend([qi, oi])
        ai, award = one(receipt, "CHOICE_APPLIED", player=seat, batch=batch, option=spell+"_RATE",
                        origin="ui", seq=learn["seq"], rank="1", tier="1", delta="10")
        before, after = float(award["before"]), float(award["after"])
        need(before > 0 and math.isclose(after, before*(110+generic_rate)/(100+generic_rate), abs_tol=.00011),
             "incorrect rate gain " + receipt)
        si, _ = one(receipt, "CHOICE_INPUT_SYNC", source=seat, batch=batch, option=award["option"],
                    origin="ui", accepted="1", reason="applied")
        if seat == viewer:
            pi, pick = one(receipt, "SPECIAL_NATIVE_PICK", seat=seat, spell=spell, parent=parent, batch=batch,
                           option=award["option"], stat="frequency")
            bi, button = one(receipt, "CHOICE_NATIVE_PROBE", source=seat, batch=batch, offer_kind="spell_upgrade", touch="0")
            ti, _ = one(receipt, "CHOICE_INPUT_SENT", source=seat, batch=batch, option=award["option"], origin="ui")
            need(2 <= int(pick["slot"]) <= 4 and button["button"] == button["resolved"] and button["path"] and
                 all(abs(float(pick[k])-float(award[k])) < .00006 for k in ("before","after")),
                 "native button, slot or preview differed " + receipt)
            expected_level = 1 if rank_one_range or "starting_level" not in pick else {2:1,3:3,4:4}[int(pick["slot"])]
            need(float(learn["after"]) == expected_level and int(pick.get("starting_level",1)) == expected_level,
                 "acquisition or card preview used the wrong initial spell level " + receipt)
            order.extend([pi, bi, ti])
        else:
            need(all(not by_reward[receipt][k] for k in ("SPECIAL_NATIVE_PICK","CHOICE_NATIVE_PROBE","CHOICE_INPUT_SENT")),
                 "another client's local selection " + receipt)
        order.extend([ai, si])
        need(order == sorted(set(order)), "misordered acquisition, offer, button or award " + receipt)
        need(all(rows[i]["round"] == learn["round"] and rows[i]["tick"] == learn["tick"] for i in order),
             "combat advanced between acquisition and follow-up " + receipt)
        if confirmations:
            ci, confirmation = confirmations.get((learn["round"],seat,spell),(-1,{}))
            need(ci>si and confirmation.get("stat")=="frequency" and int(confirmation["level"])==float(learn["after"]) and
                 abs(float(confirmation["value"])-after)<.00006, "applied stat missing from live build " + receipt)
            if seat == viewer:
                need(confirmation["stage"]==pick["stage"] and confirmation["slots"]==pick["slot"],
                     "live build does not match its card " + receipt)
    if confirmations:
        need(len(confirmations)==len(parents), "unmatched live build confirmation")
    # Preserve the raw synchronized input receipts for the combat cadence checks.
    # Only the three streams the older assertions define as base rewards are filtered.
    return [r for i,r in enumerate(rows) if i not in removed], transactions


def base_choices_for_room(path, run, rows, raw_reader):
    primary, transactions = verified_followups(rows)
    if transactions is not None:
        peers = [p for p in path.parent.glob("lua_player*.log") if p != path]
        need(len(peers) == 1, "expected both native clients")
        _, other = verified_followups(raw_reader(peers[0], run))
        need(other == transactions, "peer follow-up order, receipts or values differ")
    return primary


def gained_rate(rows, spell, seat=1):
    """Additive frequency bonus confirmed on the actual spell and owner."""
    return .10 * sum(r["event"] == "CHOICE_INPUT_SYNC" and r.get("option") == spell+"_RATE"
                     and r.get("source") == str(seat) and r.get("accepted") == "1" for r in rows)


def include_native_input_counts(verify):
    """Keep historical encounter metrics and report both kinds of native input for new rooms."""
    @wraps(verify)
    def report(folder, seats):
        result = verify(folder, seats)
        from verify_piercing import read_native_rows
        counts = {}
        root = Path(folder)
        for path in sorted(root.glob("lua_player*.log")):
            rows = read_native_rows(path,root.name)
            if any(r["event"]=="SPELL_RANGE_FIXTURE" and r.get("slot_rules")=="prescribed" for r in rows):
                result["slot_rules"]="prescribed_rank_one_damage_range"
            probes = [r for r in rows if r["event"] == "CHOICE_NATIVE_PROBE"]
            if probes and "offer_kind" in probes[0]:
                count = sum(r["offer_kind"] == "spell_upgrade" for r in probes)
                counts[probes[0]["client"]] = {"original":len(probes)-count,"spell_upgrade":count,"total":len(probes)}
        if counts:
            need(len(counts)==seats,"incomplete owner input counts")
            result["native_button_presses_per_seat"] = counts
        return result
    return report

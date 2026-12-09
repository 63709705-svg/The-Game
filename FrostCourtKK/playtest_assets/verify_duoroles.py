"""Verify three native two-owner camp selections, starter builds, movement damage and partner revivals."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

from verify_piercing import read_native_rows, require

ROLES = (("CH_002", "CH_002"), ("CH_001", "CH_002"), ("CH_002", "CH_001"))
SPELLS = {"CH_001": ("SP_003", 10, 40, 1.0), "CH_002": ("SP_018", 51, 223, 1.8)}
SIGNATURE_SIZE = {"CH_001": 25, "CH_002": 33}
STAGES = ("role_selection", "camp_same", "same_growth_cards", "same_growth_hits", "camp_mixed", "starter_cards",
          "moving", "revived_p1", "revived_p2", "camp_swapped")


def inspect(path, room):
    rows = read_native_rows(path, room)
    def select(event, **fields):
        return [r for r in rows if r["event"] == event and all(r.get(k) == str(v) for k, v in fields.items())]
    def only(event, **fields):
        matched = select(event, **fields)
        require(len(matched) == 1, f"Expected one {event} {fields}, found {len(matched)}")
        return matched[0]

    end = only("DUOROLE_END", owners=2, failures=0)
    seat = int(end["client"])
    require(all(r["client"] == str(seat) for r in rows), "Log contains multiple client IDs")
    sessions = {r["session"] for r in select("READY", players=2, roster="1,2")}
    require(len(sessions) == 1 and seat in (1, 2), "Missing shared two-seat room")
    expected_cases = {f"{s}_{i}" for i in range(1, 4)
                      for s in ("prepare", "role_buttons", "role_readback", "start", "battle_ui", "return")}
    expected_cases.update(("expansion_level_2", "expansion_level_3", "owner_growth_hud", "three_rounds_returned"))
    cases = select("DUOROLE_CASE")
    counts = Counter(expected_cases)
    counts.update(("expansion_level_2","same_role_different_growth"))
    require(len(cases) == int(end["cases"]) and Counter(r["name"] for r in cases if r["pass"] == "1") == counts,
            "Missing native scenario cases")
    result, prompts = [], []
    require(len(select("ROLE_SELECT")) == 6, "Unexpected missing, extra or rejected role request")
    builds = select("DUOROLE_BUILD")
    require(len(builds) == 16, "Missing or duplicated native build snapshot")
    # Pre-signature rooms have neither the stat field nor the revised between-radii probe.
    has_signature = any("signature_size_pct" in row for row in builds)
    for round_id, pair in enumerate(ROLES, 1):
        prompt = only("DUOROLE_PROMPT", round=round_id, player=seat, option=pair[seat-1])
        require(0 < float(prompt["x"]) < int(prompt["width"]) and 0 < float(prompt["y"]) < int(prompt["height"])
                and prompt["method"] in ("os_mouse", "native_event"), "Role coordinates or input mode invalid")
        prompts.append(prompt)
        only("DUOROLE_LOCAL", round=round_id, player=seat, selected=pair[seat-1], peer=pair[2-seat])
        begin = only("DUOROLE_MOVE_BEGIN", round=round_id)
        owner_results = []
        for owner, role in enumerate(pair, 1):
            spell, base, radius, frequency = SPELLS[role]
            signature = SIGNATURE_SIZE[role] if has_signature else 0
            only("ROLE_SELECT", round=round_id, player=owner, role=role, starter=spell, accepted=1, revision=round_id)
            stages = {1:("opening","same_growth"), 2:("opening","general","upgraded","revived1","revived2"), 3:("opening",)}[round_id]
            snapshots = []
            for stage in stages:
                rank = 2 if stage in ("upgraded", "revived1", "revived2") else 1
                mixed_growth = round_id == 2 and stage != "opening"
                power = int(stage == "same_growth" and owner == 1)
                size = int((mixed_growth and owner == 1) or (stage == "same_growth" and owner == 2))
                haste = int(mixed_growth and owner == 2)
                s = only("DUOROLE_BUILD", round=round_id, player=owner, role=role, spell=spell, stage=stage,
                         rank=rank, slots=1, power=power, size=size, haste=haste)
                life = 1 + int(stage == "revived2" or (owner == 1 and stage == "revived1"))
                if has_signature:
                    require(s.get("signature_size_pct") == str(signature), "Incorrect or missing role signature")
                expected = (base*(1+.1*power)*(1 + .1*(rank-1)), radius*(100 + signature + 12*size)/100, frequency*(1 + .09*haste))
                require(all(abs(float(s[k])-v) < .001 for k, v in zip(("damage", "radius", "frequency"), expected))
                        and int(s["life"]) == life, f"Incorrect starter stats or life in round {round_id} P{owner} {stage}")
                label = f"P{owner}_·_" + ("闻烛" if role == "CH_001" else "赫照")
                require(s["label"] == label and int(s["model"]) in (200801,504017) and int(s["template"]) == 134218426,
                        "Native nameplate, owner or placeholder rig differs from the selected role")
                snapshots.append(s)
            require(len({s["native"] for s in snapshots}) == 1, "Camp starter was replaced during the same battle")
            stop = only("DUOROLE_MOVE_END", round=round_id, player=owner, spell=spell)
            start_tick, end_tick = int(begin["tick"]), int(stop["tick"])
            distance = math.hypot(float(stop["x"]) - float(stop["x0"]), float(stop["y"]) - float(stop["y0"]))
            require(distance >= 44.97, "Insufficient native displacement")
            key = stop["key"]
            hit = only("HIT_RESOLVED", round=round_id, source=owner, key=key, moving=1, spell=spell, relation="enemy")
            damage = only("DAMAGE_APPLIED", round=round_id, source=owner, key=key, spell=spell, target=hit["target"])
            native_amount = float(damage["before"]) - float(damage["actual"])
            rank = 2 if round_id == 2 else 1
            require(start_tick <= int(hit["tick"]) <= end_tick and abs(native_amount-base*(1+.1*(rank-1))) < .025,
                    "Moving starter did not remove expected real HP")
            masks = select("INPUT", round=round_id, player=owner, source="injected")
            require(any(r["mask"] == ("8" if owner == 1 else "2") and int(r["tick"]) <= start_tick for r in masks)
                    and any(r["mask"] == "0" and int(r["tick"]) >= end_tick for r in masks), "Missing owned movement key edges")
            cast_event = "CAST_COMMITTED" if spell == "SP_003" else "AREA_CAST"
            cast_field = "cast" if spell == "SP_003" else "id"
            casts = [r for r in select(cast_event, round=round_id, source=owner, spell=spell)
                     if r[cast_field] == damage["cast"] and start_tick <= int(r["tick"]) <= int(hit["tick"])]
            require(len(casts) == 1 and casts[0]["level"] == str(rank)
                    and (spell != "SP_003" or casts[0]["moving"] == "1"), "Damage lacks its owner's moving natural spell")
            own_casts = [r for r in rows if r["event"] in ("CAST_COMMITTED","AREA_CAST")
                         and r["round"] == str(round_id) and r.get("source") == str(owner)
                         and start_tick <= int(r["tick"]) <= end_tick]
            require(all(r.get("spell") == spell for r in own_casts), "Another starter fired from this seat")
            if round_id == 2:
                choices = select("CHOICE_APPLIED", round=round_id, player=owner)
                require([r["option"] for r in choices] == ["UG_007" if owner == 1 else "UG_008", spell]
                        and all(r["origin"] == "ui" for r in choices), "Incorrect independent growth")
                start = only("RESCUE_START", round=round_id, player=owner, life=1, helpers=1)
                revived = only("RESCUE_COMPLETE", round=round_id, player=owner, life=2, helpers=1, remaining=2-owner)
                only("HERO_REVIVED", round=round_id, player=owner, life=2)
                require(int(revived["tick"]) > int(start["tick"]) and float(revived["hp"]) > 0, "Incomplete native rescue")
            owner_report = dict(seat=owner, role=role, starter=spell, starter_rank=rank,
                                movement_cm=round(distance, 2), damage=round(native_amount, 2))
            if round_id == 1:
                card = "UG_006" if owner == 1 else "UG_007"
                only("CHOICE_APPLIED", round=1, player=owner, option=card, origin="ui")
                require(len(select("CHOICE_APPLIED", round=1, player=owner)) == 1, "Extra same-role growth choice")
                a = only("DUOROLE_SPLIT_BEGIN",round=1,player=owner)
                b = only("DUOROLE_SPLIT_END",round=1,player=owner,inside=a["inside"],edge=a["edge"])
                power = 56.1 if owner == 1 else 51.0
                pulse_radius = radius*(100 + signature + (12 if owner == 2 else 0))/100
                casts = [row for row in select("AREA_CAST",round=1,source=owner,spell="SP_018")
                         if int(a["tick"]) < int(row["tick"]) <= int(b["tick"])]
                require(len(casts)==1 and abs(float(casts[0]["radius"])-pulse_radius)<.015 and
                        abs(float(casts[0]["damage"])-power)<.015 and casts[0]["level"]=="1", "Incorrect independent natural pulse")
                cast = casts[0]
                center = (float(cast["x"]),float(cast["y"]))
                require(math.dist(center,(float(a["x"]),float(a["y"])))<.04,"Natural pulse center moved during range measurement")
                near,edge = (math.dist(center,(float(a[x]),float(a[y]))) for x,y in (("ix","iy"),("ex","ey")))
                edge_probe = 310 if has_signature else 236
                require(near < 150 and abs(edge-edge_probe)<1.5, "Native targets do not straddle the two radii")
                expected = {a["inside"]} | ({a["edge"]} if edge<=pulse_radius else set())
                hits = select("DAMAGE_APPLIED",round=1,source=owner,spell="SP_018",cast=cast["id"])
                require(len(hits)==len(expected) and {h["target"] for h in hits}==expected, "Same starter reached the wrong native targets")
                for id_field,hp_field in (("inside","inner_hp"),("edge","edge_hp")):
                    loss = power if a[id_field] in expected else 0
                    require(abs(float(a[hp_field])-1200)<.025 and abs(float(a[hp_field])-float(b[hp_field])-loss)<.025,
                            "Native stationary target HP differs from its owner's pulse")
                require(all(abs(float(h["before"])-float(h["actual"])-power)<.025 and h["relation"]=="enemy" for h in hits),
                        "Wrong split-growth native damage")
                owner_report["same_role_growth"] = dict(card=card,damage=power,radius_cm=pulse_radius,edge_distance_cm=round(edge,2),
                    inner_hp=float(b["inner_hp"]),edge_hp=float(b["edge_hp"]))
            owner_results.append(owner_report)
        result.append(dict(round=round_id, owners=owner_results))
    clicks = select("CHOICE_NATIVE_PROBE", source=seat)
    require([r["round"] for r in clicks]==["1","2","2"] and all(r["button"] == r["resolved"] for r in clicks),
            "Missing native upgrade buttons")
    phases = [(r["round"], r["phase"]) for r in select("TRAINING_PHASE")]
    require(all((str(i),"battle") in phases and (str(i),"result") in phases and (str(i+1),"prepare") in phases
                for i in range(1,4)), "Missing round terminal/return transition")
    synced = {"ROLE_SELECT","DUOROLE_BUILD","DUOROLE_MOVE_BEGIN","DUOROLE_MOVE_END","CHOICE_APPLIED",
              "DAMAGE_APPLIED","HERO_REVIVED","RESCUE_COMPLETE","DUOROLE_SPLIT_BEGIN","DUOROLE_SPLIT_END","DUOROLE_CASE","DUOROLE_END"}
    signature = [tuple(sorted((k,v) for k,v in r.items() if k != "client")) for r in rows if r["event"] in synced]
    return seat, sessions.pop(), signature, result, prompts


def verify(room, seats=2, os_mouse=None):
    room = Path(room)
    paths = sorted(room.glob("lua_player*.log"))
    require(len(paths) == seats == 2, "Exactly two original clients required")
    clients = [inspect(p, room.name) for p in paths]
    require({c[0] for c in clients} == {1,2} and clients[0][1:4] == clients[1][1:4],
            "Clients disagree on roles, builds, moves, native HP or revivals")
    prompts = {(int(p["round"]), c[0]): p for c in clients for p in c[4]}
    methods = {p["method"] for p in prompts.values()}
    require(len(methods) == 1 and len(prompts) == 6, "Mixed selection modes")
    method = methods.pop()
    if os_mouse is not None:
        require((method == "os_mouse") == os_mouse, "Native input method differs from requested mode")
    if method == "os_mouse":
        receipt = json.loads((room/"window_input.json").read_text("utf-8-sig"))
        require(receipt["method"] == "win32_sendinput" and receipt["run"] == room.name and not receipt.get("error")
                and len(receipt["clicks"]) == 6, "Incomplete OS click receipt")
        seen = set()
        for click in receipt["clicks"]:
            which = click["round"], click["seat"]
            p = prompts[which]
            hwnd = click["window_id"]
            require(which not in seen and click["role"] == p["option"] == click["native_receipt"]["option"]
                    and click["success"] and click["down"]["accepted"] == click["up"]["accepted"] == 1
                    and click["foreground"] == click["hit_root"] == hwnd and click["screen_xy"] == click["cursor_xy"]
                    and click["native_receipt"]["after_count"] == 1, "OS click or Y3 owner receipt mismatch")
            w, h = click["client_size"]
            vw, vh = int(p["width"]), int(p["height"])
            scale = min(w/vw, h/vh)
            require(click["x"] == round((w-vw*scale)/2 + float(p["x"])*scale) and
                    click["y"] == round((h-vh*scale)/2 + float(p["y"])*scale), "Wrong physical button coordinates")
            seen.add(which)
    return {"run": room.name, "clients": seats, "matching_events": len(clients[0][2]),
            "camp_selection_input": method, "native_role_selections": 6, "native_upgrade_selections": 6,
            "partner_revivals": 2, "rounds": clients[0][3]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", type=Path)
    print(json.dumps(verify(parser.parse_args().room), ensure_ascii=False, indent=2))

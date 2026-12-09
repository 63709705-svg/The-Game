"""Check each real card against the design catalog, the native award, and its gameplay measurement."""
import argparse
import json
from pathlib import Path

from verify_piercing import read_native_rows, require

IDS = ("UG_001", "UG_002", "UG_003", "UG_004", "UG_005", "UG_009", "UG_010", "UG_011", "UG_012", "UG_013")
RARITIES = ("素品", "精制", "秘藏", "圣遗")


def verify(log_dir):
    log = next(log_dir.glob("lua_player01_*.log"))
    events = read_native_rows(log, log_dir.name)
    catalog_file = next(Path(__file__).resolve().parents[2].glob("秘法远征_策划资料包_*/数据/combat_catalog.json"))
    catalog = {row["id"]: row for row in json.loads(catalog_file.read_text("utf-8-sig"))["items"] if row["kind"] == "upgrade"}

    def matching(kind, **filters):
        return [e for e in events if e["event"] == kind and all(e.get(k) == str(v) for k, v in filters.items())]

    def only(kind, **filters):
        rows = matching(kind, **filters)
        require(len(rows) == 1, f"{kind} expected once {filters}, got {len(rows)}")
        return rows[0]

    only("COMMON_END", failures=0, cases=10, owners=1)
    proofs = {}
    for card_id in IDS:
        card = only("COMMON_CARD", option=card_id)
        effect = only("COMMON_EFFECT", option=card_id)
        only("COMMON_CASE", name=card_id, **{"pass": "1"})
        tier = int(card["tier"])
        expected = catalog[card_id]["known_values"]["rarity_values"][tier-1]
        require(expected is not None and int(card["delta"]) == expected, f"{card_id} catalog mismatch")
        require(card["title"] == f'{catalog[card_id]["new_name"]}_·_{RARITIES[tier-1]}', f"{card_id} native title")
        delta = float(card["after"]) - float(card["before"])
        require(delta == expected, f"{card_id} displayed stat difference")
        batch = card["batch"]
        offer = only("CHOICE_OFFER", batch=batch, player=1)
        require(offer["options"].split(",")[int(card["slot"])-1] == card_id, f"{card_id} absent from ordinary draw")
        sent = only("CHOICE_INPUT_SENT", batch=batch, source=1, option=card_id, origin="ui")
        probes = [e for e in events[events.index(card):events.index(sent)] if e["event"]=="CHOICE_NATIVE_PROBE"]
        require(probes and probes[-1]["button"]==probes[-1]["resolved"] and probes[-1]["touch"]=="0",
                f"{card_id} native touch not tied to this offer")
        only("CHOICE_INPUT_SYNC", batch=batch, source=1, option=card_id, origin="ui", accepted=1)
        award = only("CHOICE_APPLIED", batch=batch, player=1, option=card_id, origin="ui")
        require(float(award["delta"]) == delta and int(award["tier"]) == tier, f"{card_id} award")
        def num(key):
            return float(effect[key])
        def near(actual, target, tolerance=.03):
            require(abs(actual-target)<=tolerance, f"{card_id} actual {actual} vs {target}")
        if card_id == "UG_001":
            near(num("max_after")-num("max_before"), delta)
            near(num("hp_after")-num("hp_before"), delta)
        elif card_id == "UG_002":
            near((num("hp_after")-num("hp_before"))*20/num("active_ticks"), float(card["after"]))
        elif card_id == "UG_003":
            near(num("native_loss"), num("raw_hit")*.99**float(card["after"]))
            only("DAMAGE_APPLIED", key=effect["hit"], round=card["round"])
        elif card_id == "UG_004":
            near(num("roll_in"),float(card["after"]))
            near(num("roll_out"),num("roll_in")+1)
            require(num("loss_in")==0 and num("loss_out")>0,"native dodge HP")
            first, second = effect["hits"].split(",")
            only("HIT_DODGED", key=first, round=card["round"])
            only("DAMAGE_APPLIED", key=second, round=card["round"])
        elif card_id == "UG_005":
            first, second = map(int, effect["ticks"].split(","))
            near((num("walk_after")/second)/(num("walk_before")/first), 1+float(card["after"])/100, .045)
        elif card_id == "UG_009":
            near(num("roll_in"),float(card["after"]))
            near(num("roll_out"),num("roll_in")+1)
            near(num("damage_in")/num("damage_out"),1.5)
            for key, critical in zip(effect["hits"].split(","),(1,0)):
                require(matching("DAMAGE_APPLIED",key=key,critical=critical,round=card["round"]), "native critical roll")
        elif card_id == "UG_010":
            near((num("actual")/num("base")-num("mult_before"))*100,delta,.15)
            require(matching("DAMAGE_APPLIED",key=effect["hit"],critical=1,round=card["round"]), "native critical amplifier")
        elif card_id == "UG_011":
            near(num("collected_cm"),240*(1+float(card["after"])/100))
            near(num("outside_cm"),num("collected_cm")+1)
            require(num("baseline_safe_cm")>240,"baseline pickup radius")
        elif card_id == "UG_012":
            near(num("observed"),num("base")*(1+float(card["after"])/100))
            require(matching("XP_TEAM",bonus_percent=int(float(card["after"])),round=card["round"]), "actual XP ledger")
        elif card_id == "UG_013":
            require(num("after_tier")>num("before_tier"),"same roll did not improve the actual card")
            def tier_at(luck):
                roll = num("roll")
                return 1 + sum(roll >= cut for cut in (710-12*luck, 960-7*luck, 1000-3*luck))
            near(num("luck"),float(card["after"]))
            near(num("before_tier"),tier_at(float(card["before"])))
            near(num("after_tier"),tier_at(float(card["after"])))
            only("COMMON_CARD_OFFER",round=card["round"],option=effect["observed_option"],roll=effect["roll"],
                 luck=effect["luck"],tier=effect["after_tier"],base_tier=tier_at(0))
        proofs[card_id]={"name":catalog[card_id]["new_name"],"round":int(card["round"]),"level":int(card["level"]),
                         "tier":RARITIES[tier-1],"native_card":card["values"].replace("_"," "),"catalog_delta":expected,
                         "effect":{k:v for k,v in effect.items() if k not in {"event","mode","client","run","option","round"}}}
    return {"run":log_dir.name,"native_clients":1,"cards":proofs}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log_dir",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    result=json.dumps(verify(args.log_dir),ensure_ascii=False,indent=2)
    if args.out: args.out.write_text(result+"\n",encoding="utf-8")
    print(result)

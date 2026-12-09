"""Reconcile RL_010 and RL_011 against each archived Y3 seat's inputs, combat and rescue receipts."""
import argparse
import json
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, require
from verify_native_relic_pools import check_pools


SIZES = {"battlerelicsolo": 1, "battlerelicpair": 2, "battlerelictrio": 3}
BASE_SHARED = set("""BATTLE_RELIC_TEST_CATALOG BATTLE_RELIC_TEST_CHEST BATTLE_RELIC_TEST_RESTART
RELIC_POOL RELIC_SCROLL_BONUS RELIC_ACQUIRED CHOICE_APPLIED HIT_DODGED DAMAGE_APPLIED TRAINING_LOCK""".split())


def verify(folder, suite):
    from verify_shock_stride import SHARED as SHOCK_SHARED, verify as verify_shock
    from verify_rescue_power import SHARED as AID_SHARED, verify as verify_aid

    count = SIZES[suite]
    prefix = suite.upper()
    files = sorted(folder.glob("lua_player??_*.log"))
    require(len(files) == count, "Missing seat logs")
    shared_events = BASE_SHARED | SHOCK_SHARED | AID_SHARED
    reference = None
    per_client = {}
    for seat, path in enumerate(files, 1):
        rows = load(path, prefix)
        require(rows[0]["client"] == str(seat) and rows[0]["run"] == folder.name, "Unexpected seat/room identity")
        end = one(rows, prefix + "_END", failures=0, owners=count)
        rows = [r for r in rows if r["_index"] <= end["_index"]]
        cases = events(rows, prefix + "_CASE")
        require(len(cases) == int(end["cases"]) and all(r["pass"] == "1" for r in cases), "Failed native case")
        require(not events(rows, "CHEST_FIXTURE_POOL"), "Scenario bypassed the ordinary release pool")
        pools = check_pools(rows,seat,count,"BATTLE_RELIC_TEST",("RL_010","RL_011"))
        owners = {"RL_010": [1], "RL_011": list(range(1,count))}
        for item, wanted in owners.items():
            received = events(rows, "RELIC_ACQUIRED", option=item)
            require(sorted(int(r["player"]) for r in received) == wanted and
                    all(r["origin"] == "choice" for r in received), f"Wrong {item} recipients")
        for owner in range(1,count+1):
            one(rows,"BATTLE_RELIC_TEST_RESTART",round=2,seat=owner,shock=0,aid=0,stacks=0,rescues=2)
        per_client[seat] = {"chests":pools,"shock":verify_shock(rows,seat,count),"aid":verify_aid(rows,seat,count)}
        current = [{k:v for k,v in r.items() if k not in ("_index","client")} for r in rows if r["event"] in shared_events]
        require(reference is None or reference == current, "Shared combat, reward or rescue sequence diverged")
        reference = current
    return {"passed":True,"room":folder.name,"suite":suite,"players":count,"cases_per_seat":len(cases),
            "shared_events":len(reference),"clients":per_client}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=SIZES)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    report = json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2)
    if args.out:
        args.out.write_text(report+"\n",encoding="utf-8")
    print(report)

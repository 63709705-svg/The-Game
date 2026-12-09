"""Verify real chest selections, healing, and XP receipts from every seat's native log."""
import argparse
import json
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, require
from verify_native_relic_pools import check_pools


SIZES={"growthrelicsolo":1,"growthrelicpair":2,"growthrelictrio":3}
SHARED=set("""GROWTH_RELIC_TEST_CATALOG GROWTH_RELIC_TEST_CHEST GROWTH_RELIC_TEST_SEEK GROWTH_RELIC_TEST_RESTART
RELIC_POOL RELIC_SCROLL_BONUS RELIC_ACQUIRED CHOICE_APPLIED TRAINING_LOCK""".split())


def verify(folder,suite):
    from verify_echo_heal import SHARED as echo_shared, verify as verify_echo
    from verify_peril_xp import SHARED as peril_shared, verify as verify_peril

    count=SIZES[suite]
    prefix=suite.upper()
    paths=sorted(folder.glob("lua_player??_*.log"))
    require(len(paths)==count,"Incorrect number of seat logs")
    reference=None
    clients={}
    for seat,path in enumerate(paths,1):
        rows=load(path,prefix)
        require(rows[0]["client"]==str(seat) and rows[0]["run"]==folder.name,"Wrong seat or run")
        end=one(rows,prefix+"_END",failures=0,owners=count)
        rows=[row for row in rows if row["_index"]<=end["_index"]]
        cases=events(rows,prefix+"_CASE")
        require(len(cases)==int(end["cases"]) and all(row["pass"]=="1" for row in cases),"Incomplete native checks")
        require(not events(rows,"CHEST_FIXTURE_POOL"),"Restricted relic test pool")
        pools=check_pools(rows,seat,count,"GROWTH_RELIC_TEST",("RL_012","RL_013"))
        owners={"RL_012":list(range(1,min(2,count)+1)), "RL_013":[1], "RL_018":[1]}
        if count>1:
            owners["RL_007"]=[1,2]
        for item,expected in owners.items():
            grants=events(rows,"RELIC_ACQUIRED",option=item)
            require(sorted(int(row["player"]) for row in grants)==expected and all(row["origin"]=="choice" for row in grants),
                    f"Unexpected owners or grant path for {item}")
        for owner in range(1,count+1):
            one(rows,"GROWTH_RELIC_TEST_RESTART",round=2,seat=owner,echo=0,peril=0,objectives=0,total=0,remainder_bp=0)
        clients[seat]={"chests":pools,"echo":verify_echo(rows,seat,count),"peril":verify_peril(rows,seat,count)}
        shared=SHARED | echo_shared | peril_shared
        trace=[{k:v for k,v in row.items() if k not in ("_index","client")} for row in rows if row["event"] in shared]
        require(reference is None or reference==trace,"Per-seat authoritative receipts differ")
        reference=trace
    return {"passed":True,"room":folder.name,"suite":suite,"players":count,"cases_per_seat":len(cases),
            "shared_events":len(reference),"clients":clients}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=SIZES)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    report=json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2)
    if args.out:
        args.out.write_text(report+"\n",encoding="utf-8")
    print(report)

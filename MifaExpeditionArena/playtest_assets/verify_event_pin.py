"""Reconstruct each owner's task-reward controls and awards from native Y3 logs."""
import argparse
import json
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, ordered, require


SIZES={"eventpinsolo":1,"eventpinpair":2,"eventpintrio":3}
SHARED=set("""SEAL_BREAK SEAL_END SEAL_REWARD_QUEUED CHOICE_OPEN CHOICE_OFFER CHOICE_CLOSE CHOICE_PINNED
CHOICE_PIN_RELEASED CHOICE_BANISHED CHOICE_CARD_ACTION_SYNC CHOICE_UNAVAILABLE CHOICE_APPLIED
CHOICE_INPUT_SYNC EVENT_PIN_MIGRATION""".split())


def verify(folder,suite):
    count=SIZES[suite]
    logs=sorted(folder.glob("lua_player??_*.log"))
    require(len(logs)==count,"Missing native sessions")
    baseline=None
    clients={}
    for seat,path in enumerate(logs,1):
        rows=load(path,suite.upper())
        require(rows[0]["run"]==folder.name and rows[0]["client"]==str(seat),"Wrong room")
        end=one(rows,suite.upper()+"_END",owners=count,failures=0)
        checked=events(rows,suite.upper()+"_CASE")
        require(len(checked)==int(end["cases"]) and all(r["pass"]=="1" for r in checked),"Native assertions failed")
        require(len(events(rows,"SEAL_BREAK"))==3,"Expected all three broken seals")
        one(rows,"SEAL_END",outcome="success")
        for owner in range(1,count+1):
            migration=one(rows,"EVENT_PIN_MIGRATION",seat=owner,initial=(2,3,0)[owner-1],result=(2,4,0)[owner-1])
            require(migration["revision"]==migration["reopened"] and migration["version"]==("0" if owner==3 else "2"),"Changed on reload")
        panels={stage:one(rows,"EVENT_PIN_PANEL",stage=stage,seat=seat) for stage in ("open","fixed","refreshed","fallback")}
        opened,fixed,refresh,fallback=panels.values()
        ordered(*panels.values())
        reward=opened["reward"]
        require(all(p["reward"]==reward and p["batch"]=="r1.EV_002" for p in panels.values()),"Refresh changed batch or reward")
        hand=opened["ids"].split(",")
        require(len(set(hand))==3 and opened["pins"]=="1" and opened["offer"]=="imprint","Invalid initial hand")
        if seat==1:
            pinned=hand[1]
            require(fixed["ids"]==opened["ids"] and refresh["fixed"]==fixed["fixed"]==pinned,"Lost fixed candidate")
            for p in (fixed,refresh):
                i=p["ids"].split(",").index(pinned)
                require(p["slot"]=="2" and p["pins"]=="0","Changed logical slot or balance")
                for coord in ("x","y"):
                    require(abs(float(p[coord].split(",")[i])-float(opened[coord].split(",")[1]))<.05,"Changed screen position")
            require(hand[0] not in refresh["ids"].split(",") and len(set(refresh["ids"].split(",")))==2,"Bad survivor hand")
            require(fallback["offer"]=="generic" and fallback["ids"]=="UG_009" and fallback["fixed"]=="none"
                    and fallback["pins"]=="0","Bad fallback or refunded cost")
            first=one(rows,"CHOICE_PINNED",reward=reward,option=pinned,slot=2,before=1,after=0)
            accepted=one(rows,"CHOICE_CARD_ACTION_SYNC",reward=reward,action="pin",reason="pinned",accepted=1)
            replay=one(rows,"CHOICE_CARD_ACTION_SYNC",reward=reward,action="pin",reason="stale_offer",accepted=0)
            release=one(rows,"CHOICE_PIN_RELEASED",reward=reward,option=pinned)
            ordered(opened,first,accepted,replay,fixed,refresh,release,fallback)
            probes=[r for r in events(rows,"CHOICE_NATIVE_PROBE",reward=reward,source=1) if r["_index"]<accepted["_index"]]
            require(len(probes)>=2 and all(r["button"]==r["resolved"] for r in probes[-2:]),"Missing native controls")
        else:
            for p in (fixed,refresh,fallback):
                require(all(p[k]==opened[k] for k in ("offer","ids","x","y","rev","pins","fixed")),"Other owner's card state changed")
        for batch,awards,missing in [("r1.EV_002",set(range(1,count+1)),set()),
                                     ("r1.EV_001",set(range(2,count+1)),{1}),
                                     ("r1.EV_004",set(),set(range(1,count+1)))]:
            payments=events(rows,"CHOICE_APPLIED",batch=batch)
            skips=events(rows,"CHOICE_UNAVAILABLE",batch=batch)
            require(sorted(int(r["player"]) for r in payments)==sorted(awards),"Incorrect or duplicated task reward")
            require(sorted(int(r["player"]) for r in skips)==sorted(missing),"Incorrect empty-pool notices")
        one(rows,"CHOICE_APPLIED",batch="r1.EV_002",player=1,option="UG_009")
        trace=[{k:v for k,v in r.items() if k not in ("_index","client")} for r in rows if r["event"] in SHARED]
        require(baseline is None or trace==baseline,"Synchronized traces differ")
        baseline=trace
        clients[str(seat)]={k:{t:p[t] for t in ("ids","rev","pins","slot","fixed","x","y")} for k,p in panels.items()}
    return {"passed":True,"suite":suite,"room":folder.name,"players":count,"cases_per_seat":len(checked),
            "shared_events":len(baseline),"clients":clients}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=SIZES)
    parser.add_argument("folder",type=Path)
    args=parser.parse_args()
    print(json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2))

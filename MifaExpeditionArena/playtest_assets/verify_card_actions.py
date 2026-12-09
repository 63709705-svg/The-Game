"""Reconcile the native owner clicks, debit, eligible cards and both Y3 simulation logs."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_build import load
from verify_imprint import events, one, ordered, require


def cards(panel):
    pairs=[entry.split(":") for entry in panel["offer"].split(",")]
    require(len({id_ for id_, _ in pairs}) == len(pairs), "Duplicate card")
    return pairs


def verify(folder, action):
    folder=Path(folder)
    prefix=action.upper()
    logs=sorted(folder.glob("lua_player??_*.log"))
    require(len(logs)==2, "Both owner logs required")
    reference=None
    panels={}
    target=None
    recorder="CHOICE_BANISHED" if action=="banish" else "CHOICE_PINNED"
    success="banished" if action=="banish" else "pinned"
    for seat,path in enumerate(logs,1):
        rows=load(path,prefix)
        require(rows[0]["client"]==str(seat) and rows[0]["run"]==folder.name,"Wrong owner/room")
        end=one(rows,prefix+"_END",owners=2,failures=0)
        cases=events(rows,prefix+"_CASE")
        require(len(cases)==int(end["cases"]) and all(c["pass"]=="1" for c in cases),"Missing cases")
        ready=one(rows,"READY",round=1,players=2,roster="1,2")
        if action=="banish":
            require(one(rows,"READY",round=2,players=2,roster="1,2")["session"]==ready["session"],"Detached restart")
        peers=[one(rows,"PEER",source=id_)["token"] for id_ in (1,2)]
        require(len(set(peers))==2,"Duplicated client")
        buy=one(rows,"META_UI_SYNC",player=1,action="buy_"+action,accepted=1)
        debit=one(rows,recorder,player=1,before=1,after=0)
        require(len(events(rows,recorder))==1,"Unexpected extra charge")
        option=debit["option"]
        requests=events(rows,"CHOICE_CARD_ACTION_SYNC",action=action)
        require(len(requests)==3,"Unexpected number of native action requests")
        ok=one(rows,"CHOICE_CARD_ACTION_SYNC",action=action,source=1,reason=success,accepted=1,option=option)
        old=one(rows,"CHOICE_CARD_ACTION_SYNC",action=action,source=1,reason="stale_offer",accepted=0,option=option)
        poor=one(rows,"CHOICE_CARD_ACTION_SYNC",action=action,source=2,reason="insufficient",accepted=0)
        require(ok["reward"]==old["reward"]==debit["reward"] and ok["revision"]==old["revision"]
                and int(ok["revision"])+1==int(debit["revision"]),"Old/duplicate request mismatch")
        ordered(buy,debit,ok,old,end)
        owner_req=ok if seat==1 else poor
        probes=[r for r in events(rows,"CHOICE_NATIVE_PROBE",source=seat,reward=owner_req["reward"])
                if r["_index"]<owner_req["_index"]]
        require(len(probes)>=2 and probes[-1]["button"]!=probes[-2]["button"]
                and all(r["resolved"]==r["button"] and r["path"] for r in probes), "Missing native action and card clicks")
        panel={r["stage"]:r for r in events(rows,prefix+"_PANEL",seat=seat)}
        stages={"removed","event","restarted"} if action=="banish" else {"locked","twice","released"}
        require(set(panel)==stages and len(events(rows,prefix+"_PANEL"))==len(stages),"Incomplete native UI evidence")
        depart=one(rows,"ACCOUNT_DEPART",round=1,seat=seat)
        require(int(depart["banishes" if action=="banish" else "pins"])==2-seat, "Wrong departure allowance")
        if action=="banish":
            target=option
            require(option=="UG_006","Unexpected blocked card")
            before=one(rows,"CHOICE_OFFER",batch="r1.level2",player=seat,kind="level")["options"].split(",")
            expected=[id_ for id_ in before if seat!=1 or id_!=option]
            require([p[0] for p in cards(panel["removed"])]==expected,"Initial candidates were changed incorrectly")
            later=one(rows,"CHOICE_OFFER",batch="r1.level16",player=seat,kind="level")
            reward=one(rows,"CHOICE_OFFER",batch="r1.EV_002",player=seat,kind="generic")
            require(len(events(rows,"SEAL_BREAK"))==3,"Incomplete real seal event")
            finish=one(rows,"SEAL_END",id="EV_002",outcome="success")
            for ids in [later["options"].split(","), reward["options"].split(","), [p[0] for p in cards(panel["event"])]]:
                require((option in ids)==(seat==2),"Block list leaked or was lost across reward pools")
            event_award=one(rows,"CHOICE_APPLIED",player=seat,batch="r1.EV_002",origin="ui")
            require(event_award["option"] in reward["options"].split(","),"Invalid event award")
            fresh=panel["restarted"]
            require(fresh["batch"]=="r2.level2" and int(fresh["banishes"])==2-seat
                    and option in [p[0] for p in cards(fresh)],"New expedition did not reset the block list")
            ordered(later,finish,reward,event_award,one(rows,"ACCOUNT_DEPART",round=2,seat=seat),fresh)
        else:
            target=option
            one(rows,"META_UI_SYNC",player=1,action="buy_reroll",accepted=1)
            one(rows,"PIN_FIXTURE",stage="extra_redraw",seat=1,account=1,for_test=2)
            rerolls=events(rows,"CHOICE_REROLLED",player=1)
            require([(r["before"],r["after"]) for r in rerolls]==[("2","1"),("1","0")],"Incorrect reroll expenditure")
            locked,twice,released=(panel[s] for s in ("locked","twice","released"))
            if seat==1:
                pos=[p[0] for p in cards(locked)].index(option)
                expected=cards(locked)[pos]
                require(locked["pinned"]==twice["pinned"]==option and cards(twice)[pos]==expected, "Moved pin or changed tier")
                for n,r in enumerate(rerolls,1):
                    case=one([r for r in cases if r["name"]==f"preserved_{n}"],"PIN_CASE")
                    require(cards(case)[pos]==expected and r["options"].split(",")[pos]==option, "Fixed card not retained by redraw")
                require(released["pinned"]=="none" and released["pins"]=="0" and option not in [p[0] for p in cards(released)],
                        "Ineligible pin was retained or refunded")
                limit=one(rows,"PIN_FIXTURE",stage="reach_soft_cap",seat=1,option=option)
                require(int(limit["grants"])>0,"No legal cap reached")
                ordered(debit,rerolls[0],rerolls[1],limit,released)
            else:
                require(cards(locked)==cards(twice)==cards(released) and locked["revision"]==twice["revision"]==released["revision"]
                        and all(p["pinned"]=="none" for p in panel.values()),"Peer cards or revision changed")
        for r in panel.values():
            award=one(rows,"CHOICE_APPLIED",player=seat,batch=r["batch"],origin="ui",reward=r["reward"])
            ordered(r,award,end)
        shared_types={recorder,"CHOICE_CARD_ACTION_SYNC","CHOICE_INPUT_SYNC","CHOICE_REROLLED","CHOICE_APPLIED","CHOICE_OFFER",
                      "ACCOUNT_DEPART","SEAL_BREAK","SEAL_END",prefix+"_FIXTURE",prefix+"_CASE",prefix+"_END"}
        shared=[{k:v for k,v in r.items() if k not in {"client","_index"}} for r in rows if r["event"] in shared_types]
        witness=(ready["session"],peers,shared)
        require(reference is None or witness==reference,"Two simulation logs diverged")
        reference=witness
        panels[seat]={stage:cards(r) for stage,r in panel.items()}
    return {"passed":True,"room":folder.name,"action":action,"option":target,"cases_per_seat":len(cases),
            "matching_events":len(shared),"seats":panels}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("banish","pin"))
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    report=json.dumps(verify(args.folder,args.action),ensure_ascii=False,indent=2)
    if args.out:
        args.out.write_text(report+"\n",encoding="utf-8")
    print(report)

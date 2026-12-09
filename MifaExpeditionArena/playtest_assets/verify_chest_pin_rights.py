"""Reconstruct room eligibility, real UI pin slots and account grants independently of the driver."""
import argparse
import json
from pathlib import Path
from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_relic_catalog import RELIC_ORDER,TEAM_ONLY

SIZES={"chestpinsolo":1,"chestpinpair":2,"chestpintrio":3}
SHARED=set("""RELIC_POOL RELIC_SCROLL_BONUS RELIC_ACQUIRED CHEST_SPAWN CHEST_END CHEST_EXTRA_RESERVED
CHOICE_APPLIED CHOICE_PINNED CHOICE_PIN_RELEASED CHOICE_BANISHED CHOICE_CARD_ACTION_SYNC CHOICE_INPUT_SYNC
RIGHTS_LEGACY RIGHTS_DUAL RIGHTS_START RIGHTS_CHEST ACCOUNT_RELIC_QUEST ACCOUNT_DEPART""".split())
ITEM="RL_015"


def verify_account(rows,count):
    for who in range(1,count+1):
        legacy=one(rows,"RIGHTS_LEGACY",seat=who,balance=650,hunt=int(who==1))
        for stage,locked,unlocked in (("first",who!=2,who==2),("frozen",who!=2,who<=2),("reopened",who>2,who<=2)):
            snapshot=one(rows,"RIGHTS_START",stage=stage,seat=who,locked=int(locked),account=int(unlocked),pins=1)
            ordered(legacy,snapshot)
    for who in range(1,min(count,2)+1):
        dual=one(rows,"RIGHTS_DUAL",seat=who,result="submitted",repeats="already_present",second="unchanged",
                 tasks=2,grants=ITEM,hunt=int(who==1))
        require(int(dual["new"])==int(dual["old"])+1 and dual["new"]==dual["reopened"],"Grant did not survive re-open")
        ops=events(rows,"ACCOUNT_RELIC_QUEST",seat=who,receipt=dual["receipt"])
        require([op["status"] for op in ops]==["submitted","already_present"],"One unique account transaction required")


def verify_pools(rows,count):
    sources={}
    for stage,round_id,source in [("n1",1,"natural"),("x1",1,"extra"),("n2",2,"natural"),("x2",2,"extra")]:
        physical=one(rows,"RIGHTS_CHEST",stage=stage,source=source)
        one(rows,"CHEST_END",id=physical["chest"],outcome="opened",round=round_id)
        for who in range(1,count+1):
            pool=events(rows,"RELIC_POOL",player=who,batch=physical["batch"],source=source)[0]
            def expected(reference,exclude_scroll):
                allowed=set(RELIC_ORDER) - (TEAM_ONLY if count==1 else set())
                if exclude_scroll: allowed.discard("RL_016")
                if who>2 or (who==1 and round_id==1): allowed.discard(ITEM)
                for event in ("RELIC_ACQUIRED","CHOICE_BANISHED"):
                    for row in events(rows,event,round=round_id,player=who):
                        if row["_index"]<reference["_index"]: allowed.discard(row["option"])
                return allowed
            def compare_pool(row,extra):
                pool_=row["pool"].split(",")
                require(len(pool_)==len(set(pool_)) and set(pool_)==expected(row,extra),f"{stage} P{who}: incorrect personal source pool")
                return {"count":len(pool_),"eligible":ITEM in pool_}
            sources[f"{stage}_p{who}"]=compare_pool(pool,source=="extra")
            require(set(pool["options"].split(","))<=set(pool["pool"].split(",")),"Offered forbidden relic")
            if source=="natural" and who<=2:
                one(rows,"RELIC_ACQUIRED",round=round_id,player=who,chest=physical["chest"],option="RL_016")
                bonus=one(rows,"RELIC_SCROLL_BONUS",round=round_id,player=who,chest=physical["chest"],count=1)
                sources[f"bonus{round_id}_p{who}"]=compare_pool(bonus,True)
                require(bonus["option"] in bonus["pool"].split(","),"Direct bonus outside legal list")
                one(rows,"RELIC_ACQUIRED",round=round_id,player=who,chest=physical["chest"],origin="scroll_bonus",option=bonus["option"])
        if source=="natural": one(rows,"CHEST_EXTRA_RESERVED",round=round_id,parent=physical["chest"])
    require(len(events(rows,"CHEST_END",outcome="opened"))==4,"Unexpected physical chest count")
    require(not sources["bonus1_p1"]["eligible"] and sources["bonus2_p1"]["eligible"],"Two account entitlements not exercised")
    return sources


def verify_panels(rows,owner,count):
    panel=lambda stage: one(rows,"RIGHTS_PANEL",stage=stage,seat=owner)
    def hand(r):return r["ids"].split(",")
    for op in ("n1","x2"):
        before,after=panel(op+"_open"),panel(op+"_fixed")
        require(before["ids"]==after["ids"] and before["pins"]=="1" and before["pinned"]=="none","Wrong fresh hand")
        if owner==1:
            pinned=one(rows,"CHOICE_PINNED",reward=before["reward"],player=owner,slot=2,before=1,after=0)
            require(after["pins"]=="0" and after["pinned"]==pinned["option"]==hand(before)[1] and after["slot"]=="2","Pin spent or displayed incorrectly")
            accepted=one(rows,"CHOICE_CARD_ACTION_SYNC",reward=before["reward"],action="pin",source=owner,reason="pinned")
            replay=one(rows,"CHOICE_CARD_ACTION_SYNC",reward=before["reward"],action="pin",source=owner,reason="stale_offer")
            probes=[r for r in events(rows,"CHOICE_NATIVE_PROBE",reward=before["reward"],source=owner) if r["_index"]<accepted["_index"]]
            require(len(probes)>=2 and all(r["button"]==r["resolved"] for r in probes[-2:]),"Missing native pin action/target control")
            ordered(before,pinned,accepted,replay,after)
        else:
            require(before["revision"]==after["revision"] and after["pins"]=="1" and after["pinned"]=="none","Other seat changed on pin")
    fixed,fresh=panel("n1_fixed"),panel("n1_refreshed")
    if owner==1:
        require(fixed["pinned"]==fresh["pinned"]==hand(fresh)[1] and fresh["slot"]=="2" and fresh["pins"]=="0","Refresh lost pin")
        for key in ("x","y"):
            require(abs(float(fixed[key].split(",")[1])-float(fresh[key].split(",")[1]))<.05,"Card physically moved")
        require(hand(fixed)[0] not in hand(fresh) and len(hand(fresh))==2 and len(set(hand(fresh)))==2,"Banish retained or duplicated a card")
    else: require(fresh["ids"]==fixed["ids"] and fresh["revision"]==fixed["revision"],"Other seat modified by banish")
    extra=panel("x1_open")
    require(extra["pinned"]=="none" and extra["pins"]==("0" if owner==1 else "1"),"Direct bonus took pin or parent pin carried")
    if owner==1:
        extra2=panel("x2_fixed")
        if count>1:
            left=panel("x2_after_leave")
            if count==3:
                require(left["pinned"]==extra2["pinned"]==hand(left)[1] and left["slot"]=="2"
                        and int(left["revision"])>int(extra2["revision"]),"Three-to-two refresh lost fixed card")
                require(all(left[axis].split(",")[1]==extra2[axis].split(",")[1] for axis in ("x","y")),
                        "Three-to-two refresh moved the physical pinned control")
            else:require(left["pinned"]=="none" and extra2["pinned"] not in hand(left),"Party-only pin remained after second seat left")
        cleared=panel("x2_released")
        require(cleared["pins"]=="0" and cleared["pinned"]=="none" and extra2["pinned"] not in hand(cleared),"Ineligible pin not released")
        one(rows,"CHOICE_PIN_RELEASED",reward=extra2["reward"],option=extra2["pinned"],reason="ineligible" if count==2 else "banished")
    elif count==3 and owner==2:
        own=panel("x2_fixed")
        for stage in ("x2_after_leave","x2_released"):
            other=panel(stage)
            require(all(own[k]==other[k] for k in ("ids","revision","pins","pinned","bans","x","y")),
                    "Unrelated seat changed when the other pin refreshed or was released")
    return {"natural_before":hand(fixed),"natural_refreshed":hand(fresh),"pinned":fresh["pinned"],"extra_start_balance":int(extra["pins"])}


def verify(folder,suite):
    count=SIZES[suite]
    logs=sorted(folder.glob("lua_player??_*.log"))
    require(len(logs)==count,"Missing client logs")
    trace=None;clients={};cases=None
    for seat,path in enumerate(logs,1):
        rows=load(path,suite.upper())
        require(rows[0]["run"]==folder.name and rows[0]["client"]==str(seat),"Wrong room or seat")
        end=one(rows,suite.upper()+"_END",failures=0,owners=count)
        checks=events(rows,suite.upper()+"_CASE")
        require(all(x["pass"]=="1" for x in checks) and len(checks)==int(end["cases"]),"Failed smoke checks")
        require(cases is None or cases==len(checks),"Client case count differed");cases=len(checks)
        verify_account(rows,count)
        clients[str(seat)]={"pools":verify_pools(rows,count),"pin":verify_panels(rows,seat,count)}
        events_seen=[{k:v for k,v in r.items() if k not in ("client","_index")} for r in rows if r["event"] in SHARED]
        require(trace is None or trace==events_seen,"Client reward/eligibility traces differ")
        trace=events_seen
    return {"passed":True,"suite":suite,"room":folder.name,"players":count,"cases_per_seat":cases,"shared_events":len(trace),"clients":clients}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=SIZES);parser.add_argument("folder",type=Path)
    args=parser.parse_args()
    print(json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2))



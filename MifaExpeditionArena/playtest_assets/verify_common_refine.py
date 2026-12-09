"""Recompute RL_015 from confirmed ordinary cards and measured native target health."""
import argparse
import json
from pathlib import Path
from math import isclose

from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_relic_catalog import TEAM_ONLY
from verify_relic_chests import native_pick

SIZES={"refinesolo":1,"refinepair":2,"refinetrio":3}
SHARED=set("""REFINE_STATE REFINE_HAND REFINE_REPLAY REFINE_HIT REFINE_TEST_CHEST RELIC_POOL RELIC_ACQUIRED
RELIC_COMMON_REFINE CHOICE_APPLIED CHOICE_INPUT_SYNC CHOICE_REROLLED CHOICE_REROLL_SYNC DAMAGE_APPLIED
XP_LEVEL RESCUE_COMPLETE RELIC_RESCUE_POWER TRAINING_LOCK""".split())


def verify_client(rows,seat,count):
    catalog=one(rows,"REFINE_TEST_CATALOG")["cards"].split(",")
    require(len(catalog)==len(set(catalog))==24 and "RL_015" in catalog,"Missing full released catalog")
    pool=one(rows,"RELIC_POOL",batch="r1.chest.ob014_1",player=seat,source="natural")
    require(set(pool["pool"].split(","))==set(catalog)-(TEAM_ONLY if count==1 else set()),"Incorrect natural chest eligibility")
    panel=one(rows,"REFINE_TEST_PANEL",reward=pool["reward"],seat=seat)
    selection=native_pick(rows,seat,pool["reward"])
    require(panel["cards"]==pool["options"] and panel["picked"]==selection["option"],"Natural chest panel mismatch")
    ordered(pool,panel,selection)
    item=one(rows,"RELIC_ACQUIRED",option="RL_015",player=1,origin="choice")
    require(len(events(rows,"RELIC_ACQUIRED",option="RL_015"))==1,"Wrong or duplicate owner")
    require([int(r["level"]) for r in events(rows,"XP_LEVEL",round=1)]==list(range(2,17)),"Skipped genuine upgrade")
    # Rebuild eligible active decisions by joining the received option to the hand actually shown and committed.
    earned=[]
    hands=events(rows,"REFINE_HAND",seat=1)
    require(len(hands)==15,"Missing level hand")
    for h in hands:
        award=one(rows,"CHOICE_APPLIED",reward=h["reward"],player=1,option=h["option"])
        ordered(h,award)
        require(h["kind"]=="level" and h["tier"]==award["tier"],"Confirmed tier changed")
        if h["level"]=="16":
            require(h["tier"]=="1" and h["category"]=="generic" and award["origin"]=="timeout","Timeout coverage")
        else:
            actual=one(rows,"CHOICE_INPUT_SYNC",reward=h["reward"],source=1,reason="applied",accepted=1,origin="ui")
            require(actual["option"]==h["option"],"Owner selection differs from receipt")
        if h["category"]=="generic" and h["tier"]=="1" and award["origin"]!="timeout":
            earned.append((h,award))
    require([h["level"] for h,_ in earned]==["4","12"],"Unexpected eligible neutral cards")
    # Native button evidence is written only by the seat owning that panel.
    for hand in events(rows,"REFINE_HAND",seat=seat):
        if hand["level"]!="16":
            picked=native_pick(rows,seat,hand["reward"])
            require(picked["option"]==hand["option"],"Shown option was not selected through its own client")
    payments=events(rows,"RELIC_COMMON_REFINE")
    require(len(payments)==2,"Extra or missing stacks across all seats, hands or rounds")
    for i,((h,award),payment) in enumerate(zip(earned,payments),1):
        ordered(item,h,award,payment)
        require(payment["batch"]==award["batch"] and payment["reward"]==award["reward"] and payment["tier"]=="1" and
                payment["option"]==h["option"] and payment["origin"]=="ui" and payment["player"]=="1" and
                int(payment["before"])==i-1 and int(payment["after"])==int(payment["crit_bonus"])==i,"Mismatched stack receipt")
    redraw=one(rows,"CHOICE_REROLLED",player=1)
    require(redraw["before"]=="1" and redraw["after"]=="0","Missing paid redraw")
    upper=one(rows,"REFINE_HAND",seat=1,level=8)
    require(upper["tier"]=="2" and upper["reward"]==redraw["reward"] and upper["revision"]==redraw["revision"],"Unverified replacement hand")
    repeats={"duplicate":"already_submitted","second_duplicate":"already_submitted","old_hand":"stale_offer","old_round":"wrong_round"}
    for stage,reason in repeats.items():
        attempt=one(rows,"REFINE_REPLAY",stage=stage,reason=reason)
        response=one(rows,"CHOICE_INPUT_SYNC",source=1,reward=attempt["reward"],option=attempt["option"],reason=reason)
        require(response["accepted"]==str(int(reason=="already_submitted")),"Wrong idempotent reply")
        ordered(response,attempt)
    for owner in range(1,count+1):
        n=int(owner==1)
        for stage,value in {"zero":0,"visible":0,"peers_confirmed":0,"one":1,"redraw":1,"higher":1,"two":2,"timeout":2,"restart":0}.items():
            state=one(rows,"REFINE_STATE",seat=owner,stage=stage,stacks=n*value)
            require(state["held"]==str(n*int(stage!="restart")),"Ownership crossed seats or rounds")
        if owner>1:
            h=one(rows,"REFINE_HAND",level=4,seat=owner,tier=1,category="generic")
            confirm=one(rows,"CHOICE_APPLIED",reward=h["reward"],option=h["option"],origin="ui")
            ordered(confirm,one(rows,"REFINE_STATE",stage="peers_confirmed",seat=1),payments[0])
    stages={"zero":(0,0),"one":(1,0),"two":(2,0),"restart":(0,0)}
    if count>1:
        stages["synergy"]=(2,1)
        rescue=one(rows,"RESCUE_COMPLETE",player=count)
        aid=one(rows,"RELIC_RESCUE_POWER",player=1,receipt=rescue["receipt"],stacks=1)
        ordered(rescue,aid,one(rows,"REFINE_STATE",stage="synergy",seat=1))
    measurements={}
    for stage,(n,a) in stages.items():
        measurements[stage]={}
        for owner in range(1,count+1):
            stacks,aid=(n,a) if owner==1 else (0,0)
            values={}
            for face,label in ((100,"normal"),(1,"critical")):
                sample=one(rows,"REFINE_HIT",stage=stage,seat=owner,face=face,stacks=stacks,aid=aid)
                impact=one(rows,"DAMAGE_APPLIED",key=sample["key"],source=owner,target=sample["foe"],kind="spell",spell="SP_003",
                           crit_roll=face,critical=int(face==1))
                delta=float(sample["before"])-float(sample["after"])
                wanted=10*(1+.10*aid)*(1.5+.30*aid+.01*stacks if face==1 else 1)
                require(isclose(delta,wanted,abs_tol=.012) and isclose(float(impact["amount"]),delta,abs_tol=.012),"Wrong target HP loss")
                ordered(impact,sample)
                values[label]=round(delta,6)
            measurements[stage][str(owner)]=values
    return {"accepted":[{"level":int(h["level"]),"option":h["option"],"reward":h["reward"]} for h,_ in earned],
            "rerolled":upper["option"],"shots":measurements}


def verify(folder,suite):
    count=SIZES[suite]
    paths=sorted(folder.glob("lua_player??_*.log"))
    require(len(paths)==count,"Missing client logs")
    reference=None
    clients={}
    for seat,path in enumerate(paths,1):
        rows=load(path,suite.upper())
        require(rows[0]["run"]==folder.name and rows[0]["client"]==str(seat),"Wrong seat or room")
        end=one(rows,suite.upper()+"_END",owners=count,failures=0)
        rows=[r for r in rows if r["_index"]<=end["_index"]]
        cases=events(rows,suite.upper()+"_CASE")
        require(len(cases)==int(end["cases"]) and all(r["pass"]=="1" for r in cases),"Incomplete native checks")
        clients[str(seat)]=verify_client(rows,seat,count)
        trace=[{k:v for k,v in r.items() if k not in ("_index","client")} for r in rows if r["event"] in SHARED]
        require(reference is None or trace==reference,"Client logs disagree")
        reference=trace
    return {"passed":True,"suite":suite,"room":folder.name,"players":count,"cases_per_seat":len(cases),"shared_events":len(reference),"clients":clients}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=SIZES)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    data=json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2)
    if args.out: args.out.write_text(data+"\n",encoding="utf8")
    print(data)


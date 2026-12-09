"""Reconcile RL_012 owner HP, team shares, true objective completions and chronological acquisitions."""
from math import isclose
from verify_imprint import events, one, ordered, require

SHARED=set("ECHO_BEFORE ECHO_AFTER ECHO_OBJECTIVE POTION_PICKUP POTION_SHARE SEAL_END SPORE_END".split())


def close(a,b):
    require(isclose(float(a),float(b),abs_tol=.002),f"Echo health mismatch {a} vs {b}")


def verify(rows,seat,count):
    events_ok=[one(rows,"SEAL_END",id="EV_002",outcome="success"),one(rows,"SPORE_END",id="EV_001",outcome="success")]
    require(len(events(rows,"SEAL_BREAK"))==3 and len(events(rows,"SPORE_PICKUP"))==int(events_ok[1]["total"]),
            "Missing physical seal/spore completions")
    messages=[one(rows,"ECHO_OBJECTIVE",id=e["id"],objectives=n,source="world",replay="unchanged") for n,e in enumerate(events_ok,1)]
    awards=[one(rows,"RELIC_ACQUIRED",player=s,option="RL_012") for s in range(1,min(count,2)+1)]
    ordered(events_ok[0],messages[0],awards[0],events_ok[1],messages[1])
    if count>1:ordered(awards[1],events_ok[0])
    for k in ("SEAL_REWARD_QUEUED","SPORE_REWARD_QUEUED"):
        require(len(events(rows,k))==count,"Missing or repeated objective reward")
    reports={}
    for stage in ("base","before",*(["early_owner"] if count>1 else []),"retro","two","cap"):
        snapshots=[one(rows,"ECHO_BEFORE",stage=stage,seat=i) for i in range(1,count+1)]
        who=2 if stage=="early_owner" else 1
        current=snapshots[who-1];id_=current["bottle"]
        n=0 if stage=="base" else 2 if stage in ("two","cap") else 1
        has_echo=stage in ("early_owner","retro","two","cap")
        has_share=count>1 and who==1
        pick=one(rows,"POTION_PICKUP",id=id_,player=who)
        ordered(one(rows,"POTION_DROP",id=id_),current,pick)
        require(all(e["objectives"]==str(n) and e["picker"]==str(who) and e["bottle"]==id_ for e in snapshots),
                "Wrong number of objectives, winner or bottle")
        require(current["echo"]==str(int(has_echo)) and current["share"]==str(int(has_share)), "Unexpected picker relics")
        requested=20*(1+.3*n) if has_echo else 20
        restored=min(float(current["max"])-float(current["hp"]),requested)
        close(pick["healing"],requested);close(pick["restored"],restored);close(pick["before"],current["hp"])
        close(pick["after"],float(current["hp"])+restored)
        shares=events(rows,"POTION_SHARE",id=id_)
        require(len(shares)==(count-1 if has_share else 0),"Repeated or missing share")
        actual=[]
        for i,pre in enumerate(snapshots,1):
            post=one(rows,"ECHO_AFTER",stage=stage,bottle=id_,seat=i,replay="gone")
            ordered(pre,pick,post)
            held=(i==1 and stage in ("retro","two","cap")) or i==2
            require(pre["echo"]==str(int(held)),"Wrong recipient or picker ownership")
            close(pre["bonus"],30*n if held else 0)
            increment=restored if i==who else min(float(pre["max"])-float(pre["hp"]),restored/2) if has_share else 0
            if i!=who and has_share:
                s=one(rows,"POTION_SHARE",id=id_,ally=i,player=who)
                ordered(pick,s,post)
                close(s["requested"],restored/2);close(s["restored"],increment)
            change=float(post["hp"])-float(pre["hp"])
            close(change,increment)
            actual.append(round(change,6))
        reports[stage]={"picker":who,"objectives":n,"request":requested,"hp_delta":actual}
    return reports

"""Reconstruct RL_020 personal upgrade counts, natural rarity, guaranteed offers, replay and actual gains."""
import argparse
import json
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, ordered, require
from verify_relic_chests import native_pick
from verify_relic_catalog import catalog


SHARED = set("""READY PEER ROLE_SELECT ACCOUNT_DEPART OMEN_CATALOG OMEN_LUCK_SETUP OMEN_QUALITY_SEED OMEN_CHEST_SEED OMEN_SEEDED_PICKUP
XP_PICKUP XP_TEAM XP_LEVEL XP_REWARD_QUEUED RELIC_POOL RELIC_ACQUIRED RELIC_OMEN_LEVEL RELIC_OMEN_OFFER
CHOICE_REROLLED CHOICE_REROLL_SYNC CHOICE_INPUT_SYNC CHOICE_APPLIED CHOICE_OFFER CHOICE_OPEN CHOICE_CLOSE
COMMON_CARD_OFFER OMEN_GAIN""".split())
TIERS = ["", "素品", "精制", "秘藏", "圣遗"]
NAMES = dict(UG_001="壮息",UG_002="复息",UG_003="筑壁",UG_004="轻避",UG_005="疾步",UG_006="强术",
             UG_007="扩术",UG_008="疾术",UG_009="准术",UG_010="锐术",UG_011="广引",UG_012="精进",
             UG_013="好运",SP_003="逐影珠",SP_007="伏燃印",SP_013="蚀光涡")


def tier(luck, roll):
    return 1 + (roll>=710-12*luck) + (roll>=960-7*luck) + (roll>=1000-3*luck)


def cards(row):
    result=[]
    for segment in row["cards"].split(","):
        id_, rarity, marked, roll, delta=segment.split(":")
        result.append(dict(id=id_, name=NAMES.get(id_,id_), tier=int(rarity), rarity=TIERS[int(rarity)],
                           guarantee=bool(int(marked)), roll=None if roll=="-" else int(roll), delta=float(delta)))
    require(len({c["id"] for c in result})==len(result) and 0<len(result)<=3, "Duplicate or missing card")
    return result


def acquisitions(rows,seat,size):
    chest="ob014_1"
    item="RL_020" if seat==1 else "RL_014"
    box=one(rows,"CHEST_SPAWN",id=chest,source="natural")
    seed=one(rows,"OMEN_CHEST_SEED",chest=chest)
    opened=one(rows,"CHEST_END",id=chest,source="natural",outcome="opened")
    pool=one(rows,"RELIC_POOL",player=seat,seats=size,chest=chest,source="natural")
    panel=one(rows,"OMEN_PANEL",stage="chest",seat=seat,reward=pool["reward"],kind="relic",luck=10,raw=10)
    require(set(pool["pool"].split(","))==catalog(rows,"OMEN_CATALOG",8,size)
            and [c["id"] for c in cards(panel)]==pool["options"].split(","), "Catalog/actual owner panel mismatch")
    picked=native_pick(rows,seat,pool["reward"])
    aw=one(rows,"RELIC_ACQUIRED",player=seat,option=item,reward=pool["reward"],origin="choice")
    require(len(events(rows,"CHEST_SPAWN"))==1 and len(events(rows,"RELIC_ACQUIRED"))==size and picked["option"]==item,
            "Unexpected chest or ownership")
    ordered(box,seed,opened,pool,panel,picked,aw)
    return aw, int(seed["seed"])


def inspect(rows,seat,size):
    setup=one(rows,"OMEN_LUCK_SETUP",seat=seat,trait=2,delta=8,raw=10,card="UG_013",tier=4)
    aw, chest_seed=acquisitions(rows,seat,size)
    one(rows,"ROLE_SELECT",player=seat,role="CH_001",accepted=1)
    seed=one(rows,"OMEN_QUALITY_SEED")
    actual_levels=events(rows,"XP_LEVEL")
    require([int(r["level"]) for r in actual_levels]==list(range(2,15)), "Unexpected shared team level sequence")
    require([int(r["level"]) for r in events(rows,"XP_REWARD_QUEUED",player=seat)]==list(range(2,15)),
            "Missing individual reward")
    counts=events(rows,"RELIC_OMEN_LEVEL")
    require([(int(r["player"]),int(r["count"]),int(r["level"]),int(r["due"])) for r in counts]
            ==[(1,n,n+4,int(n%5==0)) for n in range(1,11)], "Wrong personal counter or extra increment on replay/child/other seat")
    require(len(events(rows,"RELIC_OMEN_OFFER"))==(3 if size==2 else 2), "Wrong number of actual guaranteed hands")
    require([int(r["level"]) for r in events(rows,"OMEN_SEEDED_PICKUP",seed=seed["seed"])]==[4,8],
            "Same seed must drive both comparison levels")
    claims={}
    for level, lvl in enumerate(actual_levels,2):
        batch=lvl["batch"]
        n=level-4
        owned=seat==1 and level>4
        due=owned and n in (5,10)
        rq=one(rows,"XP_REWARD_QUEUED",player=seat,batch=batch)
        id_=rq["reward"]
        panel=one(rows,"OMEN_PANEL",stage=f"level{level}",seat=seat,level=level,batch=batch,reward=id_,
                  kind="level",count=n if owned else 0,due=int(due),raw=10,luck=0 if owned else 10,rev=1)
        hand=cards(panel)
        if level<=4:
            ordered(setup,lvl,panel,aw)
        else:
            ordered(aw,lvl,rq,panel)
        if owned:
            fact=one(rows,"RELIC_OMEN_LEVEL",reward=id_,player=seat,count=n,level=level,raw_luck=10,luck=0,due=int(due))
            ordered(lvl,fact,rq,panel)
        def verify_mark(p, h, revision):
            marked=[(index+1,c["id"]) for index,c in enumerate(h) if c["guarantee"]]
            if due:
                require(len(marked)==1 and "圣遗保底" in p["subtitle"] and "定期奇遇" in p["subtitle"],"Missing specific guaranteed card or owner subtitle")
                i, card=marked[0]
                require(p["marked"]==card and h[i-1]["tier"]==4 and card.startswith("UG_"),"Marked option is not a legendary generic card")
                fact=one(rows,"RELIC_OMEN_OFFER",reward=id_,player=seat,count=n,level=level,option=card,slot=i,tier=4,revision=revision)
                ordered(fact,p)
            else:
                require(not marked and p["marked"]=="none" and "圣遗保底" not in p["subtitle"],"Natural item misclassified as guarantee")
        verify_mark(panel,hand,1)
        for i,entry in enumerate(hand,1):
            if entry["roll"] is None or entry["guarantee"]: continue
            expected_luck=0 if owned else 10
            native=one(rows,"COMMON_CARD_OFFER",player=seat,level=level,slot=i,option=entry["id"],roll=entry["roll"],luck=expected_luck)
            require(entry["tier"]==int(native["tier"])==tier(expected_luck,entry["roll"]),"Natural item rarity contradicts the true roll")
        final=panel
        if size==2 and level==9:
            final=one(rows,"OMEN_PANEL",stage="redraw",seat=seat,reward=id_,level=9,rev=2 if seat==1 else 1)
            verify_mark(final,cards(final),2 if seat==1 else 1)
            if seat==1:
                redrawn=one(rows,"CHOICE_REROLLED",player=seat,reward=id_,before=1,after=0,revision=2)
                accepted=one(rows,"CHOICE_REROLL_SYNC",source=1,reward=id_,accepted=1,reason="rerolled")
                replay=one(rows,"OMEN_OLD_INPUT",reward=id_,revision=1)
                stale=one(rows,"CHOICE_INPUT_SYNC",source=1,reward=id_,option=replay["option"],reason="stale_offer",accepted=0)
                ordered(panel,redrawn,accepted,replay,stale,final)
                require([c["id"]+str(c["tier"]) for c in hand]!=[c["id"]+str(c["tier"]) for c in cards(final)],
                        "Paid redraw did not change the personal offer")
            else:
                require(hand==cards(final) and panel["luck"]==final["luck"] and panel["count"]==final["count"], "Teammate's hand changed on owner redraw")
        chosen=native_pick(rows,seat,id_)
        sel=next(c for c in cards(final) if c["id"]==chosen["option"])
        gain=one(rows,"OMEN_GAIN",seat=seat,reward=id_,option=sel["id"])
        ordered(final,chosen,gain)
        require(int(chosen["tier"])==sel["tier"] and float(chosen["delta"])==sel["delta"], "Confirmed wrong option tier or card delta")
        if sel["id"].startswith("UG_"):
            require(float(gain["after"])-float(gain["before"])==sel["delta"] and sel["delta"]>0, "Actual owner build failed to gain card's stats")
        elif sel["id"].startswith("SP_"):
            require(float(gain["after"])==float(chosen["after"]) and float(gain["before"])==float(chosen["before"])
                    and float(gain["after"])>float(gain["before"]), "Actual spell rank of the recipient did not advance")
        if due:
            require(sel["guarantee"], "Due owner did not actually take the legendary")
        if size==2 and level==9 and seat==1:
            dup=one(rows,"CHOICE_INPUT_SYNC",reward=id_,source=seat,option=sel["id"],reason="already_submitted",accepted=1)
            peer_award=one(rows,"CHOICE_APPLIED",batch=batch,player=2,origin="ui")
            ordered(chosen,gain,dup,peer_award)
            require(gain["peer_before"]==gain["peer_after"] and len(events(rows,"CHOICE_APPLIED",reward=id_,player=1))==1,
                    "Unsubmitted peer gained/replay re-awarded")
        claims[level]={"ordinal":n if owned else None,"natural_luck":int(final["luck"]),"initial":hand,
                       "final":cards(final),"selected":sel["name"],"reward":id_,"guarantee":due,
                       "selected_id":sel["id"],"selected_tier":sel["tier"],"stock_before":float(gain["before"]),"stock_after":float(gain["after"]),
                       "peer_stock_before":float(gain["peer_before"]),"peer_stock_after":float(gain["peer_after"])}
    require(events(rows,"OMEN_PANEL",stage="level5_child1",kind="spell_upgrade",seat=seat), "New-spell follow-up did not exercise excluded subreward")
    for p in events(rows,"OMEN_PANEL",seat=seat):
        if p["kind"] in ("spell_upgrade","attune"):
            require(p["due"]=="0" and p["count"]=="0" and p["marked"]=="none","Subreward counted toward the relic")
            native_pick(rows,seat,p["reward"])
    first=int(seed["first" if seat==1 else "other"])
    before,after=(claims[lv]["initial"][0] for lv in (4,8))
    require(before["roll"]==after["roll"]==first and before["tier"]==4 and after["tier"]==(3 if seat==1 else 4)
            and not before["guarantee"] and not after["guarantee"], "Equal real rarity draw did not distinguish capped luck from a natural legendary")
    return {"chest_seed":chest_seed,"ordinary_relic":aw["option"],"rarity_seed":int(seed["seed"]),
            "same_roll_before_and_after":first,"before_tier":before["tier"],"after_tier":after["tier"],"levels":claims}


def verify(folder,suite):
    folder=Path(folder)
    size={"omensolo":1,"omenpair":2}[suite]
    logs=sorted(folder.glob("lua_player??_*.log"))
    require(len(logs)==size,"Wrong client log count")
    owners,prior={},None
    for seat,path in enumerate(logs,1):
        prefix=suite.upper()
        rows=load(path,prefix)
        require(rows[0]["run"]==folder.name and rows[0]["client"]==str(seat) and not events(rows,"CHEST_FIXTURE_POOL"),"Wrong room, client or fixture catalog")
        one(rows,"READY",players=size,roster="1" if size==1 else "1,2")
        for p in range(1,size+1):
            one(rows,"PEER",source=p)
        end=one(rows,prefix+"_END",owners=size,failures=0)
        cases=events(rows,prefix+"_CASE")
        require(len(cases)==int(end["cases"]) and all(r["pass"]=="1" for r in cases),"Incomplete native checks")
        owners[seat]=inspect(rows,seat,size)
        sync=[{k:v for k,v in r.items() if k not in {"client","_index"}} for r in rows if r["event"] in SHARED|{prefix+"_CASE",prefix+"_END"}]
        require(prior is None or prior==sync,"Clients disagree on authoritative facts")
        prior=sync
    if size==2:
        for level in range(2,15):
            for seat in (1,2):
                own,peer=owners[seat]["levels"][level],owners[3-seat]["levels"][level]
                expected_peer_delta=0
                if level!=9 and own["selected_id"]==peer["selected_id"]:
                    expected_peer_delta=peer["stock_after"]-peer["stock_before"]
                require(own["peer_stock_after"]-own["peer_stock_before"]==expected_peer_delta,
                        f"Another seat's selection modified P{3-seat}'s build at level {level}")
    return {"passed":True,"suite":suite,"room":folder.name,"cases_per_seat":len(cases),"authoritative_events":len(prior),"owners":owners}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=("omensolo","omenpair"))
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    result=json.dumps(verify(args.folder,args.suite),ensure_ascii=False,indent=2)
    if args.out:
        args.out.write_text(result+"\n",encoding="utf-8")
    print(result)

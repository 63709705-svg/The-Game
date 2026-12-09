"""Replay the two original clients' XP, eligible offers, native clicks, ranks and personal rewards."""
import argparse
import json
from math import isclose
from pathlib import Path

from verify_build import load
from verify_imprint import events, one, ordered, require


def native_receipt(rows, seat, reward):
    applied = one(rows, "CHOICE_APPLIED", player=seat, reward=reward, origin="ui")
    key = dict(batch=applied["batch"], reward=reward, source=seat)
    button = one(rows, "CHOICE_NATIVE_PROBE", touch=0, **key)
    require(button["button"] == button["resolved"] and button["resolved"] not in {"0", "nil"}
            and bool(button["path"]), "Unresolved native card button")
    sent = one(rows, "CHOICE_INPUT_SENT", option=applied["option"], origin="ui", **key)
    ack = one(rows, "CHOICE_INPUT_SYNC", option=applied["option"], origin="ui", reason="applied", accepted=1, **key)
    offer = one(rows, "CHOICE_OFFER", player=seat, reward=reward, batch=applied["batch"])
    require(applied["option"] in offer["options"].split(","), "Unlisted card applied")
    ordered(offer, button, sent, applied, ack)
    return applied


def replay_owner(rows, seat, require_readback, last_level=21):
    start = one(rows, "SLOT_GATE_START", seat=seat)
    require((start["role"], start["starter"]) == (("CH_002", "SP_018") if seat == 1 else ("CH_001", "SP_003")),
            "Wrong starting role or spell")
    ordered(one(rows,"META_NATIVE_PROBE",player=seat,action=start["role"]),
            one(rows,"ROLE_SELECT",player=seat,role=start["role"],starter=start["starter"],accepted=1),start)
    ranks = {start["starter"]: 1}
    boundaries, acquired = [], []
    owner_receipts = events(rows, "CHOICE_APPLIED", player=seat)
    require(len({a["reward"] for a in owner_receipts}) == len(owner_receipts), "Duplicate reward")
    for reward in owner_receipts:
        native_receipt(rows, seat, reward["reward"])
    for lv in range(2, last_level+1):
        batch = f"r1.level{lv}"
        choice = one(rows, "SLOT_GATE_PICK", seat=seat, level=lv, batch=batch)
        offered = one(rows, "CHOICE_OFFER", player=seat, batch=batch, reward=choice["reward"], kind="level")
        opening = one(rows, "CHOICE_OPEN", batch=batch)
        applied = one(rows, "CHOICE_APPLIED", player=seat, batch=batch, reward=choice["reward"], option=choice["option"])
        closing = one(rows, "CHOICE_CLOSE", batch=batch)
        state = one(rows, "SLOT_GATE_BUILD", seat=seat, level=lv)
        ordered(one(rows,"XP_LEVEL",level=lv), opening, choice, applied, closing, state)
        opts = offered["options"].split(",")
        require(choice["offered"] == offered["options"] and int(choice["slots"]) == len(ranks), "Stale offer or slot count")
        new = [id_ for id_ in opts if id_.startswith("SP_") and id_ not in ranks]
        cap = 2 if lv < 13 else 3 if lv < 20 else 4
        if len(ranks) >= cap:
            require(not new, f"Premature acquisition at team level {lv}")
        selected = applied["option"]
        if selected in new:
            rank = {1: 1, 2: 3, 3: 4}[len(ranks)]
            require(choice["category"] == "new_spell" and float(applied["before"]) == 0
                    and float(applied["after"]) == int(applied["rank"]) == float(choice["after"]) == rank,
                    "Wrong acquisition rank")
            ranks[selected] = rank
            child = one(rows,"SPELL_UPGRADE_QUEUED",player=seat,parent=choice["reward"],spell=selected,batch=batch)
            special = one(rows,"CHOICE_APPLIED",player=seat,batch=batch,reward=child["reward"],origin="ui")
            require(child["reward"] == choice["reward"]+".special" and special["option"].startswith(selected+"_")
                    and int(special["rank"]) == 1 and float(special["after"])>float(special["before"]),
                    "Wrong personal reward or ineffective upgrade")
            ordered(applied, child, special, closing)
            acquisition = {"team_level":lv, "slot":len(ranks), "spell":selected, "rank":rank,
                           "special":special["option"], "before":float(special["before"]), "after":float(special["after"])}
            preview = one(rows,"SPECIAL_NATIVE_PICK",seat=seat,batch=batch,option=special["option"],reward=child["reward"],
                          parent=choice["reward"],spell=selected,slot=len(ranks))
            require(all(isclose(float(preview[k]),float(special[k]),abs_tol=.00006) for k in ("before","after")),
                    "Personal card preview differs from its receipt")
            if require_readback:
                actual=one(rows,"SPECIAL_CONFIRMED",seat=seat,spell=selected,stat=preview["stat"],level=rank,
                           slots=len(ranks),stage=f"slot_level{lv}")
                require(isclose(float(actual["value"]),float(special["after"]),abs_tol=.00006),
                        "Real combat attribute differs from card preview")
                ordered(special,actual,state)
                acquisition["live_stat"]=preview["stat"]
                acquisition["live_value"]=float(actual["value"])
            acquired.append(acquisition)
            if lv in (13,20):
                duplicate = one(rows,"CHOICE_INPUT_SYNC",source=seat,batch=batch,reward=choice["reward"],
                                option=selected,reason="already_submitted",accepted=1)
                ordered(applied, duplicate, special)
        elif selected.startswith("SP_"):
            require(selected in ranks and choice["category"]=="spell_level" and float(applied["before"])==ranks[selected]
                    and float(applied["after"])==ranks[selected]+1, "Existing spell rank drifted")
            ranks[selected] += 1
        build = dict(pair.split(":") for pair in state["spells"].split(","))
        require(list(build)==list(ranks) and {k:int(v) for k,v in build.items()} == ranks
                and len(build) == int(state["slots"]) <= cap, "Combat state differs from rewards")
        if lv in (12,13,14,19,20,21,22):
            boundaries.append({"team_level":lv,"offered":opts,"acquirable":new,"selected":selected,"spells":ranks.copy()})
        if lv==21 and seat==1:
            require(len(ranks)==4 and choice["category"]=="spell_level", "Full build could not upgrade held spell")
        if last_level==22 and seat==2 and lv in (20,21):
            require(new and len(ranks)==3 and choice["category"] in {"generic","spell_level"},
                    "P2 failed to keep slot four open despite receiving a new spell offer")
    require([a["team_level"] for a in acquired][:2]==[3,13], "Base acquisition route missing")
    if seat==1:
        require([a["team_level"] for a in acquired]==[3,13,20], "Actual 13/20 rewards missing")
    elif last_level==22:
        require([a["team_level"] for a in acquired]==[3,13,22], "Deferred fourth acquisition missing")
    elif start["expanded"] == "0":
        require(len(acquired)==2 and not boundaries[-2]["acquirable"], "Wrong ordinary Wenzhu pool")
    require(len(events(rows,"SPELL_UPGRADE_QUEUED",player=seat)) == len(acquired), "Orphaned follow-up")
    duplicates=events(rows,"CHOICE_INPUT_SYNC",source=seat,reason="already_submitted")
    require(len(duplicates)==sum(a["team_level"] in (13,20) for a in acquired), "Unexpected duplicate receipts")
    return dict(role=start["role"], acquisitions=acquired, boundaries=boundaries,
                native_buttons=len(owner_receipts), duplicates=len(duplicates))


def verify(folder, require_readback=False, require_extended_route=False):
    folder = Path(folder)
    logs = sorted(folder.glob("lua_player*.log"))
    require(len(logs)==2,"Need both original client logs")
    result = {}
    shared = None
    synchronized = {"READY","XP_TEAM","XP_LEVEL","XP_REWARD_QUEUED","SLOT_GATE_START","SLOT_GATE_PICK","SLOT_GATE_BUILD",
                    "SLOT_GATE_EVENT_SIGNAL","SLOT_GATE_CASE","SLOT_GATE_END","CHOICE_APPLIED","CHOICE_INPUT_SYNC",
                    "CHOICE_OPEN","CHOICE_CLOSE","CHOICE_OFFER","SPELL_UPGRADE_QUEUED","SEAL_REWARD_QUEUED","SPECIAL_CONFIRMED"}
    for seat,path in enumerate(logs,1):
        rows=load(path,"SLOT_GATE")
        require(not events(rows,"SPELL_RANGE_FIXTURE"),"Ordinary progression entered an old spell range fixture")
        require(rows[0]["client"]==str(seat) and rows[0]["run"]==folder.name,"Wrong room or client")
        ready=one(rows,"READY",players=2,roster="1,2")
        peers=[one(rows,"PEER",source=id_)["token"] for id_ in (1,2)]
        require(len(set(peers))==2,"Missing distinct peers")
        end=one(rows,"SLOT_GATE_END",owners=2,failures=0)
        cases=events(rows,"SLOT_GATE_CASE")
        require(len(cases)==int(end["cases"]) and all(c["pass"]=="1" for c in cases),"Missing or failed check")
        route=events(rows,"SLOT_GATE_ROUTE")
        last_level=int(one(rows,"SLOT_GATE_ROUTE")["last_level"]) if route else 21
        expanded=one(rows,"SLOT_GATE_START",seat=1)["expanded"]=="1"
        require(last_level==(22 if expanded and (route or require_extended_route) else 21), "Missing deferred fourth-slot route")
        require([int(r["level"]) for r in events(rows,"XP_LEVEL")]==list(range(2,last_level+1)), "Discontinuous team progression")
        xp=0
        pickups=events(rows,"XP_PICKUP")
        require(len({p["id"] for p in pickups})==len(pickups)==len(events(rows,"XP_TEAM")),"Invalid pickups")
        for p in pickups:
            drop=one(rows,"XP_ORB_DROP",id=p["id"],kind="EN_005",amount=6)
            total=one(rows,"XP_TEAM",id=p["id"])
            ordered(drop,p,total)
            xp+=int(total["gained"])
            require(xp==int(total["total"]),"Unreconciled team XP")
        signal=one(rows,"SLOT_GATE_EVENT_SIGNAL",objective="EV_002")
        level20=one(rows,"XP_LEVEL",level=20)
        event=one(rows,"SEAL_REWARD_QUEUED",player=seat,level=20)
        reward=one(rows,"CHOICE_APPLIED",player=seat,reward=event["reward"])
        ordered(level20,signal,event,one(rows,"CHOICE_CLOSE",batch="r1.level20"),one(rows,"CHOICE_OPEN",batch=event["batch"]),reward)
        require(level20["tick"]==signal["tick"]==event["tick"],"Event signal and level were on separate ticks")
        result[seat]=replay_owner(rows,seat,require_readback or bool(events(rows,"SPECIAL_CONFIRMED")),last_level)
        normalized=[{k:v for k,v in r.items() if k not in ("client","_index")} for r in rows if r["event"] in synchronized]
        witness=normalized,peers
        require(shared is None or witness==shared,"Client decisions or combat states differ")
        shared=witness
    return {"passed":True,"run":folder.name,"session":ready["session"],"expanded":one(rows,"SLOT_GATE_START",seat=1)["expanded"]=="1",
            "cases_per_seat":len(cases),"matching_events":len(normalized),"team_xp":xp,"team_level":last_level,
            "event_signal_same_tick":int(signal["tick"]),"seats":result}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--require-readback",action="store_true",help="Require real post-pick combat-stat receipts")
    parser.add_argument("--require-extended-route",action="store_true",help="Require deferred selection at level 22 in the expanded room")
    args=parser.parse_args()
    data=json.dumps(verify(args.folder, args.require_readback,args.require_extended_route),ensure_ascii=False,indent=2)
    if args.out:
        args.out.write_text(data+"\n",encoding="utf-8")
    print(data)

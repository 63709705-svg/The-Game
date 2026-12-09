"""Check native per-owner card input, spell snapshots and the shared simulation in a CheckElements room."""
import argparse
import hashlib
import json
from pathlib import Path

from verify_build import SHARED, events, load, one, ordered, require


def case(rows, label):
    return one([r for r in rows if r.get("name") == label], "ELEMENT_CASE", **{"pass": 1})


def native_inputs(first, seat):
    first_aff, second_aff = ("EL_1", "EL_4") if int(seat)%2 else ("EL_4", "EL_1")
    sequence = [("level2","UG_008"),("level3","SP_003"),("seal","AU_008"),("node7",first_aff)]
    if seat == "1":
        sequence.append(("vortex7","EL_4"))
    sequence += [("level4","UG_007"),("level5","SP_003"),("node14",second_aff)]
    menus = events(first,"ELEMENT_MENU",seat=seat)
    require([m["stage"] for m in menus] == [stage for stage,_ in sequence], "Missing native menu")
    require(len(events(first,"CHOICE_INPUT_SENT",source=seat)) == len(menus), "Duplicate click")
    result = []
    for (stage,choice), menu in zip(sequence, menus):
        receipt = menu["reward"]
        sent = one(first,"CHOICE_INPUT_SENT",source=seat,reward=receipt,option=choice,origin="ui")
        opened = one(first,"CHOICE_OPEN",batch=sent["batch"])
        closed = one(first,"CHOICE_CLOSE",batch=sent["batch"])
        probe = one([r for r in first if menu["_index"] < r["_index"] < sent["_index"]],
                    "CHOICE_NATIVE_PROBE",source=seat,touch=0)
        require(probe["button"] == probe["resolved"] and probe["resolved"] not in ("nil","0"),"Unresolved native UI handle")
        apply = one(first,"CHOICE_APPLIED",batch=sent["batch"],reward=receipt,player=seat,option=choice,origin="ui")
        ack = one(first,"CHOICE_INPUT_SYNC",source=seat,batch=sent["batch"],reward=receipt,option=choice,accepted=1,reason="applied")
        ordered(opened,menu,probe,sent,apply,ack)
        ordered(apply,closed)
        if stage in ("node7","node14","vortex7"):
            node = 14 if stage == "node14" else 7
            spell = "SP_013" if stage == "vortex7" else "SP_003"
            require(menu["options"].split(",") == (["EL_1","EL_4"] if node==7 else [second_aff]),"Wrong filtered element cards")
            threshold = one(first,"ATTUNE_THRESHOLD",player=seat,spell=spell,node=node,before=node-1,after=node)
            queued = one(first,"ATTUNE_QUEUED",player=seat,spell=spell,node=node,reward=receipt)
            committed = one(first,"ATTUNE_APPLIED",player=seat,spell=spell,node=node,element=choice,
                            reward=receipt,reaction="RX_04" if node==14 else "none")
            ordered(threshold,queued,opened,apply,committed)
        result.append({"stage":stage,"choice":choice,"native_button":probe["resolved"],"reward":receipt,"tick":int(sent["tick"])})
    return result


def verify_battle(first):
    at = case(first,"level_and_event_same_tick")["tick"]
    seal = one(first,"SEAL_END",outcome="success",tick=at)
    level = one(first,"XP_LEVEL",level=3,tick=at)
    opens = events(first,"CHOICE_OPEN",tick=at)
    require(len(opens)==3 and opens[0]["batch"]==level["batch"] and opens[1]["batch"]=="r1.EV_002"
            and opens[2]["batch"].endswith(".7"), "Wrong upgrade, event and attunement order")
    ordered(seal,opens[0],opens[1],opens[2])
    baseline = case(first,"baseline_direct_only")
    cast = one(first,"CAST_COMMITTED",key=baseline["shot"],generation=0,element1="none",element2="none")
    raw = one(first,"DAMAGE_APPLIED",key=cast["key"],before="1000.00",actual="990.00")
    require(not events(first,"ELEMENT_APPLY",hit=cast["key"]), "Plain orb applied an element")
    frozen = case(first,"active_state_frozen")
    old = one(first,"CAST_COMMITTED",key=frozen["shot"],element1="EL_1",element2="none",generation=0,fx=100500)
    choose14 = one(first,"ATTUNE_APPLIED",node=14,player=1,spell="SP_003",element="EL_4",reaction="RX_04")
    flight = case(first,"old_orb_keeps_first_element")
    after = one(first,"DAMAGE_APPLIED",key=old["key"],target=flight["target"])
    applied = events(first,"ELEMENT_APPLY",hit=old["key"])
    require([r["element"] for r in applied] == ["EL_1"], "In-flight shot used later attunement")
    opened = one(first,"CHOICE_OPEN",batch="r1.level5")
    closed = one(first,"CHOICE_CLOSE",batch=choose14["batch"])
    ordered(old,opened,frozen,choose14,closed,after,applied[0],flight)
    require(opened["tick"]==closed["tick"]==frozen["tick"] and int(closed["clock"])-int(opened["clock"])>=15,
            "Selection did not pause the battle clock")
    require(not [r for r in first if opened["_index"]<r["_index"]<closed["_index"] and
                 r["event"] in {"ELEMENT_TICK","DAMAGE_APPLIED","CAST_COMMITTED","AREA_PULSE","ELEMENT_EXPIRE"}],
            "Combat advanced during native selection")
    combo = case(first,"frostash_shape_and_knock")
    new = one(first,"CAST_COMMITTED",key=combo["shot"],element1="EL_1",element2="EL_4",recipe="RX_04",fx=100412)
    hit = one(first,"DAMAGE_APPLIED",key=new["key"],target=combo["target"])
    flags = {r["element"] for r in events(first,"ELEMENT_APPLY",hit=new["key"],target=combo["target"])}
    knock = one(first,"ELEMENT_KNOCK",hit=new["key"],target=combo["target"],reason="clear")
    ordered(choose14,new,hit,knock,combo)
    require(flags=={"EL_1","EL_4"} and abs(float(knock["distance"])-120)<.1,"Combining did not apply both elements and knockback")
    fire = case(first,"burn_feedback")
    frost = case(first,"slow_feedback")
    require(events(first,"ELEMENT_APPLY",element="EL_1",target=fire["target"],source=1) and
            events(first,"ELEMENT_APPLY",element="EL_4",target=frost["target"],spell="SP_013"), "Missing native HUD status evidence")
    return {"same_tick_reward_order":[r["batch"] for r in opens],"seal_success_tick":int(at),
            "normal_damage":float(raw["amount"]),"frozen_control_ticks":int(closed["clock"])-int(opened["clock"]),
            "old_shot":old["key"],"old_shot_effect":"EL_1","new_shot":new["key"],"new_shot_effect":"RX_04",
            "native_knock_cm":float(knock["distance"])}


def verify(directory):
    paths=sorted(directory.glob("lua_player*.log"))
    require(1<=len(paths)<=4,"Expected one to four native logs")
    seats=[str(i+1) for i in range(len(paths))]
    reference=None
    owners={}
    for path in paths:
        rows=load(path,"ELEMENT")
        seat=rows[0]["client"]
        require(seat in seats and seat not in owners and rows[0]["run"]==directory.name,"Mixed clients or runs")
        end=one(rows,"ELEMENT_END",owners=len(seats),failures=0,round=3)
        cases=events(rows,"ELEMENT_CASE")
        require(int(end["cases"])==len(cases) and all(r["pass"]=="1" for r in cases),"Native fixture failure")
        ready=events(rows,"READY",players=len(seats),roster=",".join(seats))
        require([r["round"] for r in ready]==["1","2","3"] and len({r["session"] for r in ready})==1,"Roster or session changed")
        first=[r for r in rows if r["round"]=="1"]
        tokens=[one(first,"PEER",source=i)["token"] for i in seats]
        require(len(set(tokens))==len(tokens),"Missing peer")
        owners[seat]=native_inputs(first,seat)
        battle=verify_battle(first)
        require(len(events(first,"ATTUNE_APPLIED"))==2*len(seats)+1,"Duplicate or missing attunement reward")
        for i in (1,2):
            terminal=one(rows,"TRAINING_LOCK",round=i,reason="all_down")
            ordered(case(rows,f"clean_build_{i}"),terminal,case(rows,f"terminal_clears_{i}"),ready[i])
        sensitive=SHARED|{"TRAINING_PHASE","HERO_LEFT","HERO_REVIVED","ELEMENT_CASE","ELEMENT_END","ELEMENT_MECHANICS",
            "ATTUNE_THRESHOLD","ATTUNE_QUEUED","ATTUNE_APPLIED","ELEMENT_APPLY","ELEMENT_REFRESH","ELEMENT_EXPIRE",
            "ELEMENT_TICK","ELEMENT_TICK_SKIPPED","ELEMENT_SLOW","ELEMENT_KNOCK"}
        stream=[{k:v for k,v in r.items() if k not in {"client","_index"}} for r in rows if r["event"] in sensitive]
        if reference is not None: require(reference==(tokens,stream),f"Shared room state diverged at P{seat}")
        reference=(tokens,stream)
    return {"passed":True,"run":directory.name,"session":ready[0]["session"],"native_clients":len(paths),
            "cases_per_client":len(cases),"shared_events":len(stream),"shared_sha256":hashlib.sha256(
                json.dumps(stream,sort_keys=True).encode()).hexdigest(),"rounds_completed":2,
            "owners":owners,"spell_snapshots":battle}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    report=json.dumps(verify(args.directory),ensure_ascii=False,indent=2)
    if args.out: args.out.write_text(report+"\n",encoding="utf-8")
    print(report)

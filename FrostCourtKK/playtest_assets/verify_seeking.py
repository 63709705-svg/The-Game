"""Verify Seeking Beam from both original Y3 client streams, including the normal acquisition and every HP change."""
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts, gained_rate

from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL = "SP_001"
IMPRINT = "AU_003"
ORDINARY = ["UG_006","SP_006","UG_006","SP_006","SP_011","SP_011","UG_006","SP_011","SP_006","SP_006","UG_006","SP_003",SPELL]


def inspect(path, run):
    rows=read_native_rows(path,run)
    def select(event,**fields):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in fields.items())]
    end=select("SEEKING_END",owners=2,failures=0)
    require(len(end)==1 and not select("SEEKING_ERROR"),"Incomplete short room")
    seat=int(end[0]["client"])
    ready=select("READY",players=2,roster="1,2")
    require(ready and len({r["session"] for r in ready})==1,"Missing two-seat session")
    cases=select("SEEKING_CASE",**{"pass":1})
    named={r["name"]:r for r in cases}
    expected={"prepare","start","equal_before_seal","expansion_imprint","owned_additive_bonus","target_field",
              "different_targets","kept_after_rank_flip","out_of_range_switch","finished"} | {f"expansion_level_{n}" for n in range(2,15)}
    require(set(named)==expected and len(cases)==int(end[0]["cases"]),"Missing or repeated case")
    require(len(select("SEEKING_SEEK",to=2999))==1 and len(select("SEAL_OPEN",id="EV_002",count=3))==1 and
            len(select("SEAL_SPAWN"))==3 and len(select("SEAL_END",id="EV_002",outcome="success",left=0))==1,"Normal three-seal reward missing")
    expected_rate=1.9*(1+gained_rate(rows,SPELL))
    intervals=(9,10) if gained_rate(rows,SPELL) else (10,11)
    for owner in (1,2):
        picks=select("CHOICE_APPLIED",player=owner)
        require([r["option"] for r in picks]==ORDINARY+([IMPRINT] if owner==1 else ["AU_007"]) and
                all(r["origin"]=="ui" for r in picks),"Different spell level, upgrades or imprint")
        offers=select("CHOICE_OFFER",player=owner,kind="imprint")
        require(len(offers)==1 and IMPRINT in offers[0]["options"].split(","),"Eligible seat never saw the imprint")
    clicks=select("CHOICE_NATIVE_PROBE",source=seat)
    require(len(clicks)==14 and all(r["button"]==r["resolved"] and r["touch"]=="0" for r in clicks),"Native card input missing")
    field=named["target_field"]
    close,mid,far=[field[k] for k in ("near","mid","far")]
    require(len({close,mid,far})==3 and max(float(field[k]) for k in ("owner_to_far","peer_to_far"))<=750,
            "Different available targets")
    require(float(field["near_hp"])==1800 and float(field["mid_hp"])==5500 and float(field["far_hp"])==5600 and
            float(field["near_max"])==9000 and float(field["mid_max"])==5500 and float(field["far_max"])==8000,
            "Current HP test does not exclude maximum HP and percentage")
    binds=select("BEAM_LOCK",spell=SPELL)
    require(len(binds)==3 and [r["target"] for r in binds]==[far,close,mid] and [r["source"] for r in binds]==["1","2","1"],
            "Wrong original or replacement target")
    first,peer,switched=binds
    require(first["priority"]==switched["priority"]=="highest_hp" and float(first["target_hp"])==5600 and
            float(switched["target_hp"])==5500 and "priority" not in peer,"Wrong priority source or acquisition HP")
    hits=select("DAMAGE_APPLIED",spell=SPELL)
    pulses=select("BEAM_PULSE",spell=SPELL)
    require(len(hits)==len(pulses) and len({r["key"] for r in hits})==len(hits),"Lost or duplicated beam damage")
    scores={"1":182.0,"2":145.6}
    histories={}
    health={close:1800,mid:5500,far:5600}
    for h,p in zip(hits,pulses):
        owner=h["source"]
        actual=float(h["actual"])
        victim=h["target"]
        require(p["source"]==owner and h["cast"]==p["id"] and h["key"]==p["hitkey"] and h["tick"]==p["tick"] and
                p["target"]==victim and p["level"]=="1" and abs(float(p["frequency"])-expected_rate)<.0001,"Wrong owner, lock or pulse")
        require(float(p["damage"])==scores[owner] and abs(float(h["amount"])-scores[owner])<.03 and
                abs(float(h["before"])-health[victim])<.03 and abs(actual-(health[victim]-scores[owner]))<.03,
                "Actual native HP change differs from the expected additive bonus")
        health[victim]=actual
        histories.setdefault(owner,[]).append(int(h["tick"]))
    require(histories["1"]==histories["2"] and len(histories["1"])>=6 and
            all(b-a in intervals for a,b in zip(histories["1"],histories["1"][1:])),"Damage cadence or seat timing differs")
    trail=select("SEEKING_STEP")
    ticks=[int(r["tick"]) for r in trail]
    require(ticks==list(range(ticks[0],ticks[-1]+1)) and len(ticks)>=50,"Incomplete battle-tick motion timeline")
    require(trail[0]["target1"]==far and trail[0]["target2"]==close and
            float(trail[0]["far_hp"])<float(trail[0]["mid_hp"]) and
            len([r for r in hits if r["cast"]==first["id"]])>=3,"Lost original priority lock after HP order changed")
    outside=[r for r in trail if float(r["distance"])>750]
    boundary=outside[0];before=trail[ticks.index(int(boundary["tick"]))-1]
    ends=select("BEAM_END",spell=SPELL,id=first["id"],reason="target_out_of_range")
    require(len(ends)==1 and ends[0]["tick"]==boundary["tick"] and before["beam1"]==first["id"] and
            boundary["beam1"]!=first["id"] and int(switched["tick"])>=int(boundary["tick"]),"Beam did not drop on the first outside tick")
    require(int(outside[-1]["tick"])-int(boundary["tick"])>=22 and len({r["far_hp"] for r in outside})==1 and
            not any(r["target"]==far and int(r["tick"])>=int(boundary["tick"]) for r in hits),"Living outside target kept taking damage")
    require(all(r["beam2"]==peer["id"] and r["target2"]==close for r in trail) and
            len(select("BEAM_END",spell=SPELL,reason="round_ended"))==2,"Ordinary target changed or beams retained at finish")
    tracked={"SEEKING_CASE","SEEKING_SEEK","SEEKING_STEP","XP_TEAM","XP_PICKUP","CHOICE_OFFER","CHOICE_APPLIED",
             "BEAM_LOCK","BEAM_PULSE","BEAM_END","HIT_RESOLVED","DAMAGE_APPLIED","SEAL_OPEN","SEAL_END"}
    seq=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in tracked]
    data={"cases_per_client":len(cases),"native_card_inputs_per_seat":len(clicks),"synchronized_events":len(seq),
          "damage_per_pulse":{"seeking":182,"ordinary":145.60},"same_pulse_ticks":histories["1"],
          "sources_and_targets_on_acquisition":[[int(r["source"]),int(r["target"])] for r in binds],
          "rival_hp_after_first":{"far":float(trail[0]["far_hp"]),"middle":float(trail[0]["mid_hp"])},
          "last_inside":{"tick":int(before["tick"]),"cm":float(before["distance"])},
          "first_outside":{"tick":int(boundary["tick"]),"cm":float(boundary["distance"])},
          "replacement_tick":int(switched["tick"]),"outside_samples":len(outside),"outside_hp":float(boundary["far_hp"]),
          "tracked_ticks":len(trail),"beam_damage_receipts":len(hits)}
    return seat,ready[0]["session"],seq,data


@include_native_input_counts
def verify(folder,seats):
    folder=Path(folder)
    logs=sorted(folder.glob("lua_player*.log"))
    require(len(logs)==seats==2,"Expected two original clients")
    clients=[inspect(p,folder.name) for p in logs]
    require({r[0] for r in clients}=={1,2} and clients[0][1:]==clients[1][1:],"Different sessions, event ordering, positions or native HP")
    return {"run":folder.name,"seats":2,**clients[0][3]}

if __name__=="__main__":
    import argparse
    import json
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    print(json.dumps(verify(parser.parse_args().room,2),ensure_ascii=False,indent=2))

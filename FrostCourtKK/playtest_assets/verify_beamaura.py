"""Replay beam-aura ownership, growing geometry and every native HP change in one real two-client room."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts, gained_rate
from verify_piercing import read_expansion_rows as read_native_rows, require
from verify_seeking import ORDINARY, SPELL


def inspect(path,run):
    rows=read_native_rows(path,run)
    def select(event,**terms):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in terms.items())]
    end=select("BEAMAURA_END",owners=2,failures=0)
    require(len(end)==1 and not select("BEAMAURA_ERROR"),"Incomplete native aura room")
    seat=int(end[0]["client"])
    ready=select("READY",players=2,roster="1,2")
    require(ready and len({r["session"] for r in ready})==1,"Missing two-seat session")
    good=select("BEAMAURA_CASE",**{"pass":1})
    named={r["name"]:r for r in good}
    planned={"prepare","start","equal_before_seal","expansion_imprint","only_owner_has_domain","target_field",
             "first_direct_only","outer_enemy_initially_safe","growth_hits_outer_enemy","field_moves_with_target",
             "break_stops_collateral","finished"} | {f"expansion_level_{n}" for n in range(2,16)}
    require(set(named)==planned and len(good)==len(named)==int(end[0]["cases"]),"Missing or duplicate checks")
    require(len(select("BEAMAURA_SEEK",to=2999))==1 and len(select("SEAL_OPEN",id="EV_002",count=3))==1 and
            len(select("SEAL_SPAWN"))==3 and len(select("SEAL_END",id="EV_002",outcome="success",left=0))==1,"Three-seal reward missing")
    expected_rate=1.9*(1+gained_rate(rows,SPELL))
    intervals=(9,10) if gained_rate(rows,SPELL) else (10,11)
    for owner in (1,2):
        picks=select("CHOICE_APPLIED",player=owner)
        require([r["option"] for r in picks]==ORDINARY+["SP_003", "AU_062" if owner==1 else "AU_007"] and
                all(r["origin"]=="ui" for r in picks),"Wrong common build or imprint")
        offers=select("CHOICE_OFFER",player=owner,kind="imprint")
        require(len(offers)==1 and offers[0]["options"].split(",")==["AU_062","AU_003","AU_007"],"Wrong seal choices")
    clicks=select("CHOICE_NATIVE_PROBE",source=seat)
    require(len(clicks)==15 and all(r["button"]==r["resolved"] and r["touch"]=="0" for r in clicks),"Missing card input")
    field=named["target_field"]
    direct,old,ahead,ref,ref_side=[field[k] for k in ("direct","old","ahead","peer_direct","peer_side")]
    require(len({direct,old,ahead,ref,ref_side})==5,"Fixture targets overlap")
    locks=select("BEAM_LOCK",spell=SPELL)
    require(len(locks)==2 and [(r["source"],r["target"]) for r in locks]==[("1",direct),("2",ref)],"Unintended reacquisition")
    initial=select("AURA_START",tag="AU_062"); ending=select("AURA_END",tag="AU_062")
    require(len(initial)==len(ending)==1 and initial[0]["key"]==ending[0]["key"]==locks[0]["key"] and
            float(initial[0]["radius"])==60 and ending[0]["reason"]=="target_out_of_range","Wrong start, ownership or cleanup")
    trail=select("BEAMAURA_STEP")
    ticks=[int(r["tick"]) for r in trail]; by_tick=dict(zip(ticks,trail))
    require(ticks==list(range(ticks[0],ticks[-1]+1)),"Non-contiguous native trail")
    start=int(initial[0]["tick"]); cut=int(ending[0]["tick"])
    outer=next(r for r in trail if float(r["source_dist"])>750)
    beam_ends=select("BEAM_END",spell=SPELL,id=locks[0]["id"],reason="target_out_of_range")
    require(cut==int(outer["tick"]) and by_tick[cut-1]["active"]==locks[0]["id"] and
            len(beam_ends)==1 and beam_ends[0]["key"]==ending[0]["key"] and int(beam_ends[0]["tick"])==cut,
            "Range exit, beam release and aura cleanup must share a tick and lock")
    for t,r in by_tick.items():
        if t<cut:
            require(r["active"]==locks[0]["id"] and int(r["age"])==t-start and
                    abs(float(r["radius"])-min(180,60+3*(t-start)))<.03 and abs(float(r["x"])-float(r["center_x"]))<.03
                    and abs(float(r["y"])-float(r["center_y"]))<.03,"Incorrect growth, lifetime or moving center")
        else:
            require(r["active"]=="0" and float(r["radius"])==0,"A field remained after release")
        require(float(r["ref_side_hp"])==8000,"The ordinary beam or a stray spell damaged its bystander")
    require(math.dist((float(trail[0]["x"]),float(trail[0]["y"])),(float(by_tick[cut-1]["x"]),float(by_tick[cut-1]["y"])))>350,
            "The locked body never moved across the test field")
    direct_pulses=select("BEAM_PULSE",spell=SPELL,source=1)
    control_pulses=select("BEAM_PULSE",spell=SPELL,source=2)
    pulses=select("AURA_PULSE",tag="AU_062")
    require(len(direct_pulses)==len(pulses) and [p["tick"] for p in direct_pulses]==[p["tick"] for p in pulses]
            and [p["tick"] for p in direct_pulses]==[p["tick"] for p in control_pulses[:len(pulses)]],"Unmatched direct and area windows")
    require(all(abs(float(p["frequency"])-expected_rate)<.0001 for p in direct_pulses+control_pulses),"Unexpected beam frequency")
    ctl_ticks=[int(p["tick"]) for p in control_pulses]
    require(all(b-a in intervals for a,b in zip(ctl_ticks,ctl_ticks[1:])),"Unexpected cadence")
    hits=select("DAMAGE_APPLIED",spell=SPELL)
    require(len(hits)==len({h["key"] for h in hits}),"Duplicate damage receipt")
    direct_by_key={r["hitkey"]:r for r in direct_pulses+control_pulses}
    expected_aoe={}
    per_target={old:[],ahead:[]}
    for beam,area in zip(direct_pulses,pulses):
        t=int(area["tick"]);r=by_tick[t]
        require(area["hitkey"]==beam["hitkey"] and area["key"]==locks[0]["key"] and area["source"]=="1" and
                area["target"]==direct and area["slot"]=="1" and int(area["age"])==t-start and abs(float(area["damage"])-36.4)<.02
                and abs(float(area["radius"])-float(r["radius"]))<.03 and abs(float(area["x"])-float(r["x"]))<.04
                and abs(float(area["y"])-float(r["y"]))<.04,"Area does not share the correct source, center, damage or tick")
        for target,dkey in ((old,"old_dist"),(ahead,"ahead_dist")):
            if float(r[dkey])<=float(area["radius"]):
                expected_aoe[area["hitkey"]+".a.t"+target]=(t,target)
                per_target[target].append(t)
    require(len(per_target[old])>=2 and len(per_target[ahead])>=2,"Insufficient repeated bystander damage")
    health={q:8000. for q in (direct,old,ahead,ref,ref_side)}
    actual_aoe={}
    seen_direct=set()
    for h in hits:
        victim=h["target"];k=h["key"]
        if h.get("tag")=="AU_062":
            require(h["source"]=="1" and victim in (old,ahead) and h["center"]==direct and h["slot"]=="1","Wrong collateral target")
            actual_aoe[k]=(int(h["tick"]),victim)
            amount=36.4
        else:
            beam=direct_by_key.get(k)
            require(beam and h["source"]==beam["source"] and h["target"]==beam["target"] and h["tick"]==beam["tick"],"Unexpected direct hit")
            seen_direct.add(k);amount=145.6
        require(abs(float(h["before"])-health[victim])<.03 and abs(float(h["amount"])-amount)<.03
                and abs(float(h["actual"])-(health[victim]-amount))<.035,"Native HP does not match the receipt")
        health[victim]=float(h["actual"])
    require(actual_aoe==expected_aoe and seen_direct==set(direct_by_key),"Missing hit, wrong radius or double damage on the center")
    outside=[r for r in trail if int(r["tick"])>=cut]
    require(len(outside)>=25 and len({(r["direct_hp"],r["old_hp"],r["ahead_hp"]) for r in outside})==1 and
            all(float(r["ahead_dist"])<180 for r in outside),"Missing stable post-release interval with nearby live observer")
    screens=select("BEAMAURA_SCREEN",viewer=seat)
    if screens:
        require({r["stage"] for r in screens}=={"idle","small","full","moved","ended"} and len(screens)==5,"Missing capture stages")
    tracked={"BEAMAURA_CASE","BEAMAURA_STEP","BEAMAURA_SEEK","XP_TEAM","XP_PICKUP","CHOICE_OFFER","CHOICE_APPLIED",
             "SEAL_OPEN","SEAL_END","BEAM_LOCK","BEAM_PULSE","BEAM_END","AURA_START","AURA_PULSE","AURA_END","HIT_RESOLVED","DAMAGE_APPLIED"}
    timeline=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in tracked]
    data={"cases_per_client":len(good),"matching_events":len(timeline),"native_inputs_per_seat":len(clicks),"ticks_observed":len(trail),
          "direct_hit_amount":145.60,"aura_hit_amount":36.40,"aura_pulse_ticks":[int(a["tick"]) for a in pulses],"aura_direct_id":int(direct),
          "first_side_target":{"id":int(old),"hit_ticks":per_target[old],"final_hp":health[old]},
          "second_side_target":{"id":int(ahead),"hit_ticks":per_target[ahead],"final_hp":health[ahead]},"total_real_hp_receipts":len(hits),
          "radius_at_first_direct":60,"full_radius_tick":start+40,"last_inside":{"tick":cut-1,"cm":float(by_tick[cut-1]["source_dist"])},
          "first_outside":{"tick":cut,"cm":float(outer["source_dist"])},"outside_samples":len(outside),
          "ordinary_bystander_final_hp":health[ref_side],"post_break_nearest_observer_distance":float(outside[-1]["ahead_dist"])}
    return seat,ready[0]["session"],timeline,data


@include_native_input_counts
def verify(folder,seats=2):
    folder=Path(folder);logs=sorted(folder.glob("lua_player*.log"))
    require(len(logs)==seats==2,"Expected two original clients")
    clients=[inspect(p,folder.name) for p in logs]
    require({r[0] for r in clients}=={1,2} and clients[0][1:]==clients[1][1:],"Different sessions, combat ticks, geometry or health")
    return {"run":folder.name,"seats":2,**clients[0][3]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("room",type=Path)
    print(json.dumps(verify(parser.parse_args().room),ensure_ascii=False,indent=2))


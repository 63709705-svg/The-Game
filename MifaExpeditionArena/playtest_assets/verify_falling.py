"""Recompute SP_008 ground-point damage using the original samples from both clients."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts

from verify_piercing import read_expansion_rows as read_native_rows, require


SPELL = "SP_008"


def coords(row):
    return float(row["x"]), float(row["y"])


def replay(select, cast, phase, roles):
    cid, center = cast["id"], coords(cast)
    radius, damage = float(cast["radius"]), float(cast["damage"])
    began = int(cast["tick"])
    rows = select("FALLINGCHECK_SAMPLE", phase=phase, cast=cid)
    require(len(rows) == len(roles) * 13, "Missing ground samples")
    sample = {(int(r["age"]), r["role"]): r for r in rows}
    aim = sample[0, "aim"]
    require(aim["target"] == cast["target"] and math.dist(center, coords(aim)) < .04,
            "Initial enemy differs from the selected landing point")
    impacts = select("FALLING_IMPACT", id=cid)
    finish = select("FALLING_END", id=cid)
    require(len(impacts) == len(finish) == 1 and finish[0]["reason"] == "landed"
            and int(impacts[0]["tick"]) == int(finish[0]["tick"]) == began + 12
            and coords(impacts[0]) == coords(finish[0]) == center, "Wrong impact clock or landing point")
    recipients = {}
    distances = {}
    for role in roles:
        history = [sample[age, role] for age in range(13)]
        target = history[0]["target"]
        require(all(r["target"] == target and int(r["tick"]) == began+i for i, r in enumerate(history))
                and all(float(r["hp"]) == 8000 for r in history[:-1]), "Premature HP change or missing target")
        final = history[-1]
        distance = math.dist(center, coords(final))
        distances[role] = [round(math.dist(center, coords(history[0])), 3), round(distance, 3)]
        expected = 8000
        if distance <= radius:
            expected -= damage
            recipients[target] = role
        require(abs(float(final["hp"])-expected) < .04, f"Incorrect native HP for {role}")
    expected_roles = {"aim","inside"} if phase == "base" else {"arriving","inside"}
    require(set(recipients.values()) == expected_roles, "Fixture did not exercise entry or exclusion")
    if phase == "exchange":
        require(distances["arriving"][0] > radius and distances["arriving"][1] < radius
                and distances["aim"][1] > radius and distances["aim"][0] < .04
                and all(len({coords(sample[i, role]) for i in range(13)}) > 2 for role in ("aim","arriving")),
                "Missing intermediate native motion for departure or entry")
    hits = select("DAMAGE_APPLIED", spell=SPELL, cast=cid)
    require(len(hits) == len(recipients) == int(finish[0]["hits"])
            and [int(r["target"]) for r in hits] == sorted(map(int,recipients)), "Duplicate, unordered or missing direct hits")
    for r in hits:
        require(int(r["tick"]) == began+12 and r["aim"] == aim["target"] and r["source"] == cast["source"]
                and r["key"] == cast["key"]+".t"+r["target"] and r["relation"] == "enemy"
                and float(r["before"]) == 8000 and abs(float(r["actual"])-(8000-damage)) < .04,
                "Incorrect native impact receipt")
    return {"level":int(cast["level"]), "damage":damage, "cast_tick":began, "impact_tick":began+12,
            "landing_xy":center, "radius_cm":radius, "distances_start_end_cm":distances, "hit_roles":list(recipients.values())}


def inspect(path,run):
    rows=read_native_rows(path,run)
    def select(event,**terms):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in terms.items())]
    end=select("FALLINGCHECK_END",owners=2,failures=0)
    ready=select("READY",players=2,roster="1,2")
    require(len(end)==1 and not select("FALLINGCHECK_ERROR") and len({r["session"] for r in ready})==1,"Incomplete dual-seat run")
    seat=int(end[0]["client"])
    cases=select("FALLINGCHECK_CASE",**{"pass":1})
    expected={f"expansion_level_{i}" for i in range(2,24)} | {"prepare","start","hud_1","hud_2","fixed_impact","entered_and_left","round_cancel","finished"}
    require(len(cases)==len(expected)==int(end[0]["cases"]) and {r["name"] for r in cases}==expected,"Incomplete or duplicate cases")
    for i,tail in ((1,[SPELL,SPELL]),(2,["SP_012","SP_006"])):
        applied=select("CHOICE_APPLIED",player=i)
        offers=select("CHOICE_OFFER",player=i,kind="level")
        picks=[r["option"] for r in applied]
        require(len(picks)==len(offers)==22 and picks[-2:]==tail and SPELL not in picks[:-2] and picks[:-2].count("UG_006")==5
                and all(r["origin"]=="ui" and r["option"] in o["options"].split(",") for r,o in zip(applied,offers)),
                "Missing earned native spell/upgrade")
    clicks=select("CHOICE_NATIVE_PROBE",source=seat)
    require(len(clicks)==22 and all(r["button"]==r["resolved"] and r["touch"]=="0" for r in clicks)
            and select("XP_PICKUP"),"Missing native buttons or team XP")
    casts=select("FALLING_START",spell=SPELL)
    require([(r["level"],float(r["damage"])) for r in casts]==[("1",301.5),("2",331.65),("2",331.65)]
            and all(r["source"]=="1" and r["delay"]=="12" and float(r["range"])==1300 and float(r["radius"])==120 for r in casts),
            "Wrong caster, base power, radius or delay")
    result=[replay(select,casts[0],"base",("aim","inside","outside")),
            replay(select,casts[1],"exchange",("aim","arriving","inside","outside"))]
    cut=casts[-1]
    closed=select("FALLING_END",id=cut["id"],reason="round_ended")
    require(len(closed)==1 and 0<int(closed[0]["age"])<12 and len(select("FALLING_IMPACT"))==2
            and len(select("FALLING_END"))==3 and not select("DAMAGE_APPLIED",spell=SPELL,cast=cut["id"]),
            "Settlement failed to cancel the pending warning")
    screens=select("FALLINGCHECK_SCREEN",viewer=seat)
    if screens:
        require([(r["stage"],r["fx"]) for r in screens]==[("idle","0"),("warning","2"),("impact","1"),("ended","0")],
                "Missing native presentation stages")
        if any("hud" in r for r in screens):
            require([r.get("hud") for r in screens]==["0","1","1","0"] and
                    all(r["cue"]==r["stage"] and min(float(r["rx"]),float(r["ry"]))>0 for r in screens[1:3]),
                    "Projected landing boundary missing, stale or off screen")
    tracked={"FALLING_START","FALLING_END","FALLING_IMPACT","CHOICE_OFFER","CHOICE_APPLIED","XP_PICKUP","XP_TEAM","DAMAGE_APPLIED","HIT_RESOLVED"}
    sequence=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in tracked
              or r["event"].startswith("FALLINGCHECK_") and r["event"]!="FALLINGCHECK_SCREEN"]
    return seat,ready[0]["session"],sequence,{"cases_per_seat":len(cases),"native_inputs_per_seat":22,"casts":result,
                                            "round_end_cancel_age":int(closed[0]["age"])}


@include_native_input_counts
def verify(room,seats=2):
    room=Path(room)
    logs=sorted(room.glob("lua_player*.log"))
    require(len(logs)==seats==2,"Two original client logs required")
    data=[inspect(p,room.name) for p in logs]
    require({r[0] for r in data}=={1,2} and data[0][1:]==data[1][1:],"Different sessions, choices, coordinates or native HP")
    return {"run":room.name,"seats":2,"matching_events":len(data[0][2]),**data[0][3]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    print(json.dumps(verify(parser.parse_args().room),ensure_ascii=False,indent=2))

"""Rebuild every native explosion, inherited arc and HP change from two independent Y3 client logs."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts

from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL="SP_009"
# angular offset, distance cm, ticks, parabola coefficient cm, damage share, radius share
RULES={1:(0,360,12,220,1,1),2:(0,240,8,155,.75,.75),3:(45,220,8,125,.5,.6),4:(-45,220,8,125,.5,.6)}
PHASES={"plain1":[1],"plain2":[1],"bounce":[1,2],"split":[1,3,4]}


def xy(row):
    return float(row["x"]),float(row["y"])


def replay(select,cast,phase):
    nodes=PHASES[phase]
    cid=cast["cast"];start=int(cast["tick"]);damage=float(cast["damage"]);radius=float(cast["radius"])
    base=xy(cast);direction=(float(cast["dx"]),float(cast["dy"]))
    aim,=select("HEXBOMBCHECK_AIM",phase=phase)
    turn,=select("HEXBOMBCHECK_TURN",phase=phase,cast=cid)
    face=(float(aim["fx"])-base[0],float(aim["fy"])-base[1])
    require(math.dist(base,xy(aim))<.01 and abs(math.hypot(*direction)-1)<.0001
            and sum(a*b for a,b in zip(face,direction)) < -99.9
            and abs((float(turn["facing"])-float(aim["facing"])+180)%360-180)>85,"Throw not behind actual facing or no subsequent turn")
    field=select("HEXBOMBCHECK_TARGET",phase=phase)
    roles={r["target"]:r["role"] for r in field}
    require(set(roles.values())=={"base","overlap","bounce","left","right","front"} and len(field)==6,"Missing target arrangement")
    hp={r["target"]:8000. for r in field};coords={r["target"]:xy(r) for r in field}
    hp_rows=select("HEXBOMBCHECK_HP",phase=phase,cast=cid)
    hp_trail={(int(r["elapsed"]),r["target"]):float(r["hp"]) for r in hp_rows}
    final=12 if len(nodes)==1 else 20
    require(len(hp_rows)==len(hp_trail)==(final+1)*6,"Missing target observations")
    arcs=select("HEXBOMB_ARC",cast=cid);impacts=select("HEXBOMB_IMPACT",cast=cid)
    require([int(r["node"]) for r in arcs]==nodes==[int(r["node"]) for r in impacts],"Unexpected descendant or landing order")
    samples=select("HEXBOMBCHECK_SAMPLE",phase=phase,cast=cid)
    state={(int(r["elapsed"]),int(r["node"])):r for r in samples}
    require(len(samples)==len(state)==(final+1)+(len(nodes)-1)*(final-12+1),"Missing/gapped arc samples")
    endpoints={}
    by_age={}
    summary=[]
    for ordinal,arc,impact in zip(nodes,arcs,impacts):
        angle,length,duration,apex,power,size=RULES[ordinal]
        born=0 if ordinal==1 else 12
        p=base if ordinal==1 else endpoints[1]
        theta=math.atan2(direction[1],direction[0])+math.radians(angle)
        target=(p[0]+length*math.cos(theta),p[1]+length*math.sin(theta))
        endpoints[ordinal]=target
        require(int(arc["tick"])==start+born and int(impact["tick"])==start+born+duration
                and float(arc["apex"])==apex and int(arc["ticks"])==duration
                and math.dist(xy(arc),p)<.04 and math.dist(xy(impact),target)<.04
                and abs(float(arc["damage"])-damage*power)<.002 and abs(float(arc["radius"])-radius*size)<.002,
                "Incorrect independently derived geometry or inherited offense")
        for elapsed in range(born,final+1):
            s=state[elapsed,ordinal]
            age=min(elapsed-born,duration);f=age/duration
            pos=tuple(a+(b-a)*f for a,b in zip(p,target))
            height=(65 if ordinal==1 else 8)*(1-f)+4*apex*f*(1-f)
            require(int(s["tick"])==start+elapsed and int(s["age"])==age and math.dist(xy(s),pos)<.04
                    and abs(float(s["h"])-height)<.003 and s["ended"]==("landed" if age==duration else "active"),
                    "Flight deviated from the original casting arc")
        victims=sorted((i for i,pt in coords.items() if math.dist(pt,target)<=radius*size),key=int)
        by_age.setdefault(born+duration,[]).extend((ordinal,i,damage*power) for i in victims)
        summary.append({"node":ordinal,"kind":arc["role"],"age_at_impact":born+duration,"xy":[round(v,2) for v in target],
                        "damage":round(damage*power,4),"radius":round(radius*size,3),"hit_roles":[roles[i] for i in victims]})
    receipts=select("DAMAGE_APPLIED",spell=SPELL,cast=cid);cursor=0
    for age in range(final+1):
        for ordinal,i,amount in by_age.get(age,()):
            r=receipts[cursor];cursor+=1
            require(r["key"]==f'{cast["key"]}.n{ordinal}.t{i}' and r["target"]==i and r["source"]==cast["source"]
                    and r["relation"]=="enemy" and int(r["tick"])==start+age and abs(float(r["before"])-hp[i])<.035
                    and abs(float(r["actual"])-(hp[i]-amount))<.035,"Incorrect native damage or duplicate receipt")
            hp[i]-=amount
        require(all(abs(hp_trail[age,i]-value)<.04 for i,value in hp.items()),"Unexplained HP or premature damage")
    end,=select("HEXBOMB_END",cast=cid)
    require(len(receipts)==cursor==int(end["hits"]) and end["reason"]=="completed" and int(end["tick"])==start+final
            and int(end["impacts"])==int(end["nodes"])==len(nodes),"Unterminated parent or extra hit")
    target_roles={s["node"]:set(s["hit_roles"]) for s in summary}
    for n in nodes:
        require(target_roles[n]=={1:{"base","overlap"},2:{"overlap","bounce"},3:{"left"},4:{"right"}}[n],
                "Layout did not distinguish the inherited strike")
    return {"phase":phase,"cast":int(cid),"facing":float(aim["facing"]),"facing_after":float(turn["facing"]),"arcs":summary}


def inspect(path,run):
    rows=read_native_rows(path,run)
    def select(event,**terms):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in terms.items())]
    end,=select("HEXBOMBCHECK_END",failures=0,owners=2)
    require(not select("HEXBOMBCHECK_ERROR"),"Native scenario failed")
    seat=int(end["client"])
    sessions={r["session"] for r in select("READY",roster="1,2",players=2)}
    require(len(sessions)==1,"Missing two-seat READY")
    cases=select("HEXBOMBCHECK_CASE",**{"pass":1})
    expected={f"expansion_level_{i}" for i in range(2,24)}|{"prepare","start","hud_1","hud_2","expansion_imprint","imprint_ownership",
                   "field_plain1","field_plain2","field_bounce","field_split","round_cancel","finished"}
    require({r["name"] for r in cases}==expected and len(cases)==int(end["cases"])==len(expected),"Missing cases")
    for member,imprint in ((1,"AU_077"),(2,"AU_076")):
        applied=select("CHOICE_APPLIED",player=member)
        require(len(applied)==23 and [r["option"] for r in applied[-3:]]==[SPELL,SPELL,imprint]
                and all(r["origin"]=="ui" for r in applied) and [r["option"] for r in applied].count("UG_006")==5,"Unverified earned ranks/imprints")
        offers=select("CHOICE_OFFER",player=member)
        require(len(offers)==len(applied) and all(a["option"] in o["options"].split(",") for a,o in zip(applied,offers))
                and {"AU_076","AU_077"}<=set(offers[-1]["options"].split(",")),"Missing alternatives")
    clicks=select("CHOICE_NATIVE_PROBE",source=seat)
    require(len(clicks)==23 and all(r["resolved"]==r["button"] and r["touch"]=="0" for r in clicks)
            and select("XP_PICKUP") and select("SEAL_END",outcome="success"),"Missing native inputs or earned seal")
    casts=select("HEXBOMB_START",spell=SPELL)
    require([(r["source"],float(r["damage"]),r["bounce"],r["split"]) for r in casts]==[
        ("1",223.5,"0","0"),("1",245.85,"0","0"),("1",245.85,"1","0"),("2",245.85,"0","1"),("2",245.85,"0","1")]
        and all(float(r["radius"])==144 for r in casts),"Wrong build snapshot or ownership")
    reports=[replay(select,c,phase) for c,phase in zip(casts,PHASES)]
    cut=casts[-1];closed,=select("HEXBOMB_END",cast=cut["cast"],reason="round_ended")
    require(closed["nodes"]=="3" and closed["impacts"]=="1" and len(select("HEXBOMB_IMPACT",cast=cut["cast"]))==1
            and not select("DAMAGE_APPLIED",spell=SPELL,cast=cut["cast"]),"Cancelled descendants survived")
    screens=select("HEXBOMBCHECK_SCREEN",viewer=seat)
    if screens:
        require([s["stage"] for s in screens]==["idle","throw","bounce","split","ended"]
                and [int(r["visible"]) for r in screens]==[0,1,1,2,0],"Missing screen-projected bomb or lingering effect")
    sync={"DAMAGE_APPLIED","HIT_RESOLVED","XP_PICKUP","XP_TEAM","SEAL_OPEN","SEAL_END","CHOICE_OFFER","CHOICE_APPLIED"}
    events=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in sync or
            r["event"].startswith("HEXBOMB") and r["event"]!="HEXBOMBCHECK_SCREEN"]
    return seat,sessions.pop(),events,{"cases_per_seat":len(cases),"native_inputs_per_seat":len(clicks),"casts":reports}


@include_native_input_counts
def verify(room,seats=2):
    room=Path(room)
    logs=sorted(room.glob("lua_player*.log"))
    require(len(logs)==seats==2,"Two original clients required")
    results=[inspect(p,room.name) for p in logs]
    require({r[0] for r in results}=={1,2} and results[0][1:]==results[1][1:],"Desynchronized combat, geometry, inputs or HP")
    return {"run":room.name,"seats":2,"matching_events":len(results[0][2]),**results[0][3]}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("room",type=Path)
    print(json.dumps(verify(p.parse_args().room),ensure_ascii=False,indent=2))

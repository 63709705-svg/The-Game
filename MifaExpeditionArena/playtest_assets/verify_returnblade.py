"""Rebuild each native flight and its per-leg HP receipts for both entry-map clients."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts

from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL="SP_012"


def coords(row,x="x",y="y"):
    return float(row[x]),float(row[y])


def contact_fraction(p,q,t0,t1,radius):
    # Earliest time the relative moving point enters the closed collision circle.
    x,y=p[0]-t0[0],p[1]-t0[1]
    dx,dy=q[0]-p[0]+t0[0]-t1[0],q[1]-p[1]+t0[1]-t1[1]
    c=x*x+y*y-radius*radius
    if c<=0:
        return 0
    a=dx*dx+dy*dy
    b=x*dx+y*dy
    disc=b*b-a*c
    if a and b<0 and disc>=0:
        at=(-b-math.sqrt(disc))/a
        if 0<=at<=1:
            return at
    return None


def replay(cast,rank,select):
    cid=cast["id"]
    snapshots=select("RETURNCHECK_PATH",rank=rank,id=cid)
    require(snapshots and [int(s["age"]) for s in snapshots]==list(range(len(snapshots))),"Discontinuous blade samples")
    tick=int(cast["tick"])
    require([int(s["tick"]) for s in snapshots]==list(range(tick,tick+len(snapshots))),"Battle clock did not match blade age")
    actors=select("RETURNCHECK_TARGET",rank=rank)
    roles={int(a["target"]):a["role"] for a in actors}
    expected_roles={"first","aim","outside"} if rank==1 else {"both","out_only","back_only","outside"}
    require(set(roles.values())==expected_roles and len(roles)==len(expected_roles),"Missing field observers")
    health={(int(s["age"]),int(s["target"])):s for s in select("RETURNCHECK_HEALTH",rank=rank)}
    require(len(health)==len(snapshots)*len(actors),"Missing native positions or HP")
    speed,limit,radius,damage=map(float,(cast["speed"],cast["range"],cast["radius"],cast["damage"]))
    require((speed,limit,radius)==(60,485,95) and abs(damage-(85.5 if rank==1 else 94.05))<.005, "Unexpected cast configuration")
    start=coords(cast)
    here=start
    aim=int(cast["target"])
    require(roles.get(aim)==("aim" if rank==1 else "both"),"Wrong initial aim")
    aim_pos=coords(health[0,aim])
    dist=math.dist(aim_pos,start)
    heading=tuple((b-a)/dist for a,b in zip(start,aim_pos))
    require(math.dist(heading,coords(cast,"dx","dy"))<.00001,"Incorrect initial heading")
    hp={i:8000 for i in roles}
    seen=set()
    planned=[]
    turn_age=math.ceil(limit/speed)
    owner_path=[]
    for age,s in enumerate(snapshots):
        leg=1 if age<=turn_age else 2
        owner=coords(s,"hx","hy")
        owner_path.append(owner)
        outgoing=coords(s)
        require(int(s["leg"])==leg,"Incorrect outward/return transition")
        if age==0:
            expected=start
        elif leg==1:
            expected=tuple(v+d*min(limit,age*speed) for v,d in zip(start,heading))
        else:
            remaining=math.dist(here,owner)
            take=min(1,speed/remaining) if remaining else 0
            expected=tuple(a+(b-a)*take for a,b in zip(here,owner))
        require(math.dist(expected,outgoing)<.045,f"Wrong rank {rank} trajectory at age {age}")
        contacts=[]
        for i in roles:
            t1=coords(health[age,i])
            if age and (leg,i) not in seen:
                at=contact_fraction(here,outgoing,coords(health[age-1,i]),t1,radius)
                if at is not None:
                    contacts.append((at,i))
        for _,i in sorted(contacts):
            before=hp[i]
            hp[i]-=damage
            planned.append((age,leg,i,before,hp[i]))
            seen.add((leg,i))
        for i in roles:
            require(abs(float(health[age,i]["hp"])-hp[i])<.05,"Native observed HP deviates from path")
        here=outgoing
    turn=select("RETURNBLADE_TURN",id=cid)
    end=select("RETURNBLADE_END",id=cid)
    require(len(turn)==len(end)==1 and int(turn[0]["tick"])==tick+turn_age
            and end[0]["reason"]=="returned" and int(end[0]["age"])==len(snapshots)-1
            and end[0]["tick"]==snapshots[-1]["tick"] and math.dist(here,owner_path[-1])<.04,"Blade did not turn or reach its owner")
    raw=select("DAMAGE_APPLIED",cast=cid,spell=SPELL)
    confirmed=select("RETURNBLADE_HIT",id=cid)
    resolved=select("HIT_RESOLVED",cast=cid,spell=SPELL)
    move=math.dist(owner_path[0],owner_path[-1])
    require(len(planned)==len(raw)==len(confirmed)==len(resolved),"Missing or surplus damage receipts")
    for (age,leg,i,before,after),h,w,r in zip(planned,raw,confirmed,resolved):
        key=f"{cast['key']}.l{leg}.t{i}"
        require(h["key"]==w["hitkey"]==r["key"]==key and h["source"]=="1" and h["relation"]=="enemy"
                and (int(h["target"]),int(w["target"]),int(w["leg"]))==(i,i,leg) and int(w["age"])==age
                and h["tick"]==w["tick"]==r["tick"]==str(tick+age) and abs(float(h["amount"])-damage)<.04
                and abs(float(h["before"])-before)<.05 and abs(float(h["actual"])-after)<.05,"Wrong target, leg, owner or native damage")
    hit_legs={role:[leg for leg in (1,2) if (leg,i) in seen] for i,role in roles.items()}
    if rank==1:
        require(move<.04 and hit_legs=={"first":[1,2],"aim":[1,2],"outside":[]},"Invalid two-leg reference")
    else:
        require(move>130 and hit_legs=={"both":[1,2],"out_only":[1],"back_only":[2],"outside":[]},"Missing owner motion or separate per-leg contacts")
    return {"rank":rank,"cast":int(cid),"start_tick":tick,"turn_tick":tick+turn_age,"return_tick":int(end[0]["tick"]),
            "path_samples":len(snapshots),"outbound_cm":limit,"owner_displacement_cm":round(move,3),"damage":damage,
            "targets":{role:{"id":i,"hit_legs":hit_legs[role],"hp_after":round(hp[i],2)} for i,role in roles.items()}}


def read_seat(log,run):
    rows=read_native_rows(log,run)
    def select(event,**keys):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in keys.items())]
    ends=select("RETURNCHECK_END",owners=2,failures=0)
    require(len(ends)==1 and not select("RETURNCHECK_ERROR"),"Incomplete return-blade trial")
    seat=int(ends[0]["client"])
    sessions={r["session"] for r in select("READY",players=2,roster="1,2")}
    require(len(sessions)==1 and all(r["client"]==str(seat) for r in rows),"Unexpected client or session")
    cases={f"expansion_level_{n}" for n in range(2,24)} | {"prepare","start","hud_1","hud_2","returned_1","returned_2",
           "static_damage","moving_damage","round_cleanup","finished"}
    passed=select("RETURNCHECK_CASE",**{"pass":1})
    require(len(passed)==int(ends[0]["cases"])==len(cases) and {p["name"] for p in passed}==cases,"Missing or duplicate assertions")
    require(select("XP_PICKUP"),"Missing earned experience")
    clicks=select("CHOICE_NATIVE_PROBE",source=seat)
    require(len(clicks)==22 and all(c["button"]==c["resolved"] and c["touch"]=="0" for c in clicks),"Missing native input")
    for pid in (1,2):
        applied=select("CHOICE_APPLIED",player=pid)
        offers=select("CHOICE_OFFER",player=pid,kind="level")
        picks=[r["option"] for r in applied]
        require(len(picks)==len(offers)==22 and all(r["origin"]=="ui" and r["option"] in o["options"].split(",") for r,o in zip(applied,offers))
                and set(picks[:-2])=={"SP_003","SP_006","SP_018","UG_006","UG_008"} and picks.count("UG_006")==5
                and picks.count("UG_008")==1 and picks[-2:]==([SPELL,SPELL] if pid==1 else ["SP_008","SP_006"]), "Wrong natural rewards")
    casts=select("RETURNBLADE_START",spell=SPELL)
    require([c["level"] for c in casts]==["1","2","2"] and all(c["source"]=="1" for c in casts),"Unintended cast")
    summaries=[replay(c,rank,select) for rank,c in enumerate(casts[:2],1)]
    cut=select("RETURNBLADE_END",id=casts[-1]["id"],reason="round_ended")
    require(len(cut)==1 and 0<int(cut[0]["age"])<9 and len(select("RETURNBLADE_END"))==3,"Scene cleanup did not interrupt the last cast")
    screens=select("RETURNCHECK_SCREEN",viewer=seat)
    if screens:
        require([s["stage"] for s in screens]==["idle","outbound","returning","ended"] and screens[0]["shown"]==screens[-1]["shown"]=="0","Missing capture stages")
        if seat==1:
            require(all(s["shown"]=="1" for s in screens[1:3]),"Holder could not see moving blade")
    shared={"XP_TEAM","XP_PICKUP","CHOICE_OFFER","CHOICE_APPLIED","HIT_RESOLVED","DAMAGE_APPLIED"}
    sequence=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in shared
              or r["event"].startswith("RETURNBLADE_") or r["event"].startswith("RETURNCHECK_") and r["event"]!="RETURNCHECK_SCREEN"]
    return seat,sessions.pop(),sequence,{"cases_per_seat":len(cases),"native_inputs_per_seat":len(clicks),"flights":summaries,"round_end_age":int(cut[0]["age"])}


@include_native_input_counts
def verify(room,seats=2):
    room=Path(room)
    paths=sorted(room.glob("lua_player*.log"))
    require(len(paths)==seats==2,"Expected both original native logs")
    clients=[read_seat(p,room.name) for p in paths]
    require({c[0] for c in clients}=={1,2} and clients[0][1:]==clients[1][1:],"Peers disagree on path, combat or rewards")
    return {"run":room.name,"seats":2,"matching_events":len(clients[0][2]),**clients[0][3]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    print(json.dumps(verify(parser.parse_args().room),ensure_ascii=False,indent=2))

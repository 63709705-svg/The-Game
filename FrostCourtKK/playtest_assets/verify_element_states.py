"""Replay native -CheckElements state, HP, speed and collision receipts from one or more rooms."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from verify_choices import events, one, require

FIRE, ICE = "EL_1", "EL_4"


def near(value, expected, tolerance=.025):
    require(abs(float(value)-expected) <= tolerance, f"Expected {expected}, got {value}")


def load(path):
    rows = []
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        require("[error]" not in line.lower() and "stack traceback:" not in line.lower(), f"Lua error in {path.name}")
        if "[MIFA] " in line:
            rows.append(dict(re.findall(r"(\w+)=([^\s]+)", line.split("[MIFA] ", 1)[1])))
    require(rows and len({r["client"] for r in rows}) == len({r["run"] for r in rows}) == 1, "Mixed client or run")
    end = one(rows, "ELEMENT_END", failures=0)
    require(not events(rows,"ELEMENT_ERROR") and not events(rows,"ELEMENT_PROBE_ERROR"), "Native scenario failed")
    return rows[:rows.index(end)+1]


def collision_geometry(rows):
    layout = (ROOT / "maps/EntryMap/script/mifa_map_layout.lua").read_text(encoding="utf-8")
    polygon = layout.split("boundary = {", 1)[1].split("obstacles = {", 1)[0]
    points = [(int(x),int(y)) for x,y in re.findall(r"{\s*(-?\d+),\s*(-?\d+)\s*}",polygon)]
    wall = one(rows,"ARENA_WALLS")
    require(len(points) == int(wall["count"]), "Native boundary differs from authored layout")
    rocks = [(float(r["x"]),float(r["y"]),float(r["native_radius"])) for r in events(rows,"ROCK")]
    require(len(rocks) > 0, "No native obstacle geometry")
    return points, float(wall["thickness"])/2, rocks


def knock_distance(r, geometry):
    x,y,dx,dy = (float(r[k]) for k in ("from_x","from_y","dx","dy"))
    body = float(r["body_radius"])
    near(r["limit"],120)
    if r["reason"] == "boss_immune":
        near(r["to_x"],x); near(r["to_y"],y); near(r["distance"],0)
        return 0
    near(math.hypot(dx,dy),1,.00001)
    points,half,rocks = geometry
    candidates = []
    for cx,cy,radius in rocks:
        # Signed entry distance of the directed 120 cm sweep against the inflated circle.
        ox,oy = x-cx,y-cy
        rad = radius+body
        projection = -(dx*ox+dy*oy)
        discriminant = rad*rad-(ox*dy-oy*dx)**2
        if ox*ox+oy*oy <= rad*rad:
            candidates.append((0,"rock"))
        elif projection>=0 and discriminant>=0:
            candidates.append((projection-math.sqrt(discriminant),"rock"))
    for (x0,y0),(x1,y1) in zip(points,points[1:]+points[:1]):
        lo,hi = -math.inf,math.inf
        for start,direction,a,b in [(x,dx,x0,x1),(y,dy,y0,y1)]:
            a,b = min(a,b)-body-half,max(a,b)+body+half
            if direction:
                u,v = sorted(((a-start)/direction,(b-start)/direction))
                lo,hi = max(lo,u),min(hi,v)
            elif not a<=start<=b:
                hi = -math.inf
                break
        if max(0,lo) <= hi:
            candidates.append((max(0,lo),"wall"))
    first = min(((d,why) for d,why in candidates if 0<=d<=120),default=(120,"clear"))
    d = max(0,first[0]-(.5 if first[1]!="clear" else 0))
    require(r["reason"]==first[1],"Wrong blocker for knockback")
    near(r["distance"],d,.055); near(r["to_x"],x+dx*d,.055); near(r["to_y"],y+dy*d,.055)
    return round(d,3)


def replay(rows, owners):
    geometry = collision_geometry(rows)
    active, states, casts, zones, direct, pending, hp, bodies, initial_hp = {}, {}, {}, {}, {}, {}, {}, {}, {}
    expected, additions, knockbacks = {}, defaultdict(list), {}
    dot_rows = []
    active_sources = Counter()
    speeds = defaultdict(list)
    stop = {}
    boss = {(r["round"],r["target"]) for r in events(rows,"ELEMENT_SLOW",boss=1)}

    def checked_state(r):
        key=(r["round"],r["state"])
        require(key in states and states[key]["active"],f"Closed state receipt {key}")
        s=states[key]
        require(all(s[k]==r[k] for k in ("target","instance","spell","source","element")), "State ownership changed")
        return s

    def read_cast(r):
        key=r["key"]
        if ".a" in key:
            m=re.fullmatch(r"r(\d+)\.a(\d+)\.p(\d+)\.t(\d+)",key)
            require(m and m[1]==r["round"] and m[4]==r["target"], "Malformed ground receipt")
            return zones[r["round"],m[2]]
        return casts[key]

    for r in rows:
        event,rn,t = r["event"],r["round"],int(r["tick"])
        if event=="ENEMY_CREATED":
            initial_hp[rn,r["target"]]=float(r["hp"])
        elif event in {"CAST_COMMITTED","AREA_CAST"}:
            require(r["instance"]==f"r{rn}.p{r['source']}.{r['spell']}", "Unstable spell-instance identity")
            if event=="CAST_COMMITTED":
                require(r["key"] not in casts,"Duplicate cast")
                casts[r["key"]]=r
            else:
                zones[rn,r["id"]]=r
        elif event=="UNIT_DIED" and r["team"]=="hero":
            bodies[rn,r["target"]]="dead"
        elif event=="HERO_REVIVED":
            bodies[rn,r["player"]]="alive"
        elif event=="HERO_LEFT":
            bodies[rn,r["player"]]="left"
        elif event=="DAMAGE_APPLIED":
            if r["kind"] not in {"status","spell"}: continue
            key=r["key"]
            dest=(rn,r["target"])
            enemy = r.get("relation")=="enemy" or r["kind"]=="status"
            if enemy:
                prior = hp.get(dest,initial_hp.get(dest))
                if prior is not None: near(r["before"],prior)
                hp[dest]=float(r["actual"])
            if r["kind"]=="status":
                require(key in pending, "DOT without a scheduled pulse")
                s=pending.pop(key)
                require(all(r[k]==s[k] for k in ("target","source","instance","spell"))
                        and r["status"]==s["id"] and int(r["pulse"])==s["pulse"] and t==s["last_dot"],
                        "DOT attribution changed in the HP ledger")
                n=min(float(r["before"]),s["strength"])
                near(r["amount"],n); near(r["actual"],float(r["before"])-n); near(r["after"],float(r["actual"]))
                hit=one(rows,"HIT_RESOLVED",kind="status",key=key,round=rn,tick=t,target=s["target"],source=s["source"])
                owner=bodies.get((rn,r["source"]),"alive")
                require(hit["source_alive"]==str(int(owner=="alive")), "Wrong hit-time owner state")
                dot_rows.append({"round":int(rn),"target":int(r["target"]),"source":int(r["source"]),"state":int(s["id"]),
                                 "tick":t,"key":key,"owner":owner,"before":float(r["before"]),"after":float(r["actual"])})
            else:
                cast=read_cast(r)
                require(key not in direct and cast["source"]==r["source"] and cast["spell"]==r["spell"], "Bad direct receipt")
                direct[key]=(r,cast)
                eligible=enemy and float(r["actual"])>0 and bodies.get((rn,r["source"]))!="left"
                expected[key]=sorted(el for el in (cast["element1"],cast["element2"]) if eligible and el in {FIRE,ICE})
        elif event in {"ELEMENT_APPLY","ELEMENT_REFRESH"}:
            key=r["hit"]
            require(key in direct and r["element"] in expected[key], "Status originated from an ineligible/recursive hit")
            hit,cast=direct[key]
            require(r["tick"]==hit["tick"] and r["target"]==hit["target"] and r["source"]==cast["source"]
                    and r["instance"]==cast["instance"] and r["spell"]==cast["spell"], "Wrong direct origin")
            additions[key].append(r["element"])
            elem=r["element"]; level=int(r["level"])
            if "level" in cast and event=="ELEMENT_APPLY": require(level==int(cast["level"]), "Wrong initial level snapshot")
            candidate=float(cast["damage"])/3 if elem==FIRE else min(15 if (rn,r["target"]) in boss else 45,20+int(cast.get("level",level)))
            group=(rn,r["target"],r["source"],r["instance"],elem)
            state_id=(rn,r["state"])
            if event=="ELEMENT_APPLY":
                require(group not in active and state_id not in states,"Same source stacked, or state ID reused")
                active[group]=state_id
                s={k:r[k] for k in ("target","source","instance","spell","element")}
                s.update(id=r["state"],active=True,strength=candidate,pulse=0,started=t,group=group,
                         applications=0,dots=[],updates=[])
                states[state_id]=s
            else:
                s=checked_state(r)
                require(active[group]==state_id and t<=s["expires"], "Refresh of expired state")
                s["strength"]=max(s["strength"],candidate)
            s["applications"]+=1
            s["expires"]=t+(30 if elem==FIRE else 40)
            s["updates"].append((t,s["expires"]))
            require(int(r["refreshed"])==t and int(r["started"])==s["started"] and int(r["expires"])==s["expires"]
                    and int(r["pulse"])==s["pulse"], "State refresh changed its clock or layer count")
            near(r["strength"],s["strength"],.00001)
            next_tick=s["started"]+10*(s["pulse"]+1) if elem==FIRE else 0
            require(int(r["next_tick"])==next_tick and (elem!=FIRE or next_tick>=t), "Refresh shifted or lost a scheduled tick")
            active_sources[rn,r["target"]]=max(active_sources[rn,r["target"]],
                sum(1 for g in active if g[0]==rn and g[1]==r["target"] and g[-1]==FIRE))
        elif event=="ELEMENT_TICK":
            s=checked_state(r)
            require(s["element"]==FIRE and s["started"]+10*(s["pulse"]+1)==t<=s["expires"], "DOT off cadence")
            s["pulse"]+=1; s["last_dot"]=t; s["dots"].append(t)
            key=f"r{rn}.e{s['id']}.p{s['pulse']}"
            require(r["key"]==key and r["pulse"]==str(s["pulse"]) and key not in pending,"Invalid pulse receipt")
            owner=bodies.get((rn,s["source"]),"alive")
            require(r["source_alive"]==str(int(owner=="alive")) and r["source_left"]==str(int(owner=="left")),
                    "DOT disagrees with native owner death/revival/departure")
            near(r["amount"],s["strength"],.00001)
            pending[key]=s
        elif event=="ELEMENT_TICK_SKIPPED":
            require(r["key"] in pending and r["reason"]=="invulnerable","Unexpected rejected damage tick")
            del pending[r["key"]]
        elif event=="ELEMENT_EXPIRE":
            s=checked_state(r)
            require(int(r["pulse"])==s["pulse"] and int(r["expires"])==s["expires"] and int(r["started"])==s["started"],
                    "Invalid state retirement")
            if r["reason"]=="expired":
                require(s["expires"]==t and (s["element"]!=FIRE or s["pulse"]==(t-s["started"])//10),
                        "Expired early or missed final DOT")
            else:
                require(t<=s["expires"],"Late retirement")
                if s["element"]==FIRE: require(s["started"]+(s["pulse"]+1)*10>=t, "Skipped a pre-retirement DOT")
            s["active"]=False; s["ended"]=t; del active[s["group"]]
        elif event=="ELEMENT_SLOW":
            target=r["target"]; percent=float(r["effective"]); base=float(r["base"])
            strongest=max((states[sid]["strength"] for g,sid in active.items()
                           if g[0]==rn and g[1]==target and g[-1]==ICE),default=0)
            near(percent,strongest); near(r["speed"],base*(1-percent/100),.04)
            speeds[rn,target].append((t,percent,float(r["speed"])))
        elif event=="ELEMENT_KNOCK":
            require(r["hit"] in direct, "Knockback without direct damage")
            h,c=direct[r["hit"]]
            require(c["recipe"]=="RX_04" and expected[r["hit"]]==[FIRE,ICE] and h["target"]==r["target"]
                    and r["tick"]==h["tick"] and r["hit"] not in knockbacks,"Spurious/recursive knockback")
            contact=one(rows,"HIT_RESOLVED",key=r["hit"],target=r["target"],kind="spell",tick=t)
            near(r["from_x"],float(contact["x"]));near(r["from_y"],float(contact["y"]))
            require((r["reason"]=="boss_immune")==((rn,r["target"]) in boss),"Inconsistent boss immunity")
            knockbacks[r["hit"]]=(r["reason"],knock_distance(r,geometry))
        elif event=="CHOICE_WORLD":
            if r["paused"]=="1":
                require(rn not in stop, "World paused twice")
                stop[rn]=t
            else:
                require(stop.pop(rn,None)==t,"Battle clock advanced in choice")
        if rn in stop and event in {"ELEMENT_TICK","ELEMENT_APPLY","ELEMENT_KNOCK","DAMAGE_APPLIED"}:
            raise ValueError("Combat advanced during a frozen choice")

    require(not active and not pending and not stop, "Unretired states, open choice or unresolved DOT")
    require(all(sorted(additions[k])==v for k,v in expected.items()),"Hit vs actual element applications diverged")
    require(set(knockbacks)=={key for key,els in expected.items() if len(els)==2},"Missing compound knockback")
    return mechanics(rows,owners,states,dot_rows,speeds,knockbacks,active_sources)


def mechanics(rows,owners,states,dots,speeds,knocks,sources):
    def case(label):
        return one([r for r in rows if r.get("name")==label],"ELEMENT_CASE",**{"pass":1})
    def shot(key):
        return one(rows,"CAST_COMMITTED",key=key)

    begin=one(rows,"ELEMENT_MECHANICS",stage="begin")
    peer=begin["peer"]
    require(int(begin["native_clients"])==owners and begin["synthetic_peer"]==str(int(owners==1)),"Wrong peer classification")
    multi=case("element_three_independent_burn_sources")
    target=multi["target"]
    require(sources["2",target]==3,"Three burn sources did not coexist")
    trio=[s for (rn,_),s in states.items() if rn=="2" and s["target"]==target and s["element"]==FIRE]
    require(len(trio)==3 and {(s["source"],s["spell"]) for s in trio}=={("1","SP_003"),(peer,"SP_003"),("1","SP_007")},
            "Expected two casters and two owned spells")
    owner=next(s for s in trio if s["source"]=="1" and s["spell"]=="SP_003")
    require(owner["applications"]>=2 and all(len(s["dots"])==3 and s["ended"]==s["expires"] for s in trio),
            "Same-source refresh or independent cadence missing")
    same=case("element_refresh_same_instance")
    require(same["first"]!=same["second"] and shot(same["first"])["instance"]==shot(same["second"])["instance"]==owner["instance"],
            "Two native casts did not retain the spell instance")
    total=case("element_burn_expires_without_recursion")
    same_target=[d for d in dots if d["target"]==int(target) and d["round"]==2]
    near(float(total["before"])-float(total["after"]),sum(d["before"]-d["after"] for d in same_target),.045)

    statuses=case("element_ice_alone_native_speed")
    slow_target=statuses["target"]
    native=speeds["2",slow_target]
    require([p for _,p,_ in native]==[27,34,27,0],"Expected one native 27→34→27→0 sequence on the same target")
    probes=events(rows,"ELEMENT_SLOW_PROBE",round=2,target=slow_target)
    stages=["base","weak","strong","refresh","fallback","restored"]
    require([r["stage"] for r in probes]==stages and [int(r["count"]) for r in probes]==[0,1,2,2,1,0],
            "Missing baseline or overlapping weak/strong sources")
    baseline=float(probes[0]["base"])
    for probe,percent in zip(probes,[0,27,34,34,27,0]):
        near(probe["effective"],percent);near(probe["base"],baseline);near(probe["native"],baseline*(1-percent/100),.04)
    w=states["2",probes[1]["weak"]]
    s=states["2",probes[2]["strong"]]
    require(w["spell"]=="SP_013" and s["spell"]=="SP_003" and w["source"]==peer and s["source"]=="1" and
            w["target"]==s["target"]==slow_target and w["started"]<s["started"]<w["updates"][0][1] and
            any(s["started"]<when<s["expires"] and until>w["updates"][0][1] for when,until in w["updates"]) and
            s["ended"]==s["expires"]<w["ended"]==w["expires"],
            "Weak source did not span strong application, refresh under it and remain after its natural expiry")
    require([t for t,_,_ in native]==[w["started"],s["started"],s["ended"],w["ended"]],
            "Native speed changes do not line up with independent source receipts")
    require(probes[3]["weak"]==probes[4]["weak"]==w["id"] and probes[3]["strong"]==s["id"]
            and int(probes[3]["weak_expires"])==w["expires"] and int(probes[3]["strong_expires"])==s["expires"],
            "Native probes and actual retained-source lifetimes diverge")
    def sweep(label,why):
        obs=case(label)
        reason,dist=knocks[obs["key"]]
        require(reason==why,"Missing "+why+" native movement case")
        return {"target":int(obs["target"]),"distance_cm":dist}
    distances={key:sweep(label,key) for key,label in (
        ("clear","element_combo_along_direct_hit"),("rock","element_rock_truncates_push"),
        ("wall","element_wall_truncates_push"),("boss_immune","element_boss_policy_on_native_unit"))}
    require(all(0<distances[key]["distance_cm"]<120 for key in ("rock","wall")),"No positive truncated displacement")
    boss_target=str(distances["boss_immune"]["target"])
    capped=speeds["2",boss_target]
    require([pct for _,pct,_ in capped]==[15,0] and case("element_boss_policy_on_native_unit")["native_proxy"]=="1",
            "Native boss-policy proxy lacked the independent cap or reset")

    orphan=case("element_burn_survives_owner_death")
    retained=[d for d in dots if d["round"]==2 and d["state"]==int(orphan["state"])]
    require(len(retained)==3 and [d["owner"] for d in retained]==["dead","alive","alive"]
            and all(d["source"]==int(peer) for d in retained),"A revival recreated or reassigned the snapshot")
    killed=case("element_tick_kills_after_owner_left")
    final=one(rows,"UNIT_DIED",round=2,kind="status",source=peer,key=killed["key"],target=killed["target"],team="enemy",deaths=1)
    lethal=one(rows,"DAMAGE_APPLIED",key=killed["key"],source=peer,target=killed["target"],kind="status",tick=final["tick"])
    require(float(lethal["actual"])==0 and len(events(rows,"UNIT_DIED",round=2,target=killed["target"]))==1
            and len(events(rows,"XP_ORB_DROP",round=2,source=killed["target"]))==1,
            "Detached owner did not receive single native lethal attribution and one drop")
    require(any(d["key"]==killed["key"] and d["owner"]=="left" for d in dots),"Lethal burn occurred before owner departure")
    rejects=events(rows,"HIT_REJECTED",round=2,key=killed["key"])
    require(len(rejects)==2 and all(r["reason"]=="closed_status" for r in rejects), "Closed tick could be replayed")

    # A cast already in flight and the two children of an already committed volley
    # inherit the original snapshot; a fresh cast after the second attunement carries both.
    prior=case("old_orb_keeps_first_element")
    old=shot(prior["shot"])
    second=one(rows,"ATTUNE_APPLIED",round=1,player=1,spell="SP_003",node=14)
    impact=one(rows,"DAMAGE_APPLIED",key=old["key"],kind="spell")
    require(old["element1"]==FIRE and old["element2"]=="none" and rows.index(old)<rows.index(second)<rows.index(impact),
            "Old cast did not cross a real second attunement")
    freeze=case("active_state_frozen")
    held=int(freeze["tick"])
    one(rows,"CHOICE_WORLD",round=1,tick=held,paused=1)
    require(shot(freeze["shot"])==old and any(s["element"]==FIRE and s["target"]==freeze["target"] and s["started"]<=held<=s["ended"]
                                             for (rn,_),s in states.items() if rn=="1"),"No running burn during frozen choice")
    family=case("element_split_inherits_pre_attune_snapshot")
    parent=shot(family["parent"])
    for k in ("first","second"):
        child=shot(family[k])
        require(child["parent"]==parent["cast"] and child["generation"]=="1" and
                all(child[field]==parent[field] for field in ("instance","element1","element2","recipe")) and child["element2"]=="none",
                "Split child inherited a later build")
    center=case("element_zone_center_uses_cast_facing")
    fresh=one(rows,"AREA_CAST",round=2,id=center["area"],spell="SP_013",recipe="RX_04")
    prior_zones=[z for z in events(rows,"AREA_CAST",round=2,source=peer,spell="SP_013") if
                 z["target"]==center["target"] and int(z["tick"])<int(fresh["tick"]) and z["element1"]==ICE and z["element2"]=="none"]
    require(prior_zones and fresh["instance"]==prior_zones[-1]["instance"],"Wrong old/new area snapshot")
    prior_area=prior_zones[-1]
    require(len(events(rows,"AREA_PULSE",round=2,id=prior_area["id"]))==3 and float(center["dot"])>11900,
            "Expected three independently timed prior-area pulses and a forward center-line push")
    for label,relation in (("element_ally_never_receives_status","ally"),("element_objective_no_status","objective")):
        f=case(label)
        one(rows,"DAMAGE_APPLIED",round=2,key=f["key"],relation=relation)
        require(not [r for r in rows if r.get("event") in {"ELEMENT_APPLY","ELEMENT_REFRESH","ELEMENT_KNOCK"}
                     and r.get("hit")==f["key"]],"Friendly/prop damage produced status")
    return {
        "state_instances":len(states),"dot_receipts":len(dots),"three_simultaneous_burns":[{
            "player":int(s["source"]),"spell":s["spell"],"instance":s["instance"],"state":int(s["id"]),
            "applications":s["applications"],"applied_at":s["started"],"expires":s["expires"],
            "damage_per_tick":round(s["strength"],6),"damage_ticks":s["dots"]
        } for s in trio], "three_source_native_hp":{"before":float(total["before"]),"after":float(total["after"])},
        "native_movement_speed":[{"stage":r["stage"],"tick":int(r["tick"]),"slow_percent":float(r["effective"]),
                                  "speed_cm_s":float(r["native"]),"sources":int(r["count"])} for r in probes],
        "slow_sources":{"weak":{"state":int(w["id"]),"source":int(w["source"]),"spell":w["spell"],"changes":w["updates"]},
                        "strong":{"state":int(s["id"]),"source":int(s["source"]),"spell":s["spell"],"changes":s["updates"]}},
        "boss_policy_proxy_speed":[{"tick":t,"slow_percent":p,"speed_cm_s":v} for t,p,v in capped],
        "knockback":distances,"owner_death_and_revival":retained,
        "kill_after_simulated_departure":{"seat":int(peer),"synthetic_peer":owners==1,"key":killed["key"],
            "target":int(killed["target"]),"tick":int(final["tick"]),"native_hp_before":float(lethal["before"]),
            "native_hp_after":0,"deaths":1,"xp_drops":1}}


def verify(folder):
    paths=sorted(folder.glob("*.log")) if folder.is_dir() else [folder]
    clients=[load(p) for p in paths]
    count=len(clients)
    seats={str(n) for n in range(1,count+1)}
    require(1<=count<=4 and {c[0]["client"] for c in clients}==seats and
            len({c[0]["run"] for c in clients})==1,"Wrong client count, run or duplicate seat")
    common={"CAST_COMMITTED","AREA_CAST","AREA_PULSE","AREA_END","SPELL_CONTACT","HIT_RESOLVED","DAMAGE_APPLIED","HIT_REJECTED",
            "FRIENDLY_FIRE","UNIT_DIED","HERO_REVIVED","HERO_LEFT","XP_ORB_DROP","CHOICE_WORLD","TRAINING_LOCK",
            "ELEMENT_APPLY","ELEMENT_REFRESH","ELEMENT_EXPIRE","ELEMENT_SLOW","ELEMENT_KNOCK","ELEMENT_TICK",
            "ELEMENT_TICK_SKIPPED","ELEMENT_MECHANICS","ELEMENT_SLOW_PROBE","ELEMENT_CASE","ELEMENT_END"}
    baseline=tokens=report=None
    sessions=set()
    for rows in clients:
        ready=events(rows,"READY")
        require(all(r["roster"]==",".join(sorted(seats)) and r["players"]==str(count) for r in ready) and
                set(r["round"] for r in ready)=={"1","2","3"},"Missing ready or restart for the entire room")
        sessions.update(r["session"] for r in ready)
        peer={seat:one(rows,"PEER",round=1,source=seat)["token"] for seat in seats}
        require(all(re.fullmatch(re.escape(ready[0]["session"])+rf"-1-{seat}-\d+",token)
                    for seat,token in peer.items()) and len(set(peer.values()))==count and (tokens is None or peer==tokens),
                "Independent peers not mutually observed in this session")
        tokens=peer
        normalized=[{k:v for k,v in r.items() if k!="client"} for r in rows if r["event"] in common]
        require(baseline is None or normalized==baseline,"Native owners disagree on shared ordered evidence")
        baseline=normalized
        result=replay(rows,count)
        require(report is None or report==result,"Computed state results differ across peers")
        report=result
    require(len(sessions)==1,"Multiple native sessions")
    return {"run":clients[0][0]["run"],"session":sessions.pop(),"owners":count,"matching_records":len(baseline),**report}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs",type=Path,nargs="+",help="Directory containing one native log per client")
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    reports=[verify(path) for path in args.logs]
    require(len({r["run"] for r in reports})==len(reports),"Duplicate native runs")
    output=json.dumps({"passed":True,"runs":reports},ensure_ascii=False,indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        args.out.write_text(output+"\n",encoding="utf-8")
    print(output)

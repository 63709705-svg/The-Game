"""Reconstruct each dagger's ray, first contacts and native HP from the two original Y3 clients."""
import argparse
import json
import math
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts

from verify_piercing import read_expansion_rows as read_native_rows, require

SPELL = "SP_014"
COMMON = ("UG_006 SP_007 UG_006 SP_003 SP_003 SP_007 UG_006 SP_018 SP_018 SP_007 "
          "UG_006 SP_003 SP_003 SP_003 UG_006 SP_018 SP_018 SP_018 UG_008 SP_007").split()


def point(row):
    return float(row["x"]), float(row["y"])


def entry(origin, unit, direction, radius):
    dx, dy = (u-o for u, o in zip(unit, origin))
    along = dx*direction[0] + dy*direction[1]
    side = abs(dx*direction[1] - dy*direction[0])
    if side > radius or along + math.sqrt(radius**2-side**2) < 0:
        return math.inf
    return max(0.0, along-math.sqrt(radius**2-side**2))


def replay(cast, targets, hp, select):
    cid, source, cap = map(int, (cast["id"], cast["source"], cast["cap"]))
    start, start_tick = point(cast), int(cast["tick"])
    speed, radius, limit, damage = map(float, (cast["speed"], cast["radius"], cast["range"], cast["damage"]))
    require((speed, radius, limit) == (60, 22, 720) and abs(damage-69.3)<.001, "Wrong launch snapshot")
    require(int(cast["imprint"]) == cap-1 and cast["level"] == "2", "Wrong rank or per-blade allowance")
    face = select("PHANTOMCHECK_FACING",source=source)
    require(len(face)==1 and math.dist(point(face[0]), start)<.005, "Missing native owner facing")
    heading = math.atan2(float(face[0]["ty"])-start[1], float(face[0]["tx"])-start[0])
    nearest=min(targets.values(),key=lambda a:math.dist(point(a),start))
    require(int(nearest["depth"])==-1 and (float(nearest["x"])-start[0])*math.cos(heading)
            +(float(nearest["y"])-start[1])*math.sin(heading)<-75,"No nearer enemy behind owner")
    require(abs(math.degrees(heading)-float(cast["heading"]))<.0001, "Wrong baseline direction")
    streams = select("PHANTOM_BLADE", id=cid)
    require([int(s["blade"]) for s in streams]==[1,2,3], "Missing independent blades")
    age_hits = {}
    end_ages = []
    for i, (stream, offset) in enumerate(zip(streams, (-24,0,24)), 1):
        theta = heading+math.radians(offset)
        direction = math.cos(theta), math.sin(theta)
        require(int(stream["offset"])==offset and math.dist(direction,(float(stream["dx"]),float(stream["dy"])))<.000002,
                "Wrong spread direction")
        distances = sorted((entry(start, point(actor), direction, radius), tid) for tid, actor in targets.items())
        contacts = [(d, tid) for d, tid in distances if d<=limit][:cap]
        require([(targets[tid]["lane"],int(targets[tid]["depth"])) for _,tid in contacts]==[(str(i),n) for n in range(1,cap+1)],
                "Field does not isolate individual lanes and depths")
        end_distance = contacts[-1][0]
        end_age = math.ceil(end_distance/speed)
        end_ages.append(end_age)
        events = select("PHANTOM_HIT", id=cid, blade=i)
        require(len(events)==len(contacts)==cap, "Different contact budget")
        for index, ((d,tid), hit) in enumerate(zip(contacts,events),1):
            age = math.ceil(d/speed)
            expected_pos = tuple(a+d*b for a,b in zip(start,direction))
            key = f"{cast['key']}.b{i}.t{tid}"
            require(hit["hitkey"]==key and int(hit["target"])==tid and int(hit["source"])==source
                    and int(hit["hits"])==index and int(hit["age"])==age and int(hit["tick"])==start_tick+age
                    and math.dist(expected_pos,point(hit))<.035, "Wrong collision location, order, age, source or receipt")
            age_hits.setdefault(age,[]).append((tid,key))
        ends = select("PHANTOM_END",id=cid,blade=i,reason="target_cap")
        require(len(ends)==1 and int(ends[0]["age"])==end_age and int(ends[0]["hits"])==cap
                and int(ends[0]["tick"])==start_tick+end_age, "Wrong dagger retirement")
        path = select("PHANTOMCHECK_PATH", id=cid, blade=i)
        require([int(p["age"]) for p in path]==list(range(end_age+1)), "Incomplete independent position samples")
        for age,p in enumerate(path):
            distance = min(age*speed,end_distance)
            expected = tuple(a+distance*b for a,b in zip(start,direction))
            require(int(p["tick"])==start_tick+age and math.dist(expected,point(p))<.035
                    and int(p["hits"])==sum(d<=distance+.002 for d,_ in contacts)
                    and p["state"]==("target_cap" if age==end_age else "active"), "Incorrect straight flight")
    native = select("DAMAGE_APPLIED", cast=cid, spell=SPELL)
    resolved = select("HIT_RESOLVED", cast=cid, spell=SPELL)
    require(len(native)==len(resolved)==3*cap and [n["key"] for n in native]==[n["key"] for n in resolved],
            "Damage and engine receipt totals disagree")
    receipts = {r["key"]:r for r in native}
    samples = select("PHANTOMCHECK_HP",id=cid)
    require(len(samples)==len(targets)*(max(end_ages)+1), "Missing HP samples")
    history = {(int(s["age"]),int(s["target"])):s for s in samples}
    for age in range(max(end_ages)+1):
        for tid,key in age_hits.get(age,[]):
            receipt = receipts[key]
            require(int(receipt["source"])==source and int(receipt["target"])==tid and receipt["relation"]=="enemy"
                    and int(receipt["tick"])==start_tick+age and abs(float(receipt["amount"])-damage)<.02
                    and abs(float(receipt["before"])-hp[tid])<.04 and abs(float(receipt["actual"])-(hp[tid]-damage))<.04,
                    "Unexpected native damage, target or attribution")
            hp[tid] -= damage
        for tid in targets:
            sample=history[age,tid]
            require(abs(float(sample["hp"])-hp[tid])<.04 and int(sample["tick"])==start_tick+age,
                    "Observed native health diverges from geometry")
    return {"cast":cid,"owner":source,"imprint":cap-1,"targets_per_blade":cap,"start_tick":start_tick,
            "origin_cm":list(start),"damage":damage,"end_ages":end_ages,
            "hit_ages":{str(k):[a for a,_ in v] for k,v in age_hits.items()},
            "targets_after":[{"actor":tid,"lane":int(r["lane"]),"depth":int(r["depth"]),"hp":round(hp[tid],2)}
                             for tid,r in targets.items()]}


def inspect(path, run):
    rows=read_native_rows(path,run)
    def select(event, **fields):
        return [r for r in rows if r["event"]==event and all(r.get(k)==str(v) for k,v in fields.items())]
    end=select("PHANTOMCHECK_END",owners=2,failures=0)
    require(len(end)==1 and not select("PHANTOMCHECK_ERROR"), "Incomplete native trial")
    seat=int(end[0]["client"])
    ready=select("READY",players=2,roster="1,2")
    require(len({r["session"] for r in ready})==1 and all(r["client"]==str(seat) for r in rows),"Wrong session")
    passed=select("PHANTOMCHECK_CASE",**{"pass":1})
    expected={"prepare","start","hud_1","hud_2","expansion_imprint","imprint_per_owner","one_per_blade",
              "two_per_blade","round_cleanup","finished"} | {f"expansion_level_{n}" for n in range(2,24)}
    require(len(passed)==len(expected)==int(end[0]["cases"]) and {p["name"] for p in passed}==expected,"Missing native cases")
    require(select("XP_PICKUP") and len(select("SEAL_SPAWN"))==3 and len(select("SEAL_END",outcome="success",left=0))==1,
            "Missing XP and three native seal breaks")
    clicks=select("CHOICE_NATIVE_PROBE",source=seat)
    require(len(clicks)==23 and all(c["button"]==c["resolved"] and c["touch"]=="0" for c in clicks),"Native card input missing")
    for owner in (1,2):
        picks=select("CHOICE_APPLIED",player=owner)
        offers=select("CHOICE_OFFER",player=owner)
        require(len(offers)==len(picks)==23 and [p["option"] for p in picks]==COMMON+[SPELL,SPELL,"AU_067" if owner==1 else "AU_007"]
                and all(p["origin"]=="ui" and p["option"] in o["options"].split(",") for p,o in zip(picks,offers))
                and "AU_067" in offers[-1]["options"].split(","), "Wrong native offers, cards or per-owner imprint")
    targets={int(t["target"]):t for t in select("PHANTOMCHECK_TARGET")}
    require(len(targets)==11 and all(float(t["hp"])==8000 for t in targets.values()),"Invalid eleven-target field")
    hp={tid:8000.0 for tid in targets}
    casts=select("PHANTOM_START",spell=SPELL)
    require([(c["source"],c["cap"]) for c in casts]==[("2","1"),("1","2"),("1","2")]
            and len({c["key"] for c in casts})==3 and math.dist(point(casts[0]),point(casts[1]))<.01,"Unequal firing positions or budgets")
    trials=[replay(c,targets,hp,select) for c in casts[:2]]
    cut=select("PHANTOM_END",id=casts[2]["id"],reason="round_ended")
    require(len(cut)==3 and {c["blade"] for c in cut}=={"1","2","3"} and len({c["age"] for c in cut})==1
            and 0<int(cut[0]["age"])<5 and len(select("PHANTOM_END"))==9 and len(select("DAMAGE_APPLIED",spell=SPELL))==9,
            "Cleanup did not stop all blades before their next contacts")
    screens=select("PHANTOMCHECK_SCREEN",viewer=seat)
    if screens:
        require([(s["stage"],s["shown"]) for s in screens]==[("idle","0"),("fan","3"),("piercing","3"),("ended","0")],
                "Missing fan or residual daggers on local camera")
    shared={"XP_TEAM","XP_PICKUP","CHOICE_OFFER","CHOICE_APPLIED","DAMAGE_APPLIED","HIT_RESOLVED","SEAL_OPEN","SEAL_END","SEAL_SPAWN"}
    sync=[tuple(sorted((k,v) for k,v in r.items() if k!="client")) for r in rows if r["event"] in shared
          or r["event"].startswith("PHANTOM") and r["event"] not in {"PHANTOMCHECK_VIEW","PHANTOMCHECK_SCREEN"}]
    result={"cases_per_seat":len(passed),"native_inputs_per_seat":len(clicks),"trials":trials,"settlement_age":int(cut[0]["age"])}
    return seat,ready[0]["session"],sync,result


@include_native_input_counts
def verify(room, seats=2):
    room=Path(room)
    logs=sorted(room.glob("lua_player*.log"))
    require(len(logs)==seats==2, "Expected two native logs")
    clients=[inspect(p,room.name) for p in logs]
    require({r[0] for r in clients}=={1,2} and clients[0][1:]==clients[1][1:],"Clients differ in order, ownership, flight or HP")
    return {"run":room.name,"seats":2,"matching_events":len(clients[0][2]),**clients[0][3]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    print(json.dumps(verify(parser.parse_args().room),indent=2,ensure_ascii=False))

"""Read one isolated Y3 room, validating owner receipts, positions, native damage and peer agreement."""
import argparse
import json
import re
from pathlib import Path
from verify_piercing import read_native_rows
from verify_spell_upgrades import include_native_input_counts, base_choices_for_room, gained_rate

FIELDS=re.compile(r"(\w+)=([^\s]+)")
BASE_CASES={"prepare_visible","native_roster_and_start","cardinal_four_directions","cardinal_first_contacts",
            "cardinal_repeat_gap","cardinal_repeat_receipts","cardinal_range_cleanup","range_finished","cardinal_paused_world","cardinal_kill_drop_pickup","cardinal_terminal_cleanup","cardinal_hero_attributes"}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def route_evidence(rows, casts):
    def exactly(name, **criteria):
        matches=[(i,r) for i,r in enumerate(rows) if r["event"]==name and all(r.get(k)==str(v) for k,v in criteria.items())]
        need(len(matches)==1,f"Expected one {name} {criteria}, got {len(matches)}")
        return matches[0]

    tests=[(i,e) for i,e in enumerate(rows) if e["event"]=="CARDINAL_CASE" and e.get("name")=="cardinal_kill_drop_pickup"]
    need(len(tests)==1,"Missing real pickup case")
    case_at,case=tests[0]
    key,orb,enemy=case["key"],case["orb"],case["target"]
    need(key in {e["key"] for e in casts},"Lethal key is not a cardinal ray")
    indices=[]
    for event,criteria in [
        ("CAST_COMMITTED",dict(key=key,source=1,spell="SP_006")),
        ("HIT_RESOLVED",dict(key=key,target=enemy,spell="SP_006",relation="enemy")),
        ("DAMAGE_APPLIED",dict(key=key,target=enemy,spell="SP_006",relation="enemy")),
        ("UNIT_DIED",dict(key=key,target=enemy,source=1,team="enemy")),
        ("XP_ORB_DROP",dict(id=orb,source=enemy,kind="EN_001",amount=4)),
        ("XP_ATTRACT",dict(id=orb,player=1)),
        ("XP_PICKUP",dict(id=orb,player=1,amount=4)),
        ("XP_TEAM",dict(id=orb,player=1,gained=4))]:
        i,row=exactly(event,**criteria)
        indices.append(i)
        if event=="DAMAGE_APPLIED":
            need(float(row["before"])==30 and float(row["actual"])==0 and float(row["amount"])==30,"Incorrect lethal HP receipt")
    need(indices==sorted(set(indices)) and indices[-1]<case_at,"Misordered lethal→team XP chain")
    need(int(rows[indices[-1]]["total"])==int(case["xp_before"])+4==int(case["xp_after"]) and
         int(rows[indices[-2]]["tick"])>int(rows[indices[-3]]["tick"]),"Missing flight or wrong shared XP")
    for kind in ("XP_ORB_DROP","XP_ATTRACT","XP_PICKUP","XP_TEAM"):
        need(sum(r["event"]==kind and r.get("id")==orb for r in rows)==1,"Duplicate shard transition "+kind)
    first,auto_start=exactly("CARDINAL_AUTO_BEGIN",source=1)
    last,auto_end=exactly("CARDINAL_AUTO_END",source=1)
    need(last>first and int(auto_end["to"])-int(auto_start["from"])==200,"Wrong automatic-cast observation window")
    automatic=[r for r in rows[first+1:last] if r["event"]=="CARDINAL_VOLLEY" and r["source"]=="1" and r["volley"]=="1"]
    need(len(automatic)==len({r["group"] for r in automatic})==int(1.46*(1+gained_rate(rows,"SP_006"))*10),"Wrong automatic volley count")
    return orb,key,len(automatic)



def read_one(path, seats):
    markers, run, client = [], None, None
    for number, line in enumerate(path.read_text("utf-8-sig",errors="replace").splitlines(), 1):
        need("stack traceback:" not in line.lower() and "[error]" not in line.lower(), f"Lua error in {path.name}:{number}")
        if "[MIFA] " not in line:
            continue
        e=dict(FIELDS.findall(line.split("[MIFA] ",1)[1]))
        if e.get("event")=="CARDINAL_ERROR" or e.get("event")=="CARDINAL_PROBE_ERROR":
            raise ValueError(f"Native cardinal failure at {path.name}:{number}")
        if run is None:run,client=e.get("run"),e.get("client")
        need(run and client and e.get("run")==run and e.get("client")==client,"Mixed rooms or seats")
        markers.append(e)
    endings=[i for i,e in enumerate(markers) if e.get("event")=="CARDINAL_END"]
    need(len(endings)==1,"Expected exactly one native scenario completion")
    markers=markers[:endings[0]+1]
    ready=[r for r in markers if r["event"]=="READY"]
    need(ready and all(r.get("players")=="2" and r.get("roster")=="1,2" for r in ready)
         and len({r["session"] for r in ready})==1,"Two active owners were not initialized")
    ending=markers[-1]
    need(ending["event"]=="CARDINAL_END" and ending["failures"]=="0" and int(ending["owners"])==seats, "Room incomplete")
    cases=[e for e in markers if e["event"]=="CARDINAL_CASE"]
    required=BASE_CASES | ({"cardinal_imprint_is_per_seat"} if seats>1 else set())
    if any(r["event"]=="CARDINAL_CONTENT_BEGIN" for r in markers):
        markers=base_choices_for_room(path,run,markers,read_native_rows)
        required.update(("expansion_level_2","expansion_level_3","expansion_build_hud","expansion_imprint",
                         "expansion_level_4","expansion_level_5","expansion_rank2_hits"))
        expected={"1":["UG_007","SP_006","AU_014","UG_007","SP_006"],
                  "2":["UG_007","SP_006","AU_007","UG_007","SP_003"]}
        selected=[r for r in markers if r["event"]=="CHOICE_APPLIED"]
        need(len(selected)==10 and all(r.get("origin")=="ui" for r in selected)
             and all([r["option"] for r in selected if r["player"]==seat]==options for seat,options in expected.items()),
             "Expansion selections did not come from ten native choices")
        my_choices=[r for r in markers if r["event"]=="CHOICE_NATIVE_PROBE" and r.get("source")==client]
        need(len(my_choices)==5 and all(r.get("touch")=="0" and r.get("button")==r.get("resolved") for r in my_choices),
             "Owner did not resolve and touch all five native buttons")
        need(len({r["slot"] for r in markers if r["event"]=="SEAL_BREAK"})==3,"Missing real three-seal reward")
    need({e["name"] for e in cases}==required and len(cases)==len(required) and len(cases)==int(ending["cases"])
         and all(e["pass"]=="1" for e in cases),"Missing/failed or repeated fixture cases")
    for name in ("prepare_visible","native_roster_and_start","range_finished"):
        need(next(c for c in cases if c["name"]==name).get("owners")==str(seats),"Missing client acknowledgement: "+name)
    casts=[e for e in markers if e["event"]=="CAST_COMMITTED" and e.get("spell")=="SP_006"]
    need(len({e["key"] for e in casts})==len(casts),"Duplicate cast keys")
    by_key={e["key"]:e for e in casts}
    receipts=[e for e in markers if e["event"]=="DAMAGE_APPLIED" and e.get("key") in by_key]
    need(len({e["key"] for e in receipts})==len(receipts),"A ray applied damage twice")
    cancellations=[e for e in markers if e["event"]=="SHOT_CANCEL" and e.get("key") in by_key]
    terminal=[e["key"] for e in receipts+cancellations]
    need(len(terminal)==len(set(terminal))==len(casts) and set(terminal)==set(by_key),
         "Every live ray must terminate exactly once through contact, range or round cleanup")
    need({e["reason"] for e in cancellations}=={"range","round_ended"},"Unexpected cancellation reason")
    first=[e for e in casts if e["source"]=="1" and int(e["burst"])<=2]
    groups={}
    for ray in first:
        groups.setdefault((int(ray["burst"]),int(ray["shot"])),[]).append(ray)
    need(set(groups)=={(1,1),(2,1),(2,2)},"Incorrect base or imprinted volley count")
    hp={e["key"]:e for e in receipts}
    first_targets=[]
    for rule, rays in groups.items():
        need(len(rays)==4,"Incorrect number of rays")
        dirs=[]
        targets=[]
        for e in rays:
            dx,dy=float(e["tx"])-float(e["x"]),float(e["ty"])-float(e["y"])
            need(abs(dx)+abs(dy)>0 and (dx==0 or dy==0),"Non-cardinal ray")
            dirs.append(((dx>0)-(dx<0),(dy>0)-(dy<0)))
            out=hp.get(e["key"])
            need(out and out["spell"]=="SP_006" and out["kind"]=="spell" and out["relation"]=="enemy","Missing ordinary enemy receipt")
            need(float(e["damage"])==118 and abs(float(out["before"])-float(out["after"])-118)<.02 and abs(float(out["amount"])-118)<.02,
                 "Incorrect first-contact HP delta")
            targets.append(out["target"])
        need(dirs==[(1,0),(0,1),(-1,0),(0,-1)] and len(set(targets))==4,"Direction order or target uniqueness")
        if not first_targets:first_targets=targets
        need(targets==first_targets,"Mismatched targets on repeat volley")
    first_tick=int(groups[(2,1)][0]["tick"])
    second_tick=int(groups[(2,2)][0]["tick"])
    need(second_tick-first_tick==4,"Wrong prototype volley interval")
    orb,lethal_key,auto_count=route_evidence(markers,casts)
    digest=[]
    for e in markers:
        event=e["event"]
        if (event.startswith("CARDINAL_") or event in ("CAST_COMMITTED","HIT_RESOLVED","DAMAGE_APPLIED","SHOT_CANCEL") and e.get("key") in by_key
                or event=="UNIT_DIED" and e.get("key")==lethal_key or event.startswith("XP_") and e.get("id")==orb):
            digest.append({k:v for k,v in sorted(e.items()) if k not in {"client"}})
    return run,int(client),digest,len(cases),len(casts),len(receipts),ready[0]['session'],auto_count


@include_native_input_counts
def verify(folder,seats):
    need(seats==2,"Cardinal engineering verification requires the two live owners")
    paths=sorted(folder.glob("lua_player*.log"))
    need(len(paths)==seats,"Unexpected number of native client logs")
    runs=[read_one(p,seats) for p in paths]
    need({r[0] for r in runs}=={runs[0][0]} and {r[1] for r in runs}==set(range(1,seats+1)),"Players or room mismatch")
    need(runs[0][0]==folder.name,"Native run id does not equal the requested folder")
    need(len({r[6] for r in runs})==1,"Peers report different native room sessions")
    need(all(r[2]==runs[0][2] for r in runs),"Ordering, frame or actual HP differs across clients")
    return {"run":runs[0][0],"seats":seats,"cases_per_client":runs[0][3],
            "rays_per_client":runs[0][4],"contact_receipts_per_client":runs[0][5],"cancelled_rays_per_client":runs[0][4]-runs[0][5],"compared_events":len(runs[0][2]),
            "equal_per_peer":True,"ordinary_kill_xp":4,"automatic_group_starts_per_200_ticks":runs[0][7],"explicit_design_values":{"damage":118,"repeat_gap_ticks":4,"world_axes":True}}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("folder",type=Path);p.add_argument("--players",type=int,choices=(2,),required=True)
    p.add_argument("--report",type=Path)
    args=p.parse_args()
    result=json.dumps(verify(args.folder,args.players),ensure_ascii=False,indent=2)
    if args.report:args.report.write_text(result+"\n","utf-8")
    print(result)

"""Compare same-process camp counters and anonymized allocation capacities from existing recordings."""
from collections import Counter
import json
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent
ARCHIVE=HERE.parents[1]
PARTY=ARCHIVE/"T15_四人连续长压_20261202"
OLD=ARCHIVE/"T15-06_选卡与回营内存复测_20261129"/"回营内存"
CAPACITIES=(16580608,33554432)
MIB=1048576


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def fields(line):
    return {k.decode():v.decode("utf-8") for k,v in re.findall(rb"\b(\w+)=([^\s]+)",line)}


def party(rid):
    room=PARTY/rid
    perf=room/"performance"
    d=read(room/"回营内存核对.json")
    identity=read(perf/"seat_processes.json")
    if d["room"]!=identity["run"] or d["room"]!=rid:raise ValueError("Mismatched party room")
    seats={}
    for s,owner in identity["seats"].items():
        points=d["camps"][s]
        snapshots={}
        for i,p in enumerate(points):
            path=perf/f"party-soak-camp-regions/P{s}_camp{i}.json"
            if path.is_file():
                row=read(path)
                if not (row["cycle"]==i and row["pid"]==owner["pid"] and row["process_start_filetime"]==owner["process_start_filetime"]
                        and p["enter_qpc"]<=row["start_qpc_s"]<=row["finish_qpc_s"]<=p["leave_qpc"]):
                    raise ValueError("Mismatched region scan")
                snapshots[i]=row
        transitions=[]
        for i in range(1,len(points)):
            a,b=points[i-1],points[i]
            change=dict(camps=[i-1,i],private_delta_B=b["quiet_private_B"]["median"]-a["quiet_private_B"]["median"],
                        working_set_delta_B=b["quiet_working_set_B"]["median"]-a["quiet_working_set_B"]["median"])
            if "lua_kib_at_leave" in a and "lua_kib_at_leave" in b:
                change["lua_delta_KiB"]=b["lua_kib_at_leave"]-a["lua_kib_at_leave"]
            if i-1 in snapshots and i in snapshots:
                old,new=snapshots[i-1],snapshots[i]
                change["private_region_delta_B"]=new["private_committed_B"]-old["private_committed_B"]
                groups={}
                for cap in CAPACITIES:
                    x=old["by_reservation_size_B"].get(str(cap),{})
                    y=new["by_reservation_size_B"].get(str(cap),{})
                    groups[str(cap)]=dict(before_B=x.get("committed_B",0),after_B=y.get("committed_B",0),
                        net_B=y.get("committed_B",0)-x.get("committed_B",0),reservation_count=y.get("reservation_count",0),
                        existing_base_delta_B=y.get("existing_delta_B",0),new_base_commit_B=y.get("new_commit_B",0),
                        removed_base_commit_B=y.get("removed_commit_B",0))
                change["capacities"]=groups
                change["other_capacities_delta_B"]=change["private_region_delta_B"]-sum(v["net_B"] for v in groups.values())
            transitions.append(change)
        clean=d["game_cleanup"][s]
        seats[s]=dict(transitions=transitions,camp_objects=[p["object_peaks"] for p in points],
            lua_KiB=[p.get("lua_kib_at_leave") for p in points],
            clear_events=[r for r in clean if r.get("event")=="ENEMY_LIFETIME_CLEAR" or r.get("reason")=="reset"])
    return dict(room=rid,seats=seats)


def solo(path):
    snaps=[json.loads(l) for l in (path/"performance/camp_regions.jsonl").open(encoding="utf-8-sig")]
    owner={(x["run"],x["pid"],x["creation_filetime"]) for x in snaps}
    if len(owner)!=1 or [x["cycle"] for x in snaps]!=list(range(10)) or any(x["status"]!="sampled" for x in snaps):
        raise ValueError("Expected ten matched same-process camps")
    rid,pid,_=next(iter(owner))
    marks={}
    with next(path.glob("lua_player01*.log")).open("rb") as f:
        for line in f:
            if b" event=CAMP_MEMORY_BEGIN " not in line and b" event=CAMP_MEMORY_END " not in line:continue
            v=fields(line)
            if v["run"]!=rid or v["client"]!="1":raise ValueError("Mixed native camp counters")
            marks.setdefault(int(v["cycle"]),{})[v["event"]]=v
    points={}
    for r in snaps:
        i=r["cycle"]
        before=marks[i]["CAMP_MEMORY_BEGIN"]
        after=marks[i]["CAMP_MEMORY_END"]
        if not (int(before["counter_ns"])/1e9<=r["scan_start_qpc_s"]<=r["scan_end_qpc_s"]<=int(after["counter_ns"])/1e9):
            raise ValueError("Scan not inside its native camp")
        points[str(i)]=dict(lua_KiB=float(before["lua_kib"]),counters={k:int(after[k]) for k in
            ("heroes","enemies","projectiles","orbs","choice","areas","area_fx","particles","tracked_units",
             "old_units","old_particles","timers","ctimers","ltimers","old_timers","stale_callbacks","audio","loops") if k in after})
    details={}
    for capacity in CAPACITIES:
        series=[{tag:v["committed_B"] for tag,v in r["private_allocations"].items() if sum(v.values())==capacity} for r in snaps]
        steps=[]
        for i,(a,b) in enumerate(zip(series,series[1:])):
            shared=a.keys()&b.keys()
            pos=sum(max(b[k]-a[k],0) for k in shared)
            neg=sum(max(a[k]-b[k],0) for k in shared)
            new=sum(b[k] for k in b.keys()-a.keys())
            removed=sum(a[k] for k in a.keys()-b.keys())
            net=sum(b.values())-sum(a.values())
            if pos-neg+new-removed!=net:raise ValueError("Reservation amounts do not reconcile")
            steps.append(dict(camps=[i,i+1],net_B=net,same_tag_increases_B=pos,same_tag_decreases_B=neg,
                entered_capacity_group_B=new,left_capacity_group_B=removed))
        cohorts={}
        for lo in (1,6):
            tables=series[lo:]
            always=set.intersection(*(set(x) for x in tables))
            tags=[]
            for tag in sorted(always):
                v=[x[tag] for x in tables]
                dx=[y-x for x,y in zip(v,v[1:])]
                tags.append(dict(tag=tag,committed_B=v,increased_steps=sum(x>0 for x in dx),decreased_steps=sum(x<0 for x in dx)))
            cohorts[f"{lo}_to_9"]=dict(present_every_checkpoint=len(always),
                always_present_net_B=sum(x["committed_B"][-1]-x["committed_B"][0] for x in tags),
                tags_increased_multiple_times=sum(x["increased_steps"]>=2 for x in tags),
                tags_with_both_grow_and_shrink=sum(x["increased_steps"]>0 and x["decreased_steps"]>0 for x in tags),
                tags=tags)
        details[str(capacity)]=dict(totals_B=[sum(a.values()) for a in series],steps=steps,cohorts=cohorts)
    return dict(room=rid,pid=pid,camp_points=points,capacities=details)


def sdk_room():
    room=ARCHIVE/"T15-06_占位版内存归因_20261128"
    marks={}
    for line in (room/"lua_player01_test_account1.log").open("rb"):
        if b" event=MEMDIAG_POINT stage=result_post_gc " not in line:continue
        x=fields(line)
        if x["run"]!="5f33192778f44077bae8d43612112a94" or x["client"]!="1":raise ValueError("Mixed archived SDK samples")
        marks[int(x["cycle"])]=dict(lua_KiB=float(x["gc_after_kib"]),**{k:int(v) for k,v in x.items()
            if k.startswith(("sdk_","probe_")) or k in ("choice_nodes","choice_panels")})
    if set(marks)!=set(range(1,10)):raise ValueError("Missing legacy SDK markers")
    return marks


if __name__=="__main__":
    rooms={k:party(r) for k,r in (("A","3b52209b5ba14908a16045a3e3a48679"),("B","d12f68594c18411ab9b80841ee80a5d7"),
            ("C","5707854b1277437ea52c8f065cac29ec"))}
    solo_paths=[next(OLD.glob("11_*/第二轮中断_第十局野外")),next(OLD.glob("14_*/f9f7991a96f54eb08c42a542aeea9199"))]
    report=dict(party_rooms=rooms,historical_nine_camp_solo=[solo(p) for p in solo_paths],older_post_gc_sdk=sdk_room(),
        note="Capacity aggregates and the committed count at an identical reservation label cannot establish same page "
             "positions or continuous live game allocations. Per-seat repeated observations share the same game and machine.")
    (HERE/"连续营地同进程分组和项目计数.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")

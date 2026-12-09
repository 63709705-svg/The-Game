"""Reconcile the exact committed virtual page positions observed at each quiet camp."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

CAPACITY=16580608
PAGE=4096


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def unpack(runs, scale=1, capacity=CAPACITY):
    result={}
    for tag,items in runs.items():
        if not re.fullmatch("[0-9a-f]{24}|[0-9a-f]{32}",tag):
            raise ValueError("Not an anonymized reservation")
        mask=end=0
        for start,count in items:
            if start%scale or count%scale:raise ValueError("Unaligned page range")
            start,count=start//scale,count//scale
            if start<end or count<=0 or start+count>capacity//PAGE:
                raise ValueError("Overlapping or invalid relative page range")
            mask|=((1<<count)-1)<<start
            end=start+count
        result[tag]=mask
    return result


def runs(mask):
    intervals=[]
    while mask:
        start=(mask&-mask).bit_length()-1
        shifted=mask>>start
        count=(shifted^(shifted+1)).bit_length()-1
        intervals.append([start,count])
        mask^=((1<<count)-1)<<start
    return intervals


def compare(series, capacity=CAPACITY):
    names=list(series)
    maps=list(series.values())
    labels=sorted(set().union(*(m.keys() for m in maps)))
    timeline=Counter()
    steps=[]
    for n in range(1,len(names)):
        row=Counter()
        grew,cleared,reappeared={},{},{}
        for tag in labels:
            past,current=maps[n-1].get(tag,0),maps[n].get(tag,0)
            new,gone=current&~past,past&~current
            seen=0
            for earlier in maps[:n-1]: seen|=earlier.get(tag,0)
            returned=new&seen
            contiguous_seen=0
            if tag in maps[n]:
                for earlier in reversed(maps[:n]):
                    if tag not in earlier:break
                    contiguous_seen|=earlier[tag]
            row["same_positions_B"]+=(past&current).bit_count()*PAGE
            row["added_B"]+=new.bit_count()*PAGE
            row["removed_B"]+=gone.bit_count()*PAGE
            row["first_observed_positions_B"]+=(new&~seen).bit_count()*PAGE
            row["reappeared_after_absent_checkpoint_B"]+=returned.bit_count()*PAGE
            row["reappeared_while_capacity_tag_present_at_intervening_checkpoints_B"]+=(returned&contiguous_seen).bit_count()*PAGE
            row["reappeared_after_capacity_tag_was_absent_B"]+=(returned&~contiguous_seen).bit_count()*PAGE
            if tag not in maps[n-1]:row["added_in_new_capacity_tags_B"]+=new.bit_count()*PAGE
            if tag not in maps[n]:row["removed_with_capacity_tag_B"]+=gone.bit_count()*PAGE
            if new:grew[tag]=runs(new)
            if gone:cleared[tag]=runs(gone)
            if returned:reappeared[tag]=runs(returned)
        net=sum(x.bit_count() for x in maps[n].values())-sum(x.bit_count() for x in maps[n-1].values())
        if net*PAGE!=row["added_B"]-row["removed_B"]:raise ValueError("Page reconciliation failed")
        steps.append(dict(before=names[n-1],after=names[n],net_B=net*PAGE,**row,
            added_relative_page_runs=grew,removed_relative_page_runs=cleared,reappeared_relative_page_runs=reappeared))
    for tag in labels:
        groups={"":(1<<(capacity//PAGE))-1}
        for table in maps:
            active=table.get(tag,0)
            next_groups={}
            for mask_name,bits in groups.items():
                for flag,mask in (("1",bits&active),("0",bits&~active)):
                    if mask:next_groups[mask_name+flag]=mask
            groups=next_groups
        for name,mask in groups.items():
            if "1" in name:timeline[name]+=mask.bit_count()*PAGE
    totals={name:sum(bits.bit_count()*PAGE for bits in table.values()) for name,table in series.items()}
    for i,name in enumerate(names):
        if totals[name]!=sum(count for history,count in timeline.items() if history[i]=="1"):
            raise ValueError("Page history does not reconstruct camp totals")
    cohorts={}
    for i,name in enumerate(names):
        born={h:n for h,n in timeline.items() if h.index("1")==i}
        cohorts[name]=dict(first_observed_B=sum(born.values()),
            committed_at_all_subsequent_checkpoints_B=sum(n for h,n in born.items() if "0" not in h[i:]),
            committed_at_final_checkpoint_B=sum(n for h,n in born.items() if h[-1]=="1"))
    return dict(stages=names,capacity_B=capacity,page_size_B=PAGE,committed_B=totals,steps=steps,
        first_observed_cohorts=cohorts,page_history_B=dict(sorted(timeline.items())),
        interpretation="1 denotes committed at the corresponding scan, 0 absent from the committed pages in this "
        "capacity group. Identical virtual page positions do not establish continuous liveness or identity of a game object.")


def project_counters(path,room,seat,camps):
    points={c["cycle"]:{} for c in camps}
    with path.open("rb") as fp:
        for line in fp:
            if b" event=PARTY_SOAK_CAMP " not in line and b" event=PARTY_SOAK_CAMP_HANDLES " not in line:continue
            row={k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",line)}
            cycle=int(row["cycle"])
            if row["client"]!=seat or row["run"]!=room or cycle not in points or row["phase"]!="prepare":
                raise ValueError("Wrong owner or stage for native camp counters")
            point=points[cycle]
            q=int(row["counter_ns"])/1e9
            if row["event"]=="PARTY_SOAK_CAMP_HANDLES":
                if "handles_qpc" in point:raise ValueError("Duplicate camp handle counts")
                point["handles_qpc"]=q
                point["handles"]={k:int(v) for k,v in row.items() if k.startswith(("sdk_","choice_"))}
            else:
                if "lua_qpc" in point:raise ValueError("Duplicate Lua memory sample")
                point.update(lua_qpc=q,lua_KiB=float(row["lua_kib"]))
    for c in camps:
        point=points[c["cycle"]]
        if abs(point["lua_qpc"]-c["leave_qpc"])>1e-6:raise ValueError("Lua reading from a different checkpoint")
        if "handles_qpc" in point:
            if point["handles_qpc"]<point["lua_qpc"]:raise ValueError("Handle counts precede native camp marker")
            point["elapsed_to_handle_marker_ms"]=(point["handles_qpc"]-point["lua_qpc"])*1000
    if any("handles" in p for p in points.values()) and not all("handles" in p for p in points.values()):
        raise ValueError("Partial series of camp handle counts")
    return points


def analyze(room):
    perf=room/"performance"
    seats=read(perf/"seat_processes.json")
    receipt=read(perf/"party-soak-camp-regions/receipt.json")
    soak=read(perf/"party_soak.json")
    if not(room.name==seats["run"]==receipt["room"]==soak["room"]) or set(seats["seats"])!=set("1234"):
        raise ValueError("Room or seat identity mismatch")
    if receipt["stop"]!="supervisor stop_present":raise ValueError("Incomplete room receipt")
    output={}
    for s,owner in seats["seats"].items():
        signed=receipt["seats"][s]
        cycles=list(range(soak["cycles"]+1))
        if signed["cycles"]!=cycles or signed["pid"]!=owner["pid"] or signed["creation_filetime"]!=owner["process_start_filetime"]:
            raise ValueError("Missing camp or seat owner")
        capacity_series={}
        scans=[]
        for cycle,checkpoint in zip(cycles,soak["seats"][s]["camps"],strict=True):
            snap=read(perf/f"party-soak-camp-regions/P{s}_camp{cycle}.json")
            if (snap["cycle"]!=cycle or checkpoint["cycle"]!=cycle or snap["pid"]!=owner["pid"]
                    or snap["process_start_filetime"]!=owner["process_start_filetime"] or
                    not checkpoint["enter_qpc"]<=snap["start_qpc_s"]<=snap["finish_qpc_s"]<=checkpoint["leave_qpc"]):
                raise ValueError("Camp identity or clock mismatch")
            groups={str(CAPACITY):snap["target_capacity_pages"],**snap.get("additional_capacity_pages",{})}
            if cycle and set(groups)!=set(capacity_series):raise ValueError("Captured capacities differ between camps")
            for key,grp in groups.items():
                size=int(key)
                if grp["capacity_B"]!=size or grp["page_size_B"]!=PAGE:raise ValueError("Unexpected capacity")
                table=unpack(grp["reservations"],capacity=size)
                aggregate=snap["by_reservation_size_B"].get(key,{})
                if (sum(m.bit_count()*PAGE for m in table.values())!=aggregate.get("committed_B",0)
                        or len(table)!=aggregate.get("reservation_count",0)):
                    raise ValueError("Page geometry disagrees with original capacity summary")
                capacity_series.setdefault(key,{})[f"camp{cycle}"]=table
            scans.append([snap["start_qpc_s"],snap["finish_qpc_s"]])
        output[s]=dict(pid=owner["pid"],scans=scans,**compare(capacity_series.pop(str(CAPACITY))),
                       additional_capacity_groups={k:compare(series,int(k)) for k,series in capacity_series.items()})
        samples=project_counters(room/owner["log"],room.name,s,soak["seats"][s]["camps"])
        output[s]["project_counts_by_cycle"]=samples
        project=[]
        for i in range(1,len(samples)):
            before,after=samples[i-1],samples[i]
            prev,cur=before.get("handles",{}),after.get("handles",{})
            handles={k:cur[k]-prev[k] for k in sorted(prev.keys()&cur.keys())}
            project.append(dict(camps=[i-1,i],lua_delta_KiB=after["lua_KiB"]-before["lua_KiB"],
                handle_deltas=handles,new_handle_fields=sorted(cur.keys()-prev.keys()),missing_handle_fields=sorted(prev.keys()-cur.keys()),
                primary_capacity_net_B=output[s]["steps"][i-1]["net_B"],
                other_capacity_net_B={k:g["steps"][i-1]["net_B"] for k,g in output[s]["additional_capacity_groups"].items()}))
        output[s]["project_deltas_by_cycle"]=project
    return dict(room=room.name,seats=output)


def archived_warm_room(room):
    perf=room/"performance"
    owner=read(perf/"seat_processes.json")["seats"]["1"]
    series,other={},{}
    for stage in ("camp_before_round2","before","after","returned_camp"):
        snap=read(perf/f"party-boss-pages-{stage}.json")
        if snap["run"]!=room.name or snap["pid"]!=owner["pid"] or snap["creation_filetime"]!=owner["process_start_filetime"]:
            raise ValueError("Archived P1 page data identity mismatch")
        if snap["page_size_B"]!=PAGE or snap["status"]!="sampled":raise ValueError("Unexpected archived page geometry")
        table=unpack(snap["private_commit_ranges"],PAGE)
        capacity={tag:v["committed_B"] for tag,v in snap["private_allocations"].items() if sum(v.values())==CAPACITY}
        if {tag:bits.bit_count()*PAGE for tag,bits in table.items()}!={tag:v for tag,v in capacity.items() if v}:
            raise ValueError("Archived page geometry disagrees with reservation totals")
        series[stage]={tag:table.get(tag,0) for tag in capacity}
        other[stage]={tag:v["committed_B"] for tag,v in snap["private_allocations"].items() if sum(v.values())==32*1048576}
    changes=[]
    for a,b in zip(list(other),list(other)[1:]):
        prev,now=other[a],other[b]
        both=prev.keys()&now.keys()
        up=sum(max(now[k]-prev[k],0) for k in both)
        down=sum(max(prev[k]-now[k],0) for k in both)
        entered=sum(now[k] for k in now.keys()-prev.keys())
        left=sum(prev[k] for k in prev.keys()-now.keys())
        delta=sum(now.values())-sum(prev.values())
        if delta!=up-down+entered-left:raise ValueError("32 MiB group totals do not reconcile")
        changes.append(dict(before=a,after=b,net_B=delta,same_reservation_up_B=up,same_reservation_down_B=down,
                            entered_capacity_group_B=entered,left_capacity_group_B=left))
    aggregate=dict(capacity_B=32*1048576,totals_B={k:sum(t.values()) for k,t in other.items()},steps=changes,
        interpretation="The historical 32 MiB group records amounts per reservation, without offsets for individual pages.")
    return dict(room=room.name,seat="1",**compare(series),other_capacity_amounts=aggregate)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("room",type=Path)
    ap.add_argument("output",type=Path)
    ap.add_argument("--archived-warm",action="store_true",help="Use historical C P1's camp-to-camp page data")
    args=ap.parse_args()
    report=archived_warm_room(args.room) if args.archived_warm else analyze(args.room)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")

"""Classify already-anonymized P1 commit evidence by expedition phase and observed SDK call intervals."""
from bisect import bisect_right
from collections import Counter,defaultdict
import argparse
import csv
import json
from pathlib import Path
import re


def read(path):return json.loads(path.read_text(encoding="utf-8-sig"))


def marks(path,rid):
    boss,menus,opened={},[],{}
    sdk=defaultdict(list)
    begin=end=None
    batches=[]
    n=0
    pickup=0
    with path.open("rb") as fp:
        for line in fp:
            if not any(x in line for x in (b"source_event=BOSS_SPAWN ",b"action=CHOICE_OPEN ",b"action=CHOICE_CLOSE ",
                    b"event=PARTY_WARM_CALLS",b"event=PICKUP_LABEL_NATIVE_SPAN ")):continue
            v={k.decode():val.decode() for k,val in re.findall(rb"\b(\w+)=([^\s]+)",line)}
            event=v.get("event")
            if event not in ("NATURAL_MARK","NATURAL_CARD_TRACE","PARTY_WARM_CALLS","PARTY_WARM_CALLS_BEGIN",
                             "PARTY_WARM_CALLS_END","PICKUP_LABEL_NATIVE_SPAN"):continue
            if v["run"]!=rid or v["client"]!="1":raise ValueError("Foreign P1 native log event")
            if event=="NATURAL_MARK" and v.get("source_event")=="BOSS_SPAWN":boss[int(v["round"])]=int(v["counter_ns"])
            elif event=="NATURAL_CARD_TRACE":
                batch=v["batch"]
                if v["action"]=="CHOICE_OPEN":opened[batch]=(int(v["counter_ns"]),v.get("seats","").split(","))
                elif v["action"]=="CHOICE_CLOSE":
                    first,seats=opened.pop(batch)
                    menus.append((first,int(v["counter_ns"]),batch,"1" in seats or seats==[""]))
            elif event=="PARTY_WARM_CALLS_BEGIN":begin=int(v["counter_ns"])
            elif event=="PARTY_WARM_CALLS_END":end=dict(q=int(v["counter_ns"]),batches=int(v["batches"]),calls=int(v["calls"]))
            elif event=="PARTY_WARM_CALLS":
                batches.append(int(v["batch"]))
                for row in v["spans"].split(";"):
                    kind,a,b=row.split(",")
                    a,b=int(a),int(b)
                    if b<a:raise ValueError("Invalid SDK interval")
                    sdk[kind].append((a,b))
                    n+=1
            elif event=="PICKUP_LABEL_NATIVE_SPAN":
                a,b=int(v["start_ns"]),int(v["end_ns"])
                if b<a:raise ValueError("Invalid pickup interval")
                sdk["pickup_"+v["action"]].append((a,b))
                pickup+=1
    complete=bool(begin and end and end["calls"]==n and batches==list(range(1,end["batches"]+1)))
    index,totals={},{}
    for kind,periods in sdk.items():
        merged=[]
        for a,b in sorted(periods):
            if merged and a<=merged[-1][1]:merged[-1][1]=max(merged[-1][1],b)
            else:merged.append([a,b])
        index[kind]=([a for a,b in merged],[b for a,b in merged])
        totals[kind]=dict(calls=len(periods),union_wall_ms=sum(b-a for a,b in merged)/1e6)
    return boss,menus,index,dict(verified_batch_sequence=complete,start_ns=begin,end=end,pickup_spans=pickup,kinds=totals)


def stage(t,soak,boss,menus):
    for a,b,name,participates in menus:
        if a<=t<b:return "selection" if participates else "team_selection_without_P1",name
    for r in soak["rounds"]:
        i=r["cycle"]; battle=int(r["battle_qpc"]*1e9);settle=int(r["settle_qpc"]*1e9)
        if battle<=t<settle:return ("boss" if i in boss and t>=boss[i] else "field"),None
        if settle<=t<int(soak["camps"][i]["enter_qpc"]*1e9):return "settlement_to_camp",None
    for camp in soak["camps"]:
        if int(camp["enter_qpc"]*1e9)<=t<=int(camp["leave_qpc"]*1e9):return "camp",None
    return "departure_or_outside_phase_marks",None


def analyze(room):
    perf=room/"performance"; folder=perf/"party-camp-source"
    events=read(folder/"matched.json"); vm=read(perf/"party-soak-vm/receipt.json")
    manifest=read(perf/"seat_processes.json"); owner=manifest["seats"]["1"]
    full=read(perf/"party_soak.json"); cycles=full["cycles"]
    if not (events["run"]==vm["run"]==manifest["run"]==full["room"]==room.name and events["pid"]==owner["pid"]
            and events["creation_filetime"]==owner["process_start_filetime"] and events["frequency_hz"]==vm["frequency_hz"]):
        raise ValueError("Cross-room or cross-PID evidence")
    missing=sorted(set(range(cycles+1))-set(events["camps"]))
    valid=(not missing and not events["errors"] and events["checked_vm_stream"] and
           all(t["source_interval_tail_omissions"]==0 for t in events["transitions"]))
    for cycle in events["camps"]:
        s=read(folder/f"camp{cycle}.json"); camp=full["seats"]["1"]["camps"][cycle]
        if not (owner["pid"]==s["pid"] and owner["process_start_filetime"]==s["creation_filetime"] and s["run"]==room.name and
                camp["enter_qpc"]<=s["start_qpc"]/vm["frequency_hz"]<=s["end_qpc"]/vm["frequency_hz"]<=camp["leave_qpc"]):
            raise ValueError("P1 page scan is outside its quiet camp")
    raw=set()
    lifecycle=set()
    primary_extents=defaultdict(Counter)
    commit_requests=[]
    with (perf/"party-soak-vm/vm.csv").open(encoding="utf-8",newline="") as fp:
        for row in csv.DictReader(fp):
            if row["seat"]=="1":
                if int(row["pid"])!=owner["pid"]:raise ValueError("Unexpected P1 VA PID")
                key=int(row["qpc_ticks"]),int(row["tid"]),int(row["flags"])
                op=int(row["op"])
                lifecycle.add((key[0],key[1],op,key[2]))
                if op!=98:continue
                raw.add(key)
                if row.get("size_B"):primary_extents[key][int(row["size_B"])]+=1
                if key[2]&0x1000:commit_requests.append((*key,int(row["size_B"])))
    boss,menus,index,scope=marks(room/owner["log"],room.name)
    hz=vm["frequency_hz"]
    identities=defaultdict(list)
    with (perf/"choice-cpu/thread-identities.csv").open(encoding="utf-8-sig",newline="") as fp:
        for row in csv.DictReader(fp):
            if row["seat"]=="1" and int(row["pid"])==owner["pid"]:
                identities[int(row["tid"])].append((float(row["first_qpc"]),row["thread_creation_filetime"],row["description"]))
    paths=[perf/"dxgi_fallback/dxgi_frames.csv",room/"DXGI/dxgi_frames.csv"]
    presents=defaultdict(Counter)
    present_lifetime={}
    dxgi=next((p for p in paths if p.is_file()),None)
    if dxgi:
        hdr=read(perf/"seat-present.json")
        if hdr["run"]!=room.name or owner["pid"] not in hdr["pids"] or hdr["events_lost"] or hdr["log_buffers_lost"]:
            raise ValueError("P1 DXGI ownership/quality check failed")
        with dxgi.open(encoding="utf-8-sig",newline="") as fp:
            for row in csv.DictReader(fp):
                if int(row["ProcessId"])==owner["pid"]:
                    chain,tid,q=row["SwapChainAddress"],int(row["ThreadId"]),int(row["QpcTime"])
                    presents[chain][tid]+=1
                    if (chain,tid) not in present_lifetime:present_lifetime[chain,tid]=[q,q]
                    else:
                        bounds=present_lifetime[chain,tid]
                        bounds[0],bounds[1]=min(q,bounds[0]),max(q,bounds[1])
    main=max(presents,key=lambda k:sum(presents[k].values()),default=None)
    cache={}
    def context(q,tid):
        key=q,tid
        if key not in cache:
            ns=q*1000000000//hz
            category,batch=stage(ns,full["seats"]["1"],boss,menus)
            joined=[]
            for kind,(starts,ends) in index.items():
                i=bisect_right(starts,ns)-1
                if i>=0 and ns<=ends[i]:joined.append(kind)
            ids=identities.get(tid,[])
            unique={z[1] for z in ids}
            bound=next((r for r in ids if r[0]<=q/hz and len(unique)==1 and r[1] and r[1]!="0"),None)
            observed=present_lifetime.get((main,tid))
            cache[key]=dict(phase=category,choice_batch=batch,overlapping_project_call_intervals=sorted(joined),
                named_thread_if_recorded=bound[2] if bound and bound[2] else None,
                thread_creation_filetime_if_bound=bound[1] if bound else None,
                numeric_tid_ever_on_P1_primary_chain=bool(observed),
                tid_observed_presenting_P1_primary_chain=bool(bound and observed and observed[0]<=q<=observed[1]),
                warm_sdk_window=bool(scope["start_ns"] and scope["end"] and
                    scope["start_ns"]<=ns<=scope["end"]["q"]))
        return cache[key]
    summaries=[]
    for transition in events["transitions"]:
        counted,tid_groups=Counter(),Counter()
        grouping_requests=defaultdict(set)
        for row in transition["rows"]:
            phase=None
            methods=[]
            if row["status"]=="last_observed_commit":
                key=row["commit_qpc"],row["tid"],row["flags"]
                if key not in raw:raise ValueError("Attributed P1 commit absent from the primary VA CSV")
                row["context"]=context(*key[:2])
                extents=primary_extents[key]
                row["primary_vm_request_extent_B"]=next(iter(extents)) if len(extents)==1 else None
                row["primary_vm_rows_with_same_QPC_TID_flags"]=sum(extents.values())
                phase=row["context"]["phase"];methods=row["context"]["overlapping_project_call_intervals"]
                tid_groups[row["capacity_B"],row["tid"],phase,row["following_checkpoint"]]+=row["bytes"]
            group=(row["capacity_B"],row["status"],row["following_checkpoint"],phase,tuple(methods))
            counted[group]+=row["bytes"]
            if row["status"]=="last_observed_commit":
                grouping_requests[group].add((row["commit_qpc"],row["tid"],row["flags"]))
        before,after=transition["camps"]
        prev=read(folder/f"camp{before}.json")
        cur=read(folder/f"camp{after}.json")
        baseline,baseline_bytes=Counter(),Counter()
        for q,tid,flags,extent in commit_requests:
            if prev["end_qpc"]<q<cur["start_qpc"]:
                ctx=context(q,tid)
                group=ctx["phase"],ctx["warm_sdk_window"],tuple(ctx["overlapping_project_call_intervals"])
                baseline[group]+=1
                baseline_bytes[group]+=extent
        summaries.append(dict(camps=transition["camps"],following_camp=transition["following_camp"],
            all_P1_commit_request_comparison=[dict(phase=k[0],within_instrumented_warm_window=k[1],
                overlapping_project_calls=k[2],all_owned_commit_requests=n,all_owned_requested_B=baseline_bytes[k])
                for k,n in baseline.items()],
            attributed_tid_totals=[dict(capacity_B=k[0],tid=k[1],phase=k[2],following_checkpoint=k[3],bytes=v)
                for k,v in tid_groups.items()],
            groups=[dict(capacity_B=k[0],status=k[1],following_checkpoint=k[2],phase=k[3],
                         overlapping_project_calls=k[4],bytes=v,
                         distinct_observed_QPC_TID_flags=len(grouping_requests[k]) if k[1]=="last_observed_commit" else None)
                    for k,v in counted.items()]))
    final_path=folder/"final_gc.json"
    post=read(final_path) if final_path.exists() else dict(status="not_recorded")
    if post.get("status")=="closed":
        if not (post["run"]==room.name and post["pid"]==owner["pid"] and
                post["creation_filetime"]==owner["process_start_filetime"]):
            raise ValueError("Post-trial P1 process provenance mismatch")
        earliest=post["stages_ns"]["idle"][0]
        for row in post["positions"]:
            q=row.get("source_qpc")
            if q is not None:row["source_context"]=context(q,row["source_tid"])
            if "action_qpc" in row:
                key=row["action_qpc"],row["action_tid"],row["operation"],row["flags"]
                if key not in lifecycle:raise ValueError("Post-trial action absent from P1 source VM")
        post["scope"]=dict(verified_P1_vm=not missing and not events["errors"] and post["checked_vm_stream"] and
            post["tail_omissions_from_final_scan_through_lua_settled"]==0,normal_timing_ends_before_post_trial=True,
            first_post_trial_marker_ns=earliest)
    return dict(run=room.name,pid=owner["pid"],full_camp_series_and_loss_free=valid,missing_camps=missing,
        project_span_quality=scope,summaries=summaries,transitions=events["transitions"],
        final_camp_warm_positions=post,
        interpretation="A matched record is the last observable same-PID commit request covering a virtual page position. "
            "An SDK interval overlaps in time only. No calling thread is recorded in the project interval; an operation "
            "could be unrelated or asynchronous. Repeated committed positions do not establish survival of the same object.")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("room",type=Path);ap.add_argument("output",type=Path)
    args=ap.parse_args()
    args.output.write_text(json.dumps(analyze(args.room),ensure_ascii=False,indent=2),encoding="utf-8")

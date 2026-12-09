"""Check whether the P1 thread with cold, once-per-second commits has same-page named heap records."""
import argparse
from bisect import bisect_left
from collections import Counter,defaultdict
import cmath
import csv
import json
import math
from pathlib import Path
import re


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def measure(room,candidate_tid=None):
    p=room/"performance"
    receipt=read(p/"party-soak-vm/receipt.json")
    owners=read(p/"seat_processes.json")
    assert room.name==receipt["run"]==owners["run"]
    assert not receipt["errors"] and not any(receipt[k] for k in ("events_lost","realtime_buffers_lost","consumer_events_lost"))
    owner=owners["seats"]["1"]
    hz=receipt["frequency_hz"]
    ticks=defaultdict(list)
    with (p/"party-soak-vm/vm.csv").open(encoding="utf-8-sig",newline="") as f:
        for r in csv.DictReader(f):
            if (r["seat"],r["op"],r["flags"],r["size_B"])==("1","98","4096","98304"):
                assert int(r["pid"])==owner["pid"]
                ticks[int(r["tid"])].append(int(r["qpc_ticks"]))
    camp=None
    controls=defaultdict(list)
    with (room/owner["log"]).open("rb") as f:
        for line in f:
            if b"counter_ns=" not in line:
                continue
            if b" event=PARTY_SOAK_CAMP_ENTER " in line and b" cycle=1 " in line:
                assert room.name.encode() in line and camp is None
                camp=int(re.search(rb"counter_ns=(\d+)",line)[1])
            for event in (b"PERF_OBJECTS",b"NATURAL_POP"):
                if b" event="+event+b" " in line:
                    controls[event.decode()].append(int(re.search(rb"counter_ns=(\d+)",line)[1]))
    assert camp is not None
    candidates=[]
    for tid,times in ticks.items():
        cold=[t for t in times if t*1_000_000_000//hz<camp]
        if len(cold)<4:
            continue
        z=sum(cmath.exp(2j*math.pi*((t%hz)/hz)) for t in cold)/len(cold)
        if abs(z)>.90:
            candidates.append((len(cold),tid,abs(z),(cmath.phase(z)/(2*math.pi))%1))
    if candidate_tid is None and len(candidates)!=1:
        return dict(room=room.name,pid=owner["pid"],cold_end_ns=camp,tid=None,size_B=98304,
                    cold_count=None,warm_count=None,warm_within_40ms=None,
                    source_streams_have_page_history=(room/"P1暖局提交来源.json").is_file(),
                    strict_warm_pages=[],actual_same_page_named_expansions=[],engine_mark_controls={},
                    reason="The predeclared cold phase rule did not identify a unique worker. Each candidate is listed separately.",
                    candidate_details=[measure(room,tid) for _,tid,_,_ in candidates])
    selected=[r for r in candidates if candidate_tid is None or r[1]==candidate_tid]
    assert len(selected)==1
    cold_count,tid,concentration,phase=selected[0]
    warm=[t for t in ticks[tid] if t*1_000_000_000//hz>=camp]
    observations=[dict(qpc=t,residual_ms=round((((t%hz)/hz-phase+.5)%1-.5)*1000,4)) for t in warm]
    original=read(room/"P1暖局提交来源.json") if (room/"P1暖局提交来源.json").is_file() else None
    stable=Counter()
    if original:
        assert original["full_camp_series_and_loss_free"] and original["pid"]==owner["pid"]
        for tr in original["transitions"]:
            if tr["camps"][0] not in (1,2) or tr["following_camp"] is None:
                continue
            for r in tr["rows"]:
                if (r["capacity_B"]==16580608 and r["status"]=="last_observed_commit" and
                        r["following_checkpoint"]=="same_position_without_observed_reversal" and r["tid"]==tid and
                        r["primary_vm_request_extent_B"]==98304 and r["commit_qpc"] in warm):
                    stable[r["commit_qpc"],r["context"]["phase"]]+=r["bytes"]
    named=[]
    source=room/"暖首领P1堆扩展与跨营页.json"
    if source.is_file():
        d=read(source)
        assert d["run"]==room.name and d["pid"]==owner["pid"] and d["final_va_receipt_verified"]
        for op in d["real_heap_events"]:
            if op["tid"]!=tid or op["op"]!=37 or op["size_B"]!=98304:
                continue
            assert op["coverage"]=="exact" and op["in_complete_scan_window"] and op["source"]=="IntegratedSerializer / boost binary_oarchive"
            candidates=[r for r in op["same_tid_VA_commits_within_50ms"] if r["flags"]==4096 and r["overlap_B"]==98304]
            assert len(candidates)==1
            va=candidates[0]
            qpc=round(va["qpc_s"]*hz)
            assert qpc in warm and op["same_positions_at_camp_B"]==98304 and op["added_at_post_B"]==98304
            named.append(dict(commit_qpc=qpc,expand_qpc=op["qpc"],same_pages_B=va["overlap_B"],
                              same_positions_at_camp_B=op["same_positions_at_camp_B"],dt_from_expand_ms=va["dt_from_expand_ms"],
                              source=op["source"]))
    overlap={}
    for k,marks in controls.items():
        marks.sort()
        offsets=[]
        for t in ticks[tid]:
            n=t*1_000_000_000//hz
            i=bisect_left(marks,n)
            if 0<i<len(marks):
                offsets.append(min(n-marks[i-1],marks[i]-n))
        overlap[k]=dict(comparable_events=len(offsets),within_20ms=sum(v<=20_000_000 for v in offsets))
    return dict(room=room.name,pid=owner["pid"],cold_end_ns=camp,tid=tid,size_B=98304,
                cold_count=cold_count,cold_phase_seconds=phase,cold_phase_concentration=concentration,
                warm_count=len(warm),warm_within_40ms=sum(abs(r["residual_ms"])<=40 for r in observations),
                warm_phase_residuals=observations,source_streams_have_page_history=bool(original),
                strict_warm_pages=[dict(commit_qpc=k[0],stage=k[1],bytes=v) for k,v in sorted(stable.items())],
                actual_same_page_named_expansions=named,engine_mark_controls=overlap)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    result=measure(args.room)
    args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(result["tid"],result["cold_count"],result["warm_count"],result["warm_within_40ms"],
          len(result["actual_same_page_named_expansions"]),sum(r["bytes"] for r in result["strict_warm_pages"]))

"""Check matching on known synthetic edge cases and genuine C-room P1 VA timestamps and page offsets."""
from collections import Counter
import csv
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from party_camp_source import PAGE,select_source,continued_masks,bits_for

HERE=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))


def cases():
    b=65536;s=16580608
    prev=dict(start=0,end=10,sizes={b:s})
    cur=dict(start=90,end=100,pages={(s,b):7})
    nxt=dict(start=190,end=200,pages={(s,b):7})
    allocate=lambda q,t,n=PAGE:(q,t,98,b,n,0x1000)
    release=lambda q:(q,8,99,b,0,0x8000)
    reject=lambda events,quality=True:select_source(prev,cur,b,s,1,events,quality)[0][1]
    tests={
        "last_only":reject([allocate(23,5),allocate(60,6)])=="last_observed_commit" and
            select_source(prev,cur,b,s,1,[allocate(23,5),allocate(60,6)],True)[0][2][1]==6,
        "boundary":reject([allocate(5,5),allocate(60,6)])=="scan_boundary_activity",
        "release_zero":reject([allocate(23,5),release(60)])=="reservation_released_or_reused",
        "reuse":reject([release(23),(31,9,98,b,s,0x2000),allocate(60,6)])=="reservation_released_or_reused",
        "decommit_after_commit":reject([allocate(23,5),(61,5,99,b,PAGE,0x4000)])=="last_event_decommit_conflicts_with_endpoint",
        "equal_qpc_tie":reject([allocate(60,5),allocate(60,6)])=="same_clock_tick_multiple_operations",
        "loss":reject([allocate(60,5)],False)=="trace_quality_incomplete",
        "missing":reject([])=="no_observed_commit",
        "same_address_next_camp_released":any(x==1 and k=="same_position_with_intervening_release_or_change" for x,k in
            continued_masks(cur,nxt,b,s,1,[release(130)],True)),
        "next_camp_later_commit":any(x==1 and k=="same_position_later_commit_without_observed_release" for x,k in
            continued_masks(cur,nxt,b,s,1,[allocate(130,5)],True))}
    if not all(tests.values()):raise ValueError(tests)
    return tests


def historical():
    rid="5707854b1277437ea52c8f065cac29ec"
    room=HERE.parents[1]/"T15_四人连续长压_20261202"/rid
    perf=room/"performance";size=16580608
    qfreq=read(perf/"party-soak-vm/receipt.json")["frequency_hz"]
    stages=[read(perf/f"party-boss-pages-{s}.json") for s in ("before","after")]
    tags=sorted(set().union(*(x["private_allocations"] for x in stages)))
    fake={tag:(i+1)*0x10000000 for i,tag in enumerate(tags)}
    slots={}
    shots=[]
    for x in stages:
        if x["run"]!=rid or x["pid"]!=159560:raise ValueError("Wrong calibration PID")
        for key,(tag,off) in x["capacity_blocks"].items():
            if key in slots and slots[key]!=(tag,off):raise ValueError("Ambiguous historical block")
            slots[key]=tag,off
        shots.append(dict(start=round(x["scan_start_qpc_s"]*qfreq),end=round(x["scan_end_qpc_s"]*qfreq),
            sizes={fake[k]:sum(v.values()) for k,v in x["private_allocations"].items()},
            pages={(size,fake[k]):bits_for((a//PAGE,n//PAGE) for a,n in spans) for k,spans in x["private_commit_ranges"].items()}))
    prev,cur=shots
    events=[]
    for row in csv.DictReader((perf/"party-boss-va.csv").open(encoding="utf-8",newline="")):
        if int(row["pid"])!=159560:raise ValueError("Mixed historical VM events")
        first,last=slots.get(row["first_block_token"]),slots.get(row["last_block_token"])
        if not first or not last or first[0]!=last[0]:continue
        extent=int(row["size_B"]);off=int(row["start_in_block_B"])
        if last[1]-first[1]!=(off+max(1,extent)-1)//65536*65536:raise ValueError("Offset signature mismatch")
        q=int(row["qpc_ticks"])
        if prev["start"]<=q<=cur["end"]:
            events.append((q,int(row["tid"]),int(row["op"]),fake[first[0]]+first[1]+off,extent,int(row["flags"])))
    results=Counter()
    for (size,b),mask in cur["pages"].items():
        born=mask&~prev["pages"].get((size,b),0)
        for bits,kind,e in select_source(prev,cur,b,size,born,events,True):
            results[kind]+=bits.bit_count()*PAGE
    expected={"last_observed_commit":1585152,"scan_boundary_activity":557056}
    if results!=expected:raise ValueError(dict(results))
    return dict(run=rid,pid=159560,page_group_B=size,result_B=results,real_va_rows_with_two_matching_endpoints=len(events),
        scope="Replays original P1 QPC, TID, flags and relative byte extent of VA records whose two anonymized "
              "endpoints map into a measured 15.8125 MiB reservation. Temporary synthetic bases are used for arithmetic only.")


if __name__=="__main__":
    doc=dict(semantic_edges=cases(),historical_p1=historical())
    (HERE/"历史P1真实页和事件回放.json").write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding="utf-8")

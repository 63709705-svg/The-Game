"""Place a recurring retained-page commit signature against P1 rebuild, audio, first click, and natural controls."""
import argparse
from bisect import bisect_left
from collections import Counter,defaultdict
import csv
import json
from pathlib import Path
import re
import runpy


def read(path):return json.loads(path.read_text(encoding="utf-8-sig"))


def analyze(room):
    report=read(room/"P1暖局提交来源.json")
    perf=room/"performance"
    owner=read(perf/"seat_processes.json")["seats"]["1"];hz=read(perf/"party-soak-vm/receipt.json")["frequency_hz"]
    log=room/owner["log"]
    _,menus,_,_=runpy.run_path(str(Path(__file__).with_name("复核P1跨营提交来源.py")))["marks"](log,room.name)
    meta=defaultdict(dict);audio=[];texts=[]
    with log.open("rb") as f:
        for line in f:
            if not any(k in line for k in (b" event=NATURAL_CARD_TRACE ",b" event=CHOICE_OFFER ",b" event=FEEDBACK_AUDIO ",b" event=PARTY_WARM_CALLS batch=")):continue
            d={k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",line)}
            assert d["run"]==room.name and d["client"]=="1"
            if d["event"]=="PARTY_WARM_CALLS":
                for v in d["spans"].split(";"):
                    k,a,b=v.split(",")
                    if k=="audio_play":audio.append((int(a),int(b)))
                    if k=="ui_text":texts.append((int(a),int(b)))
                continue
            if d["event"]=="CHOICE_OFFER":
                if d["player"]=="1":meta[d["batch"]]["offer"]=d["options"].split(",")
                continue
            batch=d.get("batch")
            if not batch:
                match=re.search(r"/(r\d+\.level\d+)/",d.get("token",""))
                batch=match[1] if match else None
            if not batch:continue
            if d["event"]=="NATURAL_CARD_TRACE" and d["action"] in ("rebuild_begin","rebuild_end","request_begin"):
                meta[batch].setdefault(d["action"],int(d["counter_ns"]))
            if d["event"]=="FEEDBACK_AUDIO" and d.get("kind")=="choice_open":meta[batch]["native_open_sound"]=d["sound"]
    rows=[]
    for tr in report["transitions"]:
        for r in tr["rows"]:
            if r["capacity_B"]==16580608 and r["status"]=="last_observed_commit" and tr["camps"][0]>=1:
                rows.append((tr,r))
    counts=Counter()
    for tr,r in rows:
        if tr["following_camp"] is not None and r["context"]["phase"]=="selection":
            counts[r["tid"],r["primary_vm_request_extent_B"]]+=r["bytes"]
    (tid,extent),_=counts.most_common(1)[0]
    retained=Counter()
    for tr,r in rows:
        if r["tid"]==tid:retained[r["commit_qpc"],r["primary_vm_request_extent_B"]]+=r["bytes"]
    qrows=[]
    all_containing=Counter()
    with (perf/"party-soak-vm/vm.csv").open(encoding="utf-8",newline="") as f:
        for r in csv.DictReader(f):
            if int(r["pid"])!=owner["pid"] or int(r["op"])!=98 or not int(r["flags"])&4096:continue
            n=int(r["size_B"]);t=int(r["tid"]);q=int(r["qpc_ticks"]);ns=q*1000000000//hz
            if t==tid and n in (extent,extent+4096):
                qrows.append((ns,q,n))
                all_containing[n]+=1
    frames=defaultdict(list)
    path=room/"DXGI/dxgi_frames.csv"
    if not path.exists():path=perf/"dxgi_fallback/dxgi_frames.csv"
    with path.open(encoding="utf-8-sig",newline="") as f:
        for x in csv.DictReader(f):
            if int(x["ProcessId"])==owner["pid"]:frames[x["SwapChainAddress"]].append(int(x["QpcTime"])*1000000000//hz)
    frame_times=sorted(max(frames.values(),key=len))
    windows=[]
    for a,b,batch,participates in menus:
        if not participates or not re.fullmatch(r"r[234]\.level\d+",batch):continue
        m=meta[batch]
        if not all(k in m for k in ("rebuild_begin","rebuild_end","request_begin")):continue
        inside=[(u,v) for u,v in audio if m["rebuild_begin"]<=u<=v<=m["rebuild_end"]]
        eligible_text=[(u,v) for u,v in texts if m["rebuild_begin"]<=u<=v<=m["rebuild_end"]]
        first=bisect_left(frame_times,m["rebuild_end"])
        events=[]
        for ns,q,n in qrows:
            if a<=ns<b:
                events.append(dict(extent_B=n,retained_at_end_of_this_round_B=retained[q,n],
                    offset_from_open_ms=(ns-a)/1e6,offset_from_rebuild_end_ms=(ns-m["rebuild_end"])/1e6,
                    ms_before_first_request=(m["request_begin"]-ns)/1e6,
                    ms_after_first_primary_present_following_rebuild=(ns-frame_times[first])/1e6 if first<len(frame_times) else None,
                    ms_after_last_ui_text_during_rebuild=(ns-max(v for u,v in eligible_text))/1e6 if eligible_text else None,
                    nearest_prior_ui_text_return_ms=min((ns-v for u,v in texts if v<=ns),default=0)/1e6,
                    offset_from_single_rebuild_audio_return_ms=(ns-inside[0][1])/1e6 if len(inside)==1 else None))
        windows.append(dict(batch=batch,offer=m.get("offer"),opening_sound=m.get("native_open_sound"),
            timed_audio_calls_inside_rebuild=len(inside),ui_text_calls_in_rebuild=len(eligible_text),
            ms_open_to_rebuild_end=(m["rebuild_end"]-a)/1e6,
            ms_open_to_first_click=(m["request_begin"]-a)/1e6,matched_source_thread_requests=events))
    assert [w for w in windows if w["matched_source_thread_requests"]]
    return dict(room=room.name,seat=1,pid=owner["pid"],source_tid=tid,source_extent_B=extent,
        identified_by="The P1 TID and whole request extent contributing most 15.8125 MiB bytes strictly attributed during local selection in the first two warm transitions.",
        all_same_tid_requests_in_room_by_size=all_containing,windows=windows)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("room",type=Path)
    args=ap.parse_args()
    doc=analyze(args.room)
    (args.room/"晚等级开牌线程与同局对照.json").write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding="utf-8")

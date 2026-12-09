"""Check the preassigned warm sound crossover, native play receipts, cold-selected VM TID, and committed page outcomes."""
import argparse
from collections import Counter,defaultdict
import csv
import json
from pathlib import Path
import re


SIZES=(520*1024,524*1024)
TOKEN=re.compile(r"^(\d+)/r\1\.level(\d+)/r\1\.p1\.q\d+$")
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))


def measure(room,live=False):
    perf=room/"performance"
    m=read(perf/"seat_processes.json")
    launch=read(room/"supervised_gameplay_launch.json")
    assert launch["run"]==room.name==m["run"] and "lua_mifa_party_warm_audio_cross@yes" in launch["gameplay_options"]
    all_info={}
    project_audio=[]
    last_batched_sdk_ns=0
    for seat,owner in m["seats"].items():
        tokens=defaultdict(lambda:dict(markers=defaultdict(list),sound=[],crossover=[]))
        with (room/owner["log"]).open("rb") as f:
            for line in f:
                if not any(k in line for k in (b" event=NATURAL_CHOICE_AUDIO ",b" event=NATURAL_CARD_TRACE ",
                        b" event=FEEDBACK_AUDIO ",b" event=PARTY_WARM_CALLS batch=")):continue
                d={k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",line)}
                assert d["run"]==room.name and d["client"]==seat
                if d["event"]=="PARTY_WARM_CALLS" and seat=="1":
                    for word in d["spans"].split(";"):
                        k,a,b=word.split(",")
                        last_batched_sdk_ns=max(last_batched_sdk_ns,int(b))
                        if k=="audio_play":project_audio.append((int(a),int(b)))
                    continue
                token=d.get("token")
                if not token:continue
                if d["event"]=="NATURAL_CARD_TRACE" and d["action"] in ("rebuild_begin","rebuild_end","request_begin"):
                    tokens[token]["markers"][d["action"]].append(int(d["counter_ns"]))
                elif d["event"]=="FEEDBACK_AUDIO" and d.get("kind")=="choice_open":
                    tokens[token]["sound"].append(d)
                elif d["event"]=="NATURAL_CHOICE_AUDIO":
                    tokens[token]["crossover"].append(d)
        all_info[seat]=tokens
    # Identify this room's signature thread from the unmodified first local expedition only.
    p1=m["seats"]["1"]
    clock_receipt=perf/"party-soak-vm/receipt.json"
    if live and not clock_receipt.exists():clock_receipt=perf/"party-soak-vm/armed.json"
    hz=read(clock_receipt)["frequency_hz"]
    native=[]
    with (perf/"party-soak-vm/vm.csv").open(encoding="utf-8",newline="") as f:
        for row in csv.DictReader(f):
            if row.get("flags") and row["seat"]=="1" and int(row["op"])==98 and int(row["flags"])&4096 and int(row["size_B"]) in SIZES:
                assert int(row["pid"])==p1["pid"]
                q=int(row["qpc_ticks"])
                native.append((q*1000000000//hz,q,int(row["tid"]),int(row["size_B"])))
    cold=Counter()
    for token,r in all_info["1"].items():
        if not token.startswith("1/") or not r["markers"]["rebuild_begin"]:continue
        a=r["markers"]["rebuild_begin"][0]
        cold.update(tid for ns,q,tid,size in native if a<=ns<=a+80000000)
    dominant=[tid for tid,n in cold.items() if n==max(cold.values())]
    selected=dominant[0] if len(dominant)==1 else None
    # Unresolved or tied cold identities are saved explicitly. The warm observations cannot select the TID.
    source=perf/"party-camp-source";final=source/"matched.json"
    if live and not final.exists():
        pages=dict(pid=p1["pid"],run=room.name,checked_vm_stream=None,transitions=[],
            camps=sorted(int(f.stem.removeprefix("camp")) for f in source.glob("camp*.json")))
    else:pages=read(final)
    assert pages["pid"]==p1["pid"] and pages["run"]==room.name
    spans=defaultdict(Counter)
    for tr in pages["transitions"]:
        for r in tr["rows"]:
            if r["status"]=="last_observed_commit" and r["capacity_B"]==16580608:
                spans[r["commit_qpc"],r["tid"]][r["following_checkpoint"]]+=r["bytes"]
    errors=[];cases=[];unchanged=Counter()
    for seat,tokens in all_info.items():
        for token,r in tokens.items():
            marks=r["markers"]
            match=TOKEN.fullmatch(token)
            eligible=seat=="1" and match and int(match[1])>=2 and int(match[2])>=16
            if not marks.get("rebuild_begin"):
                if r["crossover"] or r["sound"]:errors.append(dict(token=token,seat=seat,issue="opening sound without observed rebuild"))
                continue
            if live and not marks.get("request_begin"):continue
            if len(r["sound"])!=1 or not marks.get("request_begin") or not marks.get("rebuild_end"):
                errors.append(dict(token=token,seat=seat,issue="missing or duplicate opening feedback, rebuild, or click"))
                continue
            cue=r["sound"][0]
            if not eligible:
                if r["crossover"] or cue["sound"]!="134299899" or cue["native"]!="1" or cue["path"]!="2d":
                    errors.append(dict(token=token,seat=seat,issue="unassigned menu changed audio path"))
                unchanged[seat]+=1
                continue
            cycle,level=map(int,match.groups())
            arm="delayed" if (cycle+level)%2==0 else "normal"
            events=r["crossover"]
            if [e["stage"] for e in events]!=["eligible","native_begin","native_end"]:
                errors.append(dict(token=token,seat=seat,issue="missing or duplicate native audio receipt"));continue
            intent,begin,end=events
            a,b=int(begin["counter_ns"]),int(end["counter_ns"])
            if live and b>last_batched_sdk_ns:continue
            due=int(intent["due_ns"]);rb=marks["rebuild_begin"][0];rebuild=marks["rebuild_end"][0];click=marks["request_begin"][0]
            in_sdk=[(s,t) for s,t in project_audio if a<=s<=t<=b]
            expected_delayed=arm=="delayed"
            valid=(all(e["arm"]==arm and e["sound"]=="134299899" and e["seat"]=="1" for e in events)
                and all(e["sequence"]==intent["sequence"] and int(e["due_ns"])==due for e in events)
                and cue["sound"]=="134299899"
                and intent["volume"]=="48" and int(intent["target_delay_ms"])==(250 if expected_delayed else 0)
                and end["native"]=="1" and end["path"]=="2d" and a<=b<=click and len(in_sdk)==1 and
                (a>=due and cue["native"]=="0" and cue["path"]=="study_deferred" if expected_delayed
                 else rb<=a<=b<=rebuild and cue["native"]=="1" and cue["path"]=="2d"))
            if not valid:errors.append(dict(token=token,seat=seat,issue="native issue, arm, timing, or SDK count mismatch"))
            records=[]
            for ns,q,tid,size in native:
                if not rb<=ns<click:continue
                dist=(ns-rebuild)/1e6;aud=(ns-b)/1e6
                near_card=0<=dist<=80;near_sound=0<=aud<=80
                label="both" if near_card and near_sound else ("rebuild" if near_card else ("audio" if near_sound else "neither"))
                records.append(dict(tid=tid,selected_by_cold=tid==selected,extent_B=size,native_qpc=q,after_rebuild_ms=dist,
                    after_actual_audio_return_ms=aud,ms_before_first_click=(click-ns)/1e6,near_anchor=label,
                    matching_15_8125_B_by_following_checkpoint=spans[q,tid]))
            cases.append(dict(token=token,cycle=cycle,level=level,arm=arm,sequence=int(intent["sequence"]),
                sound=cue["sound"],volume=int(intent["volume"]),eligibility_qpc_ns=int(intent["counter_ns"]),
                due_qpc_ns=due,actual_native_begin_ns=a,actual_native_end_ns=b,rebuild_begin_ns=rb,rebuild_end_ns=rebuild,
                first_request_ns=click,public_audio_spans_inside_issue=len(in_sdk),
                public_audio_intervals_ns=in_sdk,native_play_2d_ok=end["native"]=="1",
                rebuild_to_native_end_ms=(b-rebuild)/1e6,signature_requests=records))
    cases.sort(key=lambda r:(r["cycle"],r["level"]))
    if cases and not live and sorted(r["sequence"] for r in cases)!=list(range(1,len(cases)+1)):
        errors.append(dict(issue="scheduled sound sequence missed or repeated a menu"))
    counts=Counter(r["arm"] for r in cases); by_arm_event=defaultdict(Counter)
    for c in cases:
        for e in c["signature_requests"]:
            if e["selected_by_cold"]:by_arm_event[c["arm"]][e["near_anchor"]]+=1
    return dict(run=room.name,pid=p1["pid"],eligible_counts=counts,unassigned_ordinary_menus=unchanged,receipt_issues=errors,
        all_selected_menu_receipts_valid=not errors and bool(counts["normal"] and counts["delayed"]),cold_candidates=cold,
        source_tid_selected_before_warm_comparison=selected,selected_signature_counts_by_arm=by_arm_event,
        complete_VM=pages["checked_vm_stream"],camps=pages["camps"],cases=cases,
        interpretation="The 0–80 ms windows are relative to rebuild return and independently verified native audio return. "
            "Immediate windows overlap; delayed windows are the discriminating contrast. Endpoint page overlap cannot "
            "identify the object stored within a page or every allocation of an engine subsystem.")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("room",type=Path);ap.add_argument("output",type=Path)
    args=ap.parse_args();out=measure(args.room)
    args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    if not out["all_selected_menu_receipts_valid"]:raise SystemExit("Real audio receipts need review")

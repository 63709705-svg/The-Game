"""Reconcile already-recorded Windows errors and bounded game receipts by room, PID, clock, and seat."""
from collections import Counter,defaultdict
import csv
from datetime import datetime
import json
from pathlib import Path
import re


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def read_csv(path):
    with path.open(encoding="utf-8-sig",newline="") as file:
        yield from csv.DictReader(file)


def investigate(room):
    history=read(room/"Windows同类故障签名.json")
    source=read(room/"performance/party-camp-source/matched.json")
    vm=read(room/"performance/party-soak-vm/receipt.json")
    owners=read(room/"performance/seat_processes.json")["seats"]
    exits=read(room/"performance/seat_exits.json")["seats"]
    project=room.parents[2]
    for rec in history["records"]:
        bound=read(project/"maps/EntryMap/script/.log"/rec["room"]/"performance/seat_processes.json")["seats"][rec["seat"]]
        fields=rec["wer_application_session"].split("-")
        assert rec["pid"]==bound["pid"]==int(fields[0],16)
        assert rec["creation_filetime"]==bound["process_start_filetime"]==int.from_bytes(bytes.fromhex("".join(fields[3:])),"little")
    main_frames=defaultdict(lambda:defaultdict(list))
    frames=room/"DXGI/dxgi_frames.csv"
    if not frames.exists():frames=room/"performance/dxgi_fallback/dxgi_frames.csv"
    for row in read_csv(frames):
        main_frames[int(row["ProcessId"])][row["SwapChainAddress"]].append((int(row["QpcTime"])/vm["frequency_hz"],float(row["MsBetweenPresents"])))
    seat_reports={}
    for seat,owner in owners.items():
        counts=Counter()
        latest={}
        last_tick=None
        last_clock=None
        matched_spawn={}
        with (room/owner["log"]).open("rb") as log:
            for line in log:
                if b"[MIFA]" not in line:continue
                if b" event=PARTY_WARM_CALLS_BEGIN " in line:counts["sdk_begin"]+=1
                if b" event=PARTY_WARM_CALLS batch=" in line:
                    fields=dict(re.findall(rb"\b(\w+)=([^\s]+)",line))
                    counts["batches"]+=1;counts["call_intervals"]+=len(fields[b"spans"].split(b";"))
                if b" event=PICKUP_LABEL_NATIVE_SPAN " in line:counts["pickup_spans"]+=1
                if b" event=PARTY_CAMP_COLLECT_" in line:counts["final_collection_markers"]+=1
                if b" event=PARTY_SOAK_CAMP_ENTER " in line:counts["camp_enters"]+=1
                if b" round=2 " in line and b" tick=3670 " in line and (
                        b" event=ENEMY_CREATED " in line or b" event=EXPEDITION_SPAWN " in line):
                    words={k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",line)}
                    if words.get("target",words.get("actor"))=="258":
                        matched_spawn[words["event"]]={k:v for k,v in words.items() if k in
                            ("target","actor","attempt","reused","result","point","kind")}
                prefix=re.search(rb"^\[([^\]]+)\].*?client=(\d+) round=(\d+) mode=\w+ tick=(\d+) event=(\w+)",line)
                if prefix:
                    assert prefix[2].decode()==seat
                    last_tick=dict(wall_log=prefix[1].decode(),round=int(prefix[3]),tick=int(prefix[4]),event=prefix[5].decode())
                    stamp=re.search(rb"\bcounter_ns=(\d+)",line)
                    if stamp:last_clock=dict(**last_tick,qpc=int(stamp[1])/1e9)
                    if prefix[5] in (b"PICKUP_LABEL_CACHE",b"PARTY_SOAK_CAMP_ENTER",b"NATURAL_CARD_TRACE",b"ENEMY_SPAWN"):
                        latest[prefix[5].decode()]=last_tick
        process=list(read_csv(room/f"performance/P{seat}/process.csv"))
        assert all(int(p["pid"])==owner["pid"] for p in process)
        chain=max(main_frames[owner["pid"]].values(),key=len)
        last_frame=chain[-1][0]
        recent=[m for q,m in chain if q>=last_frame-5]
        assert exits[seat]["pid"]==owner["pid"] and exits[seat]["process_start_filetime"]==owner["process_start_filetime"]
        seat_reports[seat]=dict(pid=owner["pid"],pre_cleanup=exits[seat]["code_before_job_cleanup"],
            post_cleanup=exits[seat]["code_after_job_cleanup"],scope_markers=counts,last_lua_record=last_tick,latest=latest,
            last_lua_with_native_clock=last_clock,
            replicated_event_at_P4_last_tick=matched_spawn,
            last_process_sample_qpc=float(process[-1]["qpc_s"]),last_process_private_B=int(process[-1]["private_B"]),
            last_process_working_set_B=int(process[-1]["working_set_B"]),last_primary_present_qpc=last_frame,
            last_5s_frame_count=len(recent),last_5s_max_present_ms=max(recent),
            last_process_unix=float(process[-1]["unix_s"]))
    end=seat_reports["4"]["last_primary_present_qpc"]
    for seat,r in seat_reports.items():
        chain=max(main_frames[r["pid"]].values(),key=len)
        r["main_frames_after_P4_last"]=sum(q>end for q,m in chain)
    ref=seat_reports["4"]
    p4_last_local=datetime.fromtimestamp(ref["last_process_unix"]+end-ref["last_process_sample_qpc"]).astimezone()
    history["last_p4_present_estimated_local"]=p4_last_local.isoformat()
    return dict(room=room.name,history=history,seats=seat_reports,p1_source=dict(pid=source["pid"],
        completed_camps=source["camps"],source_rows=source["p1_rows"],loss_free=source["checked_vm_stream"],
        omitted_P1=source["after_exit_omitted_p1"],last_available_full_normal_camp=1),four_seat_vm=dict(
            rows=vm["rows"],after_exit_omitted=vm["after_exit_omitted"],events_lost=vm["events_lost"]))


if __name__=="__main__":
    import argparse
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("room",type=Path)
    args=ap.parse_args()
    doc=investigate(args.room)
    (args.room/"中止房进程与采集范围.json").write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding="utf-8")

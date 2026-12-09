"""Calibrate snapshots, interval matching, exit-tail treatment and SDK parsing in this process."""
import ctypes as ct
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"playtest_assets"))
sys.path.insert(0,str(HERE))
from party_camp_source import CampSource,PAGE
import party_soak_regions as regions


def check(tmp,overlap):
    room=tmp/("a"*32 if overlap else "b"*32)
    ref=room/"performance/party-soak-camp-regions"
    ref.mkdir(parents=True)
    pid=os.getpid()
    h=regions.open_process(0x0400,False,pid)
    try:owner=dict(pid=pid,process_start_filetime=regions.creation_filetime(h),log="p1.log")
    finally:regions.close_handle(h)
    src=CampSource(room,owner)
    k=ct.WinDLL("kernel32",use_last_error=True)
    alloc=k.VirtualAlloc;alloc.restype=ct.c_void_p;alloc.argtypes=(ct.c_void_p,ct.c_size_t,wt.DWORD,wt.DWORD)
    free=k.VirtualFree;free.restype=wt.BOOL;free.argtypes=(ct.c_void_p,ct.c_size_t,wt.DWORD)
    ptr=alloc(None,16580608,0x2000,4)
    if not ptr:raise ct.WinError(ct.get_last_error())
    other=alloc(None,33554432,0x2000,4)
    if not other:
        err=ct.get_last_error()
        free(ptr,0,0x8000)
        raise ct.WinError(err)
    released_other=False
    hz=1000000000
    def scan(n):
        t=time.perf_counter()
        _,sample=regions.snapshot(owner,{},t,n)
        (ref/f"P1_camp{n}.json").write_text(json.dumps(sample),encoding="utf-8")
        src.poll(hz)
    try:
        scan(0)
        if not alloc(ptr+7*PAGE,2*PAGE,0x1000,4):raise ct.WinError(ct.get_last_error())
        q=time.perf_counter_ns()
        src.event(q,100,98,ptr+7*PAGE,2*PAGE,0x1000)
        scan(1)
        if not free(ptr+8*PAGE,PAGE,0x4000):raise ct.WinError(ct.get_last_error())
        src.event(time.perf_counter_ns(),101,99,ptr+8*PAGE,PAGE,0x4000)
        if not alloc(ptr+8*PAGE,PAGE,0x1000,4):raise ct.WinError(ct.get_last_error())
        src.event(time.perf_counter_ns(),102,98,ptr+8*PAGE,PAGE,0x1000)
        if not alloc(ptr+11*PAGE,2*PAGE,0x1000,4):raise ct.WinError(ct.get_last_error())
        warm_q=time.perf_counter_ns()
        src.event(warm_q,103,98,ptr+11*PAGE,2*PAGE,0x1000)
        if not alloc(other+9*PAGE,PAGE,0x1000,4):raise ct.WinError(ct.get_last_error())
        q32=time.perf_counter_ns()
        src.event(q32,105,98,other+9*PAGE,PAGE,0x1000)
        scan(2)
        tag=src.tag(ptr)
        lines=[]
        for stage,action in (("idle","idle"),("odd","engine"),("even","idle"),("lua","lua")):
            lines.append(f"event=PARTY_CAMP_COLLECT_BEGIN stage={stage} counter_ns={time.perf_counter_ns()}")
            if stage=="odd":
                if not free(ptr+11*PAGE,PAGE,0x4000):raise ct.WinError(ct.get_last_error())
                gc_q=time.perf_counter_ns()
                src.event(gc_q,104,99,ptr+11*PAGE,PAGE,0x4000)
            if stage=="lua":
                if not free(other,0,0x8000):raise ct.WinError(ct.get_last_error())
                released_other=True
                gc32=time.perf_counter_ns()
                src.event(gc32,106,99,other,0,0x8000)
            lines.append(f"event=PARTY_CAMP_COLLECT_RETURN stage={stage} action={action} ok=1 counter_ns={time.perf_counter_ns()}")
            lines.append(f"event=PARTY_CAMP_COLLECT_SETTLED stage={stage} counter_ns={time.perf_counter_ns()}")
        (room/owner["log"]).write_text("".join(f"[MIFA] client=1 run={room.name} {s}\n" for s in lines),encoding="utf-8")
        src.omitted_after_exit(q if overlap else time.perf_counter_ns())
        receipt=dict(frequency_hz=hz,read_status=[0],errors=[],guard_exit=0,events_lost=0,
            realtime_buffers_lost=0,consumer_events_lost=0,rows={"1":7},after_exit_omitted={"1":1})
        src.finish(receipt)
        post=json.loads((src.folder/"final_gc.json").read_text(encoding="utf-8"))
        assert post["status"]=="closed" and post["checked_vm_stream"] and post["tail_omissions_from_final_scan_through_lua_settled"]==0
        warm_rows=[r for r in post["positions"] if r["reservation_tag"]==tag]
        assert sum(r["bytes"] for r in warm_rows)==2*PAGE
        action=next(r for r in warm_rows if r["first_observed_post_camp_action"]=="decommit")
        assert (action["source_qpc"],action["action_qpc"],action["action_tid"],action["stage"])==(warm_q,gc_q,104,"odd_engine_call")
        assert next(r for r in warm_rows if r["first_observed_post_camp_action"]=="no_observed_decommit_or_release")["bytes"]==PAGE
        release=next(r for r in post["positions"] if r["reservation_tag"]==src.tag(other))
        assert (release["source_qpc"],release["action_qpc"],release["bytes"],release["stage"],release["first_observed_post_camp_action"])==(
            q32,gc32,PAGE,"lua_lua_call","release_entire_reservation")
        doc=json.loads((src.folder/"matched.json").read_text(encoding="utf-8"))
        target=[r for r in doc["transitions"][0]["rows"] if r["reservation_tag"]==tag]
        assert sum(r["bytes"] for r in target)==8192 and all(r["status"]==
            ("trace_quality_incomplete" if overlap else "last_observed_commit") for r in target)
        if not overlap:
            assert all(r["tid"]==100 and r["commit_qpc"]==q for r in target)
            assert {r["following_checkpoint"] for r in target}=={"same_position_without_observed_reversal",
                "same_position_with_intervening_release_or_change"}
        assert doc["transitions"][0]["source_interval_tail_omissions"]==int(overlap)
        assert doc["transitions"][1]["source_interval_tail_omissions"]==0
        for p in src.folder.glob("*.json"):
            text=p.read_text(encoding="utf-8")
            assert all(str(v) not in text and hex(v) not in text for v in (ptr,other)) and src.salt.hex() not in text
        joined=full_analysis(room,src,owner,receipt,q,warm_q,gc_q,q32,gc32,tag,overlap)
        return dict(recorded_pages=2,source_qualification=target[0]["status"],
            first_interval_tail_omissions=doc["transitions"][0]["source_interval_tail_omissions"],
            second_interval_tail_omissions=0,no_raw_address_or_salt_in_receipts=True,
            post_trial_warm_pages=dict(engine_call_decommitted_B=PAGE,without_observed_decommit_B=PAGE,
                lua_call_released_reservation_capacity_B=33554432,warm_page_in_this_released_reservation_B=PAGE),
            offline_join=joined,
            fates={r["following_checkpoint"]:r["bytes"] for r in target})
    finally:
        if not released_other and not free(other,0,0x8000):raise ct.WinError(ct.get_last_error())
        if not free(ptr,0,0x8000):raise ct.WinError(ct.get_last_error())


def full_analysis(room,src,owner,receipt,q,warm_q,gc_q,q32,gc32,tag,overlap):
    perf=room/"performance"
    def write(path,record):
        path.write_text(json.dumps(record),encoding="utf-8")
    vm=perf/"party-soak-vm"
    vm.mkdir()
    write(vm/"receipt.json",dict(run=room.name,**receipt))
    write(perf/"seat_processes.json",dict(run=room.name,seats={"1":owner}))
    shots=[json.loads((src.folder/f"camp{i}.json").read_text(encoding="utf-8")) for i in range(3)]
    camps=[dict(enter_qpc=(s["start_qpc"]-1)/1e9,leave_qpc=(s["end_qpc"]+1)/1e9) for s in shots]
    rounds=[dict(cycle=i,battle_qpc=camps[i-1]["leave_qpc"],settle_qpc=camps[i]["enter_qpc"]) for i in (1,2)]
    write(perf/"party_soak.json",dict(room=room.name,cycles=2,seats={"1":dict(camps=camps,rounds=rounds)}))
    (vm/"vm.csv").write_text(f"seat,pid,qpc_ticks,tid,op,flags,size_B\n1,{owner['pid']},{q},100,98,4096,8192\n"
        f"1,{owner['pid']},{warm_q},103,98,4096,8192\n1,{owner['pid']},{gc_q},104,99,16384,4096\n"
        f"1,{owner['pid']},{q32},105,98,4096,4096\n1,{owner['pid']},{gc32},106,99,32768,0\n",encoding="utf-8")
    identity=perf/"choice-cpu";identity.mkdir()
    (identity/"thread-identities.csv").write_text("first_qpc,lookup_qpc,seat,pid,tid,thread_creation_filetime,description\n",
                                                   encoding="utf-8")
    messages=[f"event=PARTY_WARM_CALLS_BEGIN counter_ns={q-10}",
        f"event=PARTY_WARM_CALLS batch=1 spans=ui_text,{q-1},{q+1};audio_stop,{q+2},{q+5}",
        f"event=PICKUP_LABEL_NATIVE_SPAN action=create start_ns={q-1} end_ns={q+1}",
        f"event=PARTY_WARM_CALLS_END counter_ns={q+10} batches=1 calls=2"]
    (room/"p1.log").write_text("".join(f"[MIFA] client=1 round=2 {s} run={room.name}\n" for s in messages),encoding="utf-8")
    analyze=runpy.run_path(str(HERE/"复核P1跨营提交来源.py"))["analyze"]
    result=analyze(room)
    output=room/"P1暖局提交来源.json"
    write(output,result)
    final_report=runpy.run_path(str(HERE/"写P1暖局提交来源报告.py"))["report"](room,output)
    assert "odd_engine_call" in final_report and "末营 P1 回收动作" in final_report
    markers=result["final_camp_warm_positions"]["stages_ns"]
    terminal=dict(seats={"1":[dict(stage=s,start_qpc=a/1e9,return_qpc=b/1e9,settled_qpc=c/1e9)
                              for s,(a,b,c) in markers.items()]})
    note=runpy.run_path(str(HERE.parent/"跨营分析/写逐营页与SDK报告.py"))["source_crosscheck"](
        result,terminal,dict(room=room.name,seats={"1":owner}))
    assert "引擎调用内首次撤销" in note
    assert result["full_camp_series_and_loss_free"]== (not overlap)
    rows=[r for r in result["transitions"][0]["rows"] if r["reservation_tag"]==tag]
    if overlap:assert not any("context" in r for r in rows)
    else:
        for row in rows:
            assert row["context"]["phase"]=="field" and row["context"]["warm_sdk_window"]
            assert row["context"]["overlapping_project_call_intervals"]==["pickup_create","ui_text"]
            assert row["primary_vm_request_extent_B"]==2*PAGE
    return dict(matched_field_calls=([] if overlap else ["pickup_create","ui_text"]),batch_count_valid=True,
                source_intervals_valid=result["full_camp_series_and_loss_free"])


def spans(tmp):
    module=runpy.run_path(str(HERE/"复核P1跨营提交来源.py"))
    rid="a"*32;log=tmp/"test.log"
    messages=["event=PARTY_WARM_CALLS_BEGIN counter_ns=10 methods=9",
        "event=PARTY_WARM_CALLS batch=1 spans=ui_text,20,25;audio_stop,25,27;unit_create,40,65",
        "event=PICKUP_LABEL_NATIVE_SPAN action=create start_ns=40 end_ns=51",
        "event=PARTY_WARM_CALLS_END counter_ns=88 batches=1 calls=3"]
    log.write_text("".join(f"[MIFA] client=1 round=2 {s} run={rid}\n" for s in messages),encoding="utf-8")
    _,_,idx,receipt=module["marks"](log,rid)
    assert receipt["verified_batch_sequence"] and set(idx)=={"ui_text","audio_stop","unit_create","pickup_create"}
    return dict(methods=sorted(idx),batched_spans=3,pickup_label_spans=1,sequence_checked=True)


if __name__=="__main__":
    with TemporaryDirectory() as scratch:
        tmp=Path(scratch)
        doc=dict(own_process_only=True,events="QPC recorded by this test immediately after successful Windows "
            "VirtualAlloc/VirtualFree, to exercise the source pipeline without starting an additional ETW session.",
            after_final_camp=check(tmp,False),intersects_first_interval=check(tmp,True),sdk_parser=spans(tmp))
    (HERE/"自有进程两营与退出尾批回放.json").write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding="utf-8")

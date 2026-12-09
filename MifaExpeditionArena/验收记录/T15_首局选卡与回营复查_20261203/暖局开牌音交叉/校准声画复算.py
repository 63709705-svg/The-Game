"""Exercise disjoint real-QPC window logic, known cold thread selection, page join and duplicate detection."""
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory


HERE=Path(__file__).resolve().parent


def test(root,double=False):
    room=root/("a"*32 if double else "b"*32)
    perf=room/"performance";vm=perf/"party-soak-vm";source=perf/"party-camp-source"
    vm.mkdir(parents=True);source.mkdir()
    def write(p,d):p.write_text(json.dumps(d),encoding="utf-8")
    write(room/"supervised_gameplay_launch.json",dict(run=room.name,gameplay_options=["lua_mifa_party_warm_audio_cross@yes"]))
    write(perf/"seat_processes.json",dict(run=room.name,seats={str(s):dict(log=f"{s}.log",pid=s) for s in range(1,5)}))
    write(vm/"receipt.json",dict(frequency_hz=1000000000))
    for s in range(1,5):
        lines=[]
        def record(event,token,payload):
            lines.append(f"[MIFA] client={s} event={event} {payload} run={room.name} token={token}")
        for cycle,level in ((1,2),(2,17),(2,18)):
            t=(cycle*100+level)*1000000000;tk=f"{cycle}/r{cycle}.level{level}/r{cycle}.p{s}.q{level}"
            eligible=s==1 and cycle==2;delay=eligible and level==18;arm="delayed" if delay else "normal"
            record("NATURAL_CARD_TRACE",tk,f"action=rebuild_begin counter_ns={t}")
            a=t+(251000000 if delay else 500000);b=a+300000
            if eligible:
                detail=f"arm={arm} sequence={level-16} sound=134299899 seat=1 due_ns={a-1000} "
                record("NATURAL_CHOICE_AUDIO",tk,detail+f"counter_ns={t+100} stage=eligible volume=48 target_delay_ms={250 if delay else 0}")
                record("NATURAL_CHOICE_AUDIO",tk,detail+f"counter_ns={a} stage=native_begin")
                record("NATURAL_CHOICE_AUDIO",tk,detail+f"counter_ns={b} stage=native_end native=1 path=2d")
                if double and delay:record("NATURAL_CHOICE_AUDIO",tk,detail+f"counter_ns={b} stage=native_end native=1 path=2d")
                record("PARTY_WARM_CALLS",tk,f"batch=1 spans=audio_play,{a+100},{b-100}")
            record("FEEDBACK_AUDIO",tk,f"kind=choice_open sound=134299899 native={0 if delay else 1} path={'study_deferred' if delay else '2d'}")
            record("NATURAL_CARD_TRACE",tk,f"action=rebuild_end counter_ns={t+1000000}")
            record("NATURAL_CARD_TRACE",tk,f"action=request_begin counter_ns={t+600000000}")
        (room/f"{s}.log").write_text("\n".join(lines),encoding="utf-8")
    ticks=[102020000000,217020000000,218270000000]
    (vm/"vm.csv").write_text("seat,pid,tid,op,flags,size_B,qpc_ticks\n"+"\n".join(f"1,1,199,98,4096,532480,{q}" for q in ticks),encoding="utf-8")
    write(source/"matched.json",dict(run=room.name,pid=1,checked_vm_stream=True,camps=[0,1,2,3,4],transitions=[
        dict(rows=[dict(status="last_observed_commit",capacity_B=16580608,commit_qpc=q,tid=199,
            following_checkpoint="same_position_without_observed_reversal",bytes=532480) for q in ticks[1:]])]))
    result=runpy.run_path(str(HERE/"核对实际声画时序与留存页.py"))["measure"](room)
    assert result["source_tid_selected_before_warm_comparison"]==199
    assert result["all_selected_menu_receipts_valid"]==(not double)
    if not double:
        assert result["selected_signature_counts_by_arm"]["normal"]=={"both":1}
        assert result["selected_signature_counts_by_arm"]["delayed"]=={"audio":1}
        assert all(next(iter(c["signature_requests"]))["matching_15_8125_B_by_following_checkpoint"]==
            {"same_position_without_observed_reversal":532480} for c in result["cases"])
        report=runpy.run_path(str(HERE/"写实房开牌音结论.py"))["render"](result)
        assert "全部移到真实音效返回附近" in report
    return dict(cold_selected_tid=result["source_tid_selected_before_warm_comparison"],detected_issues=len(result["receipt_issues"]),
                selected_signature_counts_by_arm=result["selected_signature_counts_by_arm"])


if __name__=="__main__":
    with TemporaryDirectory() as scratch:
        good=test(Path(scratch));bad=test(Path(scratch),True)
    print(dict(distinct_delay=good,duplicate_native_end=bad))

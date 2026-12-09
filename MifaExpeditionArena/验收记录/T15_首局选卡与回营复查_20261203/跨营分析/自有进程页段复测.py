"""Exercise the camp sidecar with a reserved region in this Python process only."""
import argparse
import ctypes as ct
from ctypes import wintypes as wt
import hashlib
import json
import os
from pathlib import Path
import runpy
import secrets
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"playtest_assets"))
import party_soak_regions as collector


def test():
    offline=runpy.run_path(str(HERE/"核对连续营地匿名页.py"))
    owner={"pid":os.getpid()}
    handle=collector.open_process(0x0400,False,owner["pid"])
    if not handle:raise ct.WinError(ct.get_last_error())
    try:owner["process_start_filetime"]=collector.creation_filetime(handle)
    finally:collector.close_handle(handle)
    kernel=ct.WinDLL("kernel32",use_last_error=True)
    reserve=kernel.VirtualAlloc
    reserve.argtypes=(ct.c_void_p,ct.c_size_t,wt.DWORD,wt.DWORD)
    reserve.restype=ct.c_void_p
    free=kernel.VirtualFree
    free.argtypes=(ct.c_void_p,ct.c_size_t,wt.DWORD)
    free.restype=wt.BOOL
    key=secrets.token_bytes(32)
    base=reserve(None,collector.PAGE_CAPACITY,0x2000,4)
    if not base:raise ct.WinError(ct.get_last_error())
    second=reserve(None,collector.SECOND_CAPACITY,0x2000,4)
    if not second:
        err=ct.get_last_error()
        free(base,0,0x8000)
        raise ct.WinError(err)
    owner_material=owner["pid"].to_bytes(4,"little")+base.to_bytes(8,"little")
    tag=hashlib.blake2s(owner_material,key=key,digest_size=16).hexdigest()
    second_tag=hashlib.blake2s(owner["pid"].to_bytes(4,"little")+second.to_bytes(8,"little"),
                               key=key,digest_size=16).hexdigest()
    page=collector.CONFIG.page_size
    expected=([],[[1,3],[8,1]],[[1,1],[8,1]],[[1,3],[8,1]])
    observations=[]
    series,additional={},{}
    prior={}
    try:
        for cycle,runs in enumerate(expected):
            if cycle==1:
                if not reserve(base+page,3*page,0x1000,4) or not reserve(base+8*page,page,0x1000,4):
                    raise ct.WinError(ct.get_last_error())
                if not reserve(second+7000*page,2*page,0x1000,4):raise ct.WinError(ct.get_last_error())
            elif cycle==2:
                if not free(base+2*page,2*page,0x4000):raise ct.WinError(ct.get_last_error())
                if not free(second+7001*page,page,0x4000):raise ct.WinError(ct.get_last_error())
            elif cycle==3:
                if not reserve(base+2*page,2*page,0x1000,4):raise ct.WinError(ct.get_last_error())
                if not reserve(second+7001*page,page,0x1000,4):raise ct.WinError(ct.get_last_error())
            prior,row=collector.snapshot(owner,prior,0,cycle,key)
            group=row["target_capacity_pages"]
            actual=group["reservations"][tag]
            assert actual==runs
            all_masks=offline["unpack"](group["reservations"])
            total_B=sum(bits.bit_count() for bits in all_masks.values())*page
            assert total_B==row["by_reservation_size_B"][collector.PAGE_CAPACITY]["committed_B"]
            series[str(cycle)]={tag:all_masks[tag]}
            other=row["additional_capacity_pages"][str(collector.SECOND_CAPACITY)]["reservations"]
            other_runs=([[],[[7000,2]],[[7000,1]],[[7000,2]]])[cycle]
            assert other[second_tag]==other_runs and second_tag not in all_masks and tag not in other
            other_masks=offline["unpack"](other,capacity=collector.SECOND_CAPACITY)
            assert sum(v.bit_count()*page for v in other_masks.values())==row["by_reservation_size_B"][collector.SECOND_CAPACITY]["committed_B"]
            additional[str(cycle)]={second_tag:other_masks[second_tag]}
            observations.append(dict(cycle=cycle,relative_page_runs=actual,capacity_summary_reconciled=True,
                second_capacity_relative_page_runs=other_runs,
                scan_ms=round((row["finish_qpc_s"]-row["start_qpc_s"])*1000,3)))
        changed=collector.page_ranges(owner,secrets.token_bytes(32),{base:(collector.PAGE_CAPACITY,4*page)},{base:expected[-1]})
        different_seat=collector.page_ranges({"pid":owner["pid"]+1},key,{base:(collector.PAGE_CAPACITY,4*page)},{base:expected[-1]})
        assert tag not in changed["reservations"] and tag not in different_seat["reservations"]
        report=offline["compare"](series)
        assert report["page_history_B"]=={"0101":2*page,"0111":2*page}
        assert report["steps"][-1]["reappeared_after_absent_checkpoint_B"]==2*page
        assert report["steps"][-1]["reappeared_relative_page_runs"][tag]==[[2,2]]
        other_report=offline["compare"](additional,collector.SECOND_CAPACITY)
        assert other_report["page_history_B"]=={"0101":page,"0111":page}
        assert other_report["steps"][-1]["reappeared_relative_page_runs"][second_tag]==[[7001,1]]
        assert report["steps"][-1]["reappeared_while_capacity_tag_present_at_intervening_checkpoints_B"]==2*page
        address=base
        if not free(base,0,0x8000):raise ct.WinError(ct.get_last_error())
        base=None
        prior,snap=collector.snapshot(owner,prior,0,4,key)
        assert tag not in snap["target_capacity_pages"]["reservations"]
        base=reserve(address,collector.PAGE_CAPACITY,0x2000,4)
        if base!=address or not reserve(base+2*page,page,0x1000,4):raise ct.WinError(ct.get_last_error())
        prior,snap=collector.snapshot(owner,prior,0,5,key)
        returned=offline["unpack"](snap["target_capacity_pages"]["reservations"])[tag]
        assert returned==1<<2
        full=offline["compare"]({**series,"4":{},"5":{tag:returned}})
        assert full["steps"][-1]["reappeared_after_capacity_tag_was_absent_B"]==page
        assert full["steps"][-1]["reappeared_while_capacity_tag_present_at_intervening_checkpoints_B"]==0
        return dict(own_process_only=True,page_size_B=page,capacity_B=collector.PAGE_CAPACITY,
            same_address_different_room_and_pid_tags=True,observations=observations,
            known_page_history_B=report["page_history_B"],last_transition_reappeared_B=2*page,
            last_transition_reappeared_relative_runs=[[2,2]],second_capacity_B=collector.SECOND_CAPACITY,
            second_capacity_page_history_B=other_report["page_history_B"],second_capacity_reappeared_relative_runs=[[7001,1]],
            after_release_and_same_address_new_reservation_B=page,after_release_and_same_address_relative_runs=[[2,1]])
    finally:
        first_ok=not base or free(base,0,0x8000)
        if not free(second,0,0x8000) or not first_ok:raise ct.WinError(ct.get_last_error())


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    args.output.write_text(json.dumps(test(),ensure_ascii=False,indent=2),encoding="utf-8")

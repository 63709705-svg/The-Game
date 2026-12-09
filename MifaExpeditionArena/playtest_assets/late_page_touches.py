"""Collect newly resident pages and faulting instructions for the one supervised late-wave client."""
import argparse
from collections import Counter
import ctypes as ct
from ctypes import wintypes as wt
from functools import lru_cache
from hashlib import blake2s, sha256
import json
from pathlib import Path
import re
import time
import traceback

from heap_etl_report import module_resolver
from heap_trace_guard import modules
from memory_attribution import Region, virtual_query
from performance_memory import creation_filetime
from y3_test_job import api, checked, close_handle, kernel, open_process


class WsChange(ct.Structure):
    _fields_ = [(name, ct.c_size_t) for name in ("pc", "address", "tid", "flags")]


start_watch = api(kernel, "K32InitializeProcessForWsWatch", wt.BOOL, wt.HANDLE)
drain_watch = api(kernel, "K32GetWsChangesEx", wt.BOOL, wt.HANDLE, ct.POINTER(WsChange), ct.POINTER(wt.DWORD))
capacities = {1048576, 16580608, 33554432}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def wait_file(path, deadline):
    while not path.is_file():
        if time.perf_counter() >= deadline:
            raise TimeoutError(path.name)
        time.sleep(.05)
    return read(path)


def observe(root, room, out):
    perf = room / "performance"
    assert re.fullmatch(r"[0-9a-f]{32}", room.name) and room.parent.name == ".log"
    assert root in room.parents and room.parent.parent.name == "script"
    target = wait_file(perf / "target.json", time.perf_counter()+75)
    assert target["run"] == room.name and target["image"].lower() == "game_x64h.exe"
    settings = read(perf / "camp_options.json")
    assert settings["run"] == room.name and settings["players"] == 1 and settings["suite"] == "campmemory"
    assert settings["camp_regions"] and settings["game_camera"] and not settings["screenshots"]
    assert {"lua_mifa_comparison_seed@150628","lua_mifa_natural_heap_window@yes",
            "lua_mifa_run@"+room.name} <= set(settings["lua_options"])
    pid = target["pid"]
    # On this host a query-only handle can drain changes, but cannot initialize the
    # watch on a child process. Both rights are needed for the one owned game PID.
    handle = checked(open_process(0x400 | 0x200, False, pid))  # QUERY_INFORMATION | SET_INFORMATION
    try:
        assert creation_filetime(handle) == target["creation_filetime"]
        loaded = modules(pid)
        exe, = [row for row in loaded if row["name"].lower() == "game_x64h.exe"]
        image_path = Path(exe["path"])
        assert image_path.parent.name == "Win64" and image_path.parent.parent.name == "Binaries"
        engine_hash = sha256(image_path.read_bytes()).hexdigest()
        assert engine_hash == "e0ea7374ebf15da0c45bf7572b66b8b60f9c988035ed1a065a2e22b0f920d6ed"
        guard = wait_file(perf / "solo-heap-guard-ready.json", time.perf_counter()+560)
        assert guard["run"] == room.name and guard["session"].startswith("MifaHeap_"+room.name+"_")
        label = module_resolver(modules(pid))
        checked(start_watch(handle))
        # The existing supervisor supplies the independently measured region sizes. The added
        # working-set probe reads only OS page metadata, without reading target page contents.
        started = time.perf_counter()
        data = (WsChange * 32768)()
        totals = Counter()
        batches = []
        seed = bytes.fromhex(room.name)
        @lru_cache(maxsize=4096)
        def token(base):
            return blake2s(base.to_bytes(8, "little"), key=seed, digest_size=12).hexdigest()
        @lru_cache(maxsize=65536)
        def allocation(bucket):
            rec = Region()
            if virtual_query(handle, bucket, ct.byref(rec), ct.sizeof(rec)) != ct.sizeof(rec):
                return None
            return rec.allocation if rec.kind == 0x20000 else None
        previous_read = started
        longest_query = 0
        poll_delay = .045
        while time.perf_counter() - started < 24:
            before = time.perf_counter()
            size = wt.DWORD(ct.sizeof(data))
            if not drain_watch(handle, data, ct.byref(size)):
                error = ct.get_last_error()
                if error == 122 and len(data) < 262144:
                    data = (WsChange * (2*len(data)))()
                    totals["buffer_growths"] += 1
                    continue
                if error == 259:
                    totals["no_more_entries"] += 1
                    time.sleep(poll_delay)
                    continue
                raise ct.WinError(error)
            after = time.perf_counter()
            longest_query = max(longest_query, after-before)
            entries = Counter()
            for item in data:
                if not item.pc:
                    totals["lost_reported"] += item.address
                    if item.address:
                        poll_delay = .010
                    break
                totals["observed"] += 1
                base = allocation(item.address & ~65535)
                if not base or not 0 <= item.address-base < max(capacities):
                    continue
                pc = label(item.pc)
                if pc.startswith("unmapped:"):
                    pc = "unmapped"
                entries[token(base), (item.address-base)//4096, item.tid, pc] += 1
            else:
                raise ValueError("Working-set read returned no terminator")
            # Individual pages have no timestamp. Bracket each set by consecutive OS reads.
            batches.append((previous_read, after, entries))
            previous_read = before
            time.sleep(poll_delay)
        finished = time.perf_counter()
        snaps = [wait_file(perf / f"natural-regions-field_{s}.json", finished+10) for s in ("start","end")]
        selected = {}
        for snap in snaps:
            assert snap["pid"] == pid and snap["run"] == room.name
            for key, value in snap["private_allocations"].items():
                cap = value["committed_B"] + value["reserved_uncommitted_B"]
                if cap in capacities:
                    selected.setdefault(key,set()).add(cap)
        raw = [[a,b,[[t,p,i,pc,n] for (t,p,i,pc),n in entries.items() if t in selected]]
               for a,b,entries in batches]
        report = dict(run=room.name,pid=pid,creation_filetime=target["creation_filetime"],exe_sha256=engine_hash,
                      begin=started,end=finished,totals=dict(totals),initial_polling_sleep_s=.045,
                      final_polling_sleep_s=poll_delay,max_query_ms=longest_query*1000,
                      fields=["reservation_token","page_index","faulting_thread_id","faulting_instruction","records"],
                      batches=raw)
        out.write_text(json.dumps(report,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
        print(room.name,dict(totals),"selected",sum(len(r) for t,u,r in raw),flush=True)
    finally:
        close_handle(handle)


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("room",type=Path)
    cli.add_argument("output",type=Path)
    args=cli.parse_args()
    try:
        observe(Path(__file__).resolve().parents[2],args.room.resolve(strict=True),args.output)
    except Exception as error:
        args.output.with_suffix(".error.json").write_text(json.dumps(
            dict(stage="working_set_observer",error=type(error).__name__,details=str(error),trace=traceback.format_exc()),
            ensure_ascii=False,indent=2),encoding="utf-8")
        raise

"""Probe only the bound P1 process around the second expedition's warm boss."""
from contextlib import ExitStack
import json
from pathlib import Path
import re
import time
from types import SimpleNamespace
import ctypes as ct

from solo_heap_trace import BoundHeap, atomic_json
from performance_memory import creation_filetime
from y3_test_job import checked, close_handle, open_process
from party_boss_va import CAPACITY,GRANULARITY,token
from camp_region_sidecar import snapshot,SystemInfo,system_info


class PartyBossHeap:
    seat = 1
    round = 2

    def __init__(self, job, performance, exe):
        if performance.job is not job or performance.players != 4 or not performance.party_soak:
            raise ValueError("Warm-boss diagnostic requires a supervised four-seat soak")
        self.party, self.job, self.exe = performance, job, exe
        self.folder = performance.folder
        self.run = performance.run.name
        self.stack = ExitStack()
        self.heap = None
        self.done = set()
        self.target = self.folder/"party-boss-heap-target.json"

    def __enter__(self):
        if self.target.exists():
            raise FileExistsError(self.target)
        return self

    def bind(self):
        if self.heap or not self.party.map_file.is_file():
            return
        mapping = json.loads(self.party.map_file.read_text(encoding="utf-8"))
        owner = mapping["seats"][str(self.seat)]
        if (mapping["run"]!=self.run or len(self.party.seats)!=4 or self.party.seats[self.seat]!=owner
                or owner["image"].lower()!="game_x64h.exe" or not owner["log"].startswith("lua_player01_")):
            raise ValueError("P1 renderer does not match the supervisor's native log owner")
        known = self.party.traces[self.seat]
        # 0x0400 supplies VirtualQueryEx for region metadata. The handle has no VM-read/write access.
        h = checked(open_process(0x0400,False,owner["pid"]))
        self.stack.callback(close_handle,h)
        if (not self.job.owns_process(h) or not self.job.owns_process(known.handle)
                or known.pid!=owner["pid"] or creation_filetime(h)!=owner["process_start_filetime"]):
            raise ValueError("P1 is not a member of this live playtest job")
        selected = SimpleNamespace(root_pid=known.pid,root_process_handle=h,owns_process=self.job.owns_process)
        trace = SimpleNamespace(pid=known.pid,handle=h,folder=self.folder)
        observer = BoundHeap(selected,trace,self.exe,compressed=True,commit_stacks=True)
        observer.meta.update(selected="four-seat expedition 2, P1 only, warm boss tick 9600",
            stack_opcodes=[37,42],requested_window_s=15,seat=self.seat,suite="party_warm_boss",
            binding="native log owner, PID, full executable path, creation FILETIME and IsProcessInJob")
        self.heap = self.stack.enter_context(observer)
        atomic_json(self.target,dict(run=self.run,pid=known.pid,creation_filetime=owner["process_start_filetime"],
            log=owner["log"],seat=self.seat,round=self.round,stack_opcodes=[37,42]))

    def scan(self,name,qpc):
        if name in self.done:
            return
        self.heap.verify_target()
        cfg=SystemInfo()
        system_info(ct.byref(cfg))
        if cfg.page_size!=4096 or cfg.allocation_granularity!=GRANULARITY:
            raise ValueError("Unexpected Windows page geometry")
        key=bytes.fromhex(self.run)
        current={}
        def signed(base):
            value=token(key,base)
            current[value]=base
            return value
        state=snapshot(self.heap.job.root_process_handle,cfg,signed,committed_ranges_for=(CAPACITY,))
        blocks={}
        for label,data in state["private_allocations"].items():
            if sum(data.values())==CAPACITY:
                for offset in range(0,CAPACITY,GRANULARITY):
                    blocks[token(key,current[label]+offset)]=[label,offset]
        state.update(run=self.run,pid=self.heap.job.root_pid,creation_filetime=self.heap.meta["creation_filetime"],
            stage=name,native_qpc=qpc,allocation_granularity=GRANULARITY,status="sampled",capacity_blocks=blocks)
        atomic_json(self.folder/("party-boss-pages-"+name+".json"),state)
        self.done.add(name)

    def marker(self,line):
        if b" event=NATURAL_POP " not in line and b" event=PARTY_SOAK_CAMP_ENTER " not in line:
            return
        if not self.heap:
            self.bind()
        if not self.heap:
            return
        f=dict(re.findall(rb"\b(\w+)=([^\s]+)",line.split(b"[MIFA] ",1)[-1]))
        if f.get(b"run")!=self.run.encode() or f.get(b"client")!=b"1":
            return
        qpc=int(f[b"counter_ns"])/1e9
        if f[b"event"]==b"PARTY_SOAK_CAMP_ENTER":
            cycle=int(f[b"cycle"])
            if cycle==1:
                self.scan("camp_before_round2",qpc)
            elif cycle==2:
                self.scan("returned_camp",qpc)
            return
        tick=int(f[b"tick"])
        if self.heap.armed or int(f[b"round"])!=self.round or not 9560<=tick<9600:
            return
        self.heap.armed=True
        self.heap.meta.update(native_before_qpc_s=qpc,native_battle_tick=tick)
        self.heap.start()
        t=self.heap.meta["enabled_qpc_s"]
        atomic_json(self.folder/"party-boss-va-window.json",dict(run=self.run,pid=self.heap.job.root_pid,
            creation_filetime=self.heap.meta["creation_filetime"],start_qpc=t,end_qpc=t+16))
        self.scan("before",qpc)

    def poll(self):
        self.bind()
        if self.heap is None:
            return
        if self.heap.active and time.perf_counter()>=self.heap.meta["enabled_qpc_s"]+14.5:
            self.scan("after",time.perf_counter())
            self.heap.finish("fifteen_second_window")
        self.heap.poll()

    def __exit__(self,*exc):
        self.stack.__exit__(*exc)
        if not exc[0] and (not self.heap or self.done!={"camp_before_round2","before","after","returned_camp"}):
            raise RuntimeError("Warm boss heap probe missed a checkpoint: "+repr(sorted(self.done)))

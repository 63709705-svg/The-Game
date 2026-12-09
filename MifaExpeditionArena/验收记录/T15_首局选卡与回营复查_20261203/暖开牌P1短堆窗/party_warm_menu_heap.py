"""Isolated opt-in for a supervised four-client room, one P1 heap window, and the existing --boss-va address join."""
import time

from party_boss_heap import PartyBossHeap
from solo_heap_trace import atomic_json
from warm_menu_trigger import MenuTrigger


class PartyWarmMenuHeap(PartyBossHeap):
    round=MenuTrigger.round

    def __init__(self,job,performance,exe):
        super().__init__(job,performance,exe)
        self.target=self.folder/'party-menu-heap-target.json'
        self.trigger=MenuTrigger(self.run)

    def bind(self):
        previous=self.heap
        super().bind()
        if self.heap is not None and previous is None:
            self.heap.meta.update(selected='P1 only, expedition 3 before level 25',suite='party_warm_menu',
                requested_window_s=15,trigger_before_xp=self.trigger.lead_xp,delay_after_xp_s=self.trigger.delay_s)
            atomic_json(self.heap.file,self.heap.meta)

    def marker(self,line):
        self.trigger.observe(line)

    def poll(self):
        self.bind()
        if self.heap is None:
            return
        now=time.perf_counter()
        probe=self.trigger
        if not self.heap.armed and probe.due_s is not None and now>=probe.due_s and probe.rebuild_ns is None:
            self.heap.armed=True
            self.heap.meta.update(native_before_qpc_s=probe.marker_ns/1e9,native_battle_tick=probe.marker_tick)
            self.heap.start()
            t=self.heap.meta['enabled_qpc_s']
            # Existing VA consumer flushes in its existing format; accept only the bound P1.
            atomic_json(self.folder/'party-boss-va-window.json',dict(run=self.run,pid=self.heap.job.root_pid,
                creation_filetime=self.heap.meta['creation_filetime'],start_qpc=t,end_qpc=t+16))
        if self.heap.active and now>=self.heap.meta['enabled_qpc_s']+14.5:
            self.heap.finish('single_warm_choice_window')
        self.heap.poll()

    def __exit__(self,*exc):
        try:
            self.stack.__exit__(*exc)
        finally:
            p=self.trigger
            h=self.heap.meta if self.heap else {}
            atomic_json(self.folder/'party-warm-menu-coverage.json',dict(run=self.run,seat=1,round=p.round,level=p.level,
                marker_ns=p.marker_ns,trigger_tick=p.marker_tick,due_qpc_s=p.due_s,
                rebuild_ns=p.rebuild_ns,click_ns=p.click_ns,start_qpc_s=h.get('start_qpc_s'),
                enabled_qpc_s=h.get('enabled_qpc_s'),stop_qpc_s=h.get('stop_qpc_s'),status=h.get('status'),
                full_menu_inside_trace=bool(p.rebuild_ns and p.click_ns and h.get('enabled_qpc_s') is not None and
                    h.get('stop_requested_qpc_s') is not None and h['enabled_qpc_s']<=p.rebuild_ns/1e9<=p.click_ns/1e9<=h['stop_requested_qpc_s'])))


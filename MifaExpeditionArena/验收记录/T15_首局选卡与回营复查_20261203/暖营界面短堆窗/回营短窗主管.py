"""Run the project's four-seat supervisor with a P1 heap window at the third return to camp."""
from pathlib import Path
import re
import sys
import time

ASSETS = Path(__file__).resolve().parents[3] / 'playtest_assets'
sys.path.insert(0, str(ASSETS))
import party_boss_heap
import run_check
from solo_heap_trace import atomic_json


class ReturnToCampHeap(party_boss_heap.PartyBossHeap):
    round = 3

    def __init__(self, job, performance, exe):
        super().__init__(job, performance, exe)
        self.marks = {}

    def bind(self):
        fresh = self.heap is None
        super().bind()
        if fresh and self.heap:
            self.heap.meta.update(selected="P1 third return to camp, arm when settlement is confirmed",
                                  suite="party_return_to_camp", requested_window_s=5)
            atomic_json(self.heap.file, self.heap.meta)
            atomic_json(self.target, dict(run=self.run, seat=1, round=self.round,
                pid=self.heap.job.root_pid, creation_filetime=self.heap.meta['creation_filetime'],
                trigger='TRAINING_PHASE confirm', stack_opcodes=[37,42]))

    def marker(self, line):
        if b' event=NATURAL_MARK ' not in line and b' event=PARTY_SOAK_CAMP_ENTER ' not in line:
            return
        f = dict(re.findall(rb'\b(\w+)=([^\s]+)', line))
        if f.get(b'client') != b'1' or f.get(b'run') != self.run.encode():
            return
        if not self.heap:
            self.bind()
        if not self.heap:
            return
        qpc = int(f[b'counter_ns']) / 1e9
        if f[b'event'] == b'PARTY_SOAK_CAMP_ENTER':
            cycle = int(f[b'cycle'])
            if cycle == 2:
                self.scan('prior_camp', qpc)
            if cycle == 3:
                self.marks['camp_enter'] = qpc
            if cycle == 4:
                self.scan('following_camp', qpc)
            return
        if f.get(b'source_event') != b'TRAINING_PHASE':
            return
        rnd = int(f[b'round'])
        if rnd == self.round + 1 and f.get(b'phase') == b'prepare':
            self.marks['prepare'] = qpc
        if rnd != self.round or f.get(b'phase') != b'confirm' or self.heap.armed:
            return
        self.marks['confirm'] = qpc
        self.heap.armed = True
        self.heap.meta.update(native_before_qpc_s=qpc, native_battle_tick=int(f[b'tick']))
        self.heap.start()
        enabled = self.heap.meta['enabled_qpc_s']
        atomic_json(self.folder/'party-boss-va-window.json',dict(run=self.run,pid=self.heap.job.root_pid,
            creation_filetime=self.heap.meta['creation_filetime'],start_qpc=enabled,end_qpc=enabled+6))
        self.scan('before',qpc)

    def poll(self):
        self.bind()
        if self.heap is None:
            return
        if self.heap.active and time.perf_counter() >= self.heap.meta['enabled_qpc_s'] + 4:
            self.scan('after', time.perf_counter())
            self.heap.finish('third_return_window')
        self.heap.poll()

    def __exit__(self,*exc):
        self.stack.__exit__(*exc)
        atomic_json(self.folder/'return-heap-coverage.json', dict(run=self.run,seat=1,
            start_round=3, following_camp=4, markers=self.marks, scans=sorted(self.done)))
        if not exc[0] and self.done != {'prior_camp','before','after','following_camp'}:
            raise RuntimeError('Incomplete return-to-camp coverage: '+repr(sorted(self.done)))


if __name__ == '__main__':
    if not {'--party-soak','--party-boss-heap','--performance'} <= set(sys.argv):
        raise ValueError('Expected a supervised four-seat soak with targeted heap and VM sampling')
    party_boss_heap.PartyBossHeap = ReturnToCampHeap
    sys.exit(run_check.main())

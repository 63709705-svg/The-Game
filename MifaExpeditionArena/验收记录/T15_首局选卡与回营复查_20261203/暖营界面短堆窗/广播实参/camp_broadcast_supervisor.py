"""Pure supervisor-side observer for a single natural four-seat room. Only P1 heap tracing is enabled."""
from contextlib import ExitStack
import ctypes as ct
import json
from pathlib import Path
import re
import time

from overlap_performance import PartyTrace
from party_boss_heap import PartyBossHeap
from performance_memory import creation_filetime
from solo_heap_trace import atomic_json


class BoundParty(PartyTrace):
    def __init__(self, run, players, job, **options):
        if players!=4 or options['party_soak'] or not options['choice_wait']:
            raise ValueError('Expected the single ordinary four-seat natural expedition')
        self.run,self.players,self.job=run,players,job
        self.folder=run/'performance'
        self.folder.mkdir()
        self.seats,self.traces,self.before_cleanup={},{},{}
        self.map_file=self.folder/'seat_processes.json'
        self.next_bind=0
        # Reuse the native log -> process handle binder. All optional sidecars are off in this copy.
        self.trace_dxgi=self.graphics=self.choice_cpu_only=self.choice_wait=self.choice_stacks=self.ghost_outline_probe=False
        self.expose_windows=False

    def sample(self):
        if len(self.seats)<self.players and time.perf_counter()>=self.next_bind:
            self.bind()
            self.next_bind=time.perf_counter()+.5

    def stop_capture(self):
        deadline=time.perf_counter()+12
        self.before_cleanup=self.process_codes()
        while time.perf_counter()<deadline and 259 in self.before_cleanup.values():
            time.sleep(.1)
            self.before_cleanup=self.process_codes()


class FirstReturnHeap(PartyBossHeap):
    round=1

    def __init__(self, job, performance, exe):
        if type(performance) is not BoundParty or performance.job is not job or performance.players!=4:
            raise ValueError('Need this room and its four log owners')
        self.party,self.job,self.exe=performance,job,exe
        self.folder,self.run=performance.folder,performance.run.name
        self.stack,self.heap,self.done=ExitStack(),None,set()
        self.marks={}
        self.target=self.folder/'first-return-broadcast-target.json'

    def bind(self):
        fresh=self.heap is None
        super().bind()
        if fresh and self.heap:
            self.heap.meta.update(selected='P1 single-round settlement confirm through native account return and verdict',
                suite='party_broadcast_return',requested_window_s=4,hard_limit_s=6,stack_opcodes=[33,37])
            atomic_json(self.heap.file,self.heap.meta)
            atomic_json(self.target,dict(run=self.run,seat=1,round=1,pid=self.heap.job.root_pid,
                creation_filetime=self.heap.meta['creation_filetime'],log=self.party.seats[1]['log'],stack_opcodes=[33,37]))

    def marker(self,line):
        if not any(m in line for m in (b' event=NATURAL_MARK ',b' event=NATURAL_ACCOUNT ',b' event=BROADCAST_RETURN_SUM ')):
            return
        f=dict(re.findall(rb'\b(\w+)=([^\s]+)',line))
        if f.get(b'run')!=self.run.encode() or f.get(b'client')!=b'1':return
        name=f[b'event']
        if name==b'NATURAL_MARK' and f.get(b'source_event')==b'TRAINING_PHASE':
            phase=f[b'phase'].decode()
            if (int(f[b'round']),phase) in ((1,'confirm'),(1,'saving'),(1,'result'),(2,'prepare')):
                self.marks[phase]=int(f[b'counter_ns'])/1e9
                if phase=='confirm':
                    self.bind()
                    if not self.heap or self.heap.armed:raise ValueError('Missing bound P1 or repeated confirmation')
                    self.heap.armed=True
                    self.heap.meta.update(native_before_qpc_s=self.marks[phase],native_battle_tick=int(f[b'tick']))
                    self.heap.start()
        elif name==b'NATURAL_ACCOUNT':
            self.marks['returned_account']=int(f[b'counter_ns'])/1e9
        elif name==b'BROADCAST_RETURN_SUM':
            self.marks['native_end']=int(f[b'counter_ns'])/1e9
            if self.heap and self.heap.active:self.heap.finish('native_broadcast_batch_flushed')

    def poll(self):
        if not self.heap:self.bind()
        if self.heap:
            if self.heap.active and time.perf_counter()>=self.heap.meta['enabled_qpc_s']+6:
                self.heap.finish('six_second_limit')
            self.heap.poll()

    def __exit__(self,*exc):
        self.stack.__exit__(*exc)
        atomic_json(self.folder/'first-return-broadcast-coverage.json',dict(run=self.run,seat=1,markers=self.marks))
        if not exc[0] and not {'confirm','prepare','returned_account','native_end'}<=set(self.marks):
            raise RuntimeError('First-return native coverage incomplete: '+repr(self.marks))


def verify_round(folder,performance):
    raw=json.loads((performance/'seat_exits.json').read_text(encoding='utf8'))
    owners=json.loads((performance/'seat_processes.json').read_text(encoding='utf8'))
    receipts={}
    for seat in range(1,5):
        key=str(seat)
        assert raw['seats'][key]['code_before_job_cleanup']==raw['seats'][key]['code_after_job_cleanup']==0
        assert raw['seats'][key]['pid']==owners['seats'][key]['pid']
        result,account,ends,cases=[],[],[],[]
        with (folder/owners['seats'][key]['log']).open('rb') as stream:
            for line in stream:
                if not any(m in line for m in (b' event=NATURAL_END ',b' event=NATURAL_CASE ',b' event=NATURAL_RESULT ',b' event=NATURAL_ACCOUNT ')):continue
                f={k.decode():v.decode() for k,v in re.findall(rb'\b(\w+)=([^\s]+)',line)}
                assert f['run']==folder.name and f['client']==key
                {'NATURAL_END':ends,'NATURAL_CASE':cases,'NATURAL_RESULT':result,'NATURAL_ACCOUNT':account}[f['event']].append(f)
        assert len(ends)==len(result)==len(account)==1 and ends[0]['owners']=='4' and ends[0]['failures']=='0'
        assert int(ends[0]['cases'])==len(cases) and all(r['pass']=='1' for r in cases)
        assert len({r['name'] for r in cases})==len(cases) and {'prepare','result','return','account_readback'}<={r['name'] for r in cases}
        assert result[0]['seat']==account[0]['seat']==key and result[0]['match']==account[0]['match']==folder.name+'.r1'
        assert result[0]['balance']==account[0]['balance'] and result[0]['reward']==account[0]['reward']
        receipts[key]=dict(native_cases=[r['name'] for r in cases],result=result[0],returned_account=account[0])
    assert len({s['result']['outcome'] for s in receipts.values()})==1
    atomic_json(performance/'single-round-verified.json',dict(run=folder.name,seats=receipts,expected_players=4))

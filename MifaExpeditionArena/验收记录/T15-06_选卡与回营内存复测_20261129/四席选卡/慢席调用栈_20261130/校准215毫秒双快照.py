"""Interleave normal and sampled 215-ms waits in a small test child and check native stacks."""
import ctypes as C
import json
from pathlib import Path
import subprocess
import sys
import threading
import time

if '--child' in sys.argv:
    kernel=C.WinDLL('kernel32')
    from ctypes import wintypes as W
    kernel.CreateWaitableTimerExW.argtypes=[W.LPVOID,W.LPCWSTR,W.DWORD,W.DWORD]
    kernel.CreateWaitableTimerExW.restype=W.HANDLE
    kernel.SetWaitableTimer.argtypes=[W.HANDLE,C.POINTER(C.c_longlong),W.LONG,W.LPVOID,W.LPVOID,W.BOOL]
    kernel.WaitForSingleObject.argtypes=[W.HANDLE,W.DWORD]
    kernel.CloseHandle.argtypes=[W.HANDLE]
    timer=kernel.CreateWaitableTimerExW(None,None,2,0x1F0003)
    if not timer:raise C.WinError()
    print(json.dumps(dict(tid=kernel.GetCurrentThreadId())),flush=True)
    for line in sys.stdin:
        heartbeat=[];end=threading.Event()
        def watch():
            while not end.is_set():
                heartbeat.append(time.perf_counter());end.wait(.002)
        t=threading.Thread(target=watch);t.start()
        before=time.perf_counter()
        print(json.dumps(dict(begin=before)),flush=True)
        due=C.c_longlong(-2150000)
        if not kernel.SetWaitableTimer(timer,C.byref(due),0,None,None,False):raise C.WinError()
        if kernel.WaitForSingleObject(timer,1000)!=0:raise RuntimeError('Test timer failed')
        after=time.perf_counter();end.set();t.join()
        print(json.dumps(dict(begin=before,end=after,wait_ms=(after-before)*1000,
                              heartbeat_gap_ms=max((b-a)*1000 for a,b in zip(heartbeat,heartbeat[1:])))),flush=True)
    kernel.CloseHandle(timer)
    raise SystemExit

here=Path(__file__).resolve().parent
assets=next(p/'playtest_assets' for p in here.parents if (p/'header.project').exists())
sys.path.insert(0,str(assets))
from choice_stack_snapshot import acquire,close,modules,sym_cleanup,time_id
from choice_stack_fast import fast_capture,prepare
from choice_stack_observer import bound_thread_times
from mifa_choice_wct import open_proc

rows=[]
with subprocess.Popen([sys.executable,'-B',__file__,'--child'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as child:
    try:
        tid=json.loads(child.stdout.readline())['tid'];pid=child.pid
        query=open_proc(0x1000,False,pid)
        try:born=time_id(query)
        finally:close(query)
        handle=acquire(pid,born,Path(sys.executable).name,allow_va_clone=False)
        try:
            images=modules(pid);prepare(handle,images);thread_born=bound_thread_times({pid})[pid][tid][0]
            for i in range(10):
                child.stdin.write('start\n');child.stdin.flush()
                begin=json.loads(child.stdout.readline())['begin']
                trial=None
                if i%2:
                    time.sleep(max(0,begin+.14-time.perf_counter()))
                    trial=fast_capture(handle,pid,{tid:(thread_born,'known_wait')},images)
                row=json.loads(child.stdout.readline());row['sample']=trial;rows.append(row)
            sym_cleanup(handle)
        finally:close(handle)
    finally:child.stdin.close()
(here/'215毫秒双快照校准.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
for r in rows:
    sample=r['sample']
    if not sample:print('control',r['wait_ms'],r['heartbeat_gap_ms']);continue
    th=sample['threads'][0]
    print('sample',r['wait_ms'],r['heartbeat_gap_ms'],sample['capture_ms'],sample['second_capture_ms'],
          (r['end']-sample['second_capture_end_qpc'])*1000,th['stack_status'],len(th['frames']))
    assert sample['second_capture_end_qpc']<r['end']
    assert th['stack_status']=='verified_two_contexts_and_bytes'
    assert any('WaitForSingleObject' in f.get('nearest_symbol','') for f in th['frames'])

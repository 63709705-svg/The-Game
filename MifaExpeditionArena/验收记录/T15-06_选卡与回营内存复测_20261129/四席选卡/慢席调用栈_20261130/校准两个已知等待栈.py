"""Validate Windows native unwinds against two named waits in a child we launch."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import json
import subprocess
import sys
import threading
import time

def worker():
    lib=ctypes.WinDLL('kernel32',use_last_error=True)
    lib.CreateEventW.argtypes=[wintypes.LPVOID,wintypes.BOOL,wintypes.BOOL,wintypes.LPCWSTR]
    lib.CreateEventW.restype=wintypes.HANDLE
    lib.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
    lib.CloseHandle.argtypes=[wintypes.HANDLE]
    event=lib.CreateEventW(None,True,False,None)
    ids={}
    def wait_for_event():
        ids['event']=threading.get_native_id()
        lib.WaitForSingleObject(event,8000)
    other=threading.Thread(target=wait_for_event)
    other.start()
    while not ids:
        time.sleep(.001)
    print(json.dumps(dict(sleep=threading.get_native_id(),**ids)),flush=True)
    lib.Sleep(8000)
    other.join()
    lib.CloseHandle(event)

def calibrate():
    project=next(p for p in Path(__file__).resolve().parents if (p/'header.project').exists())
    sys.path.insert(0,str(project/'playtest_assets'))
    from choice_stack_snapshot import acquire,capture,close,modules
    from heap_trace_guard import process_filetime
    cmd=[sys.executable,'-B',str(Path(__file__).resolve()),'worker']
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,text=True) as proc:
        bindings=json.loads(proc.stdout.readline())
        selected={v:k for k,v in bindings.items()}
        handle=acquire(proc.pid,process_filetime(proc.pid),Path(sys.executable).name)
        try:
            images=modules(proc.pid)
            frames=[capture(handle,proc.pid,selected,images) for _ in range(3)]
        finally:
            close(handle)
    result=dict(pid=proc.pid,threads=bindings,observations=frames,exit_code=proc.returncode)
    (Path(__file__).parent/'已知等待栈校准.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    for sample in frames:
        for th in sample['threads']:
            names=[f.get('nearest_symbol','') for f in th['frames']]
            print(th['role'],len(names),names[:6],round(sample['capture_ms'],3))
            if th['role']=='event':
                assert any('WaitForSingleObject' in n for n in names)
            else:
                assert any('Sleep' in n or 'DelayExecution' in n for n in names)
            assert any(f.get('module','').lower().startswith('python') for f in th['frames'] if f.get('module'))

if __name__=='__main__':
    (worker if sys.argv[1:]==['worker'] else calibrate)()

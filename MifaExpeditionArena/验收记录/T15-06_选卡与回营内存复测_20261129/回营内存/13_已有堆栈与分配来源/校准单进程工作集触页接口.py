"""Exercise only a newly spawned helper's working-set telemetry, using separated, known test pages."""
import ctypes as ct
from ctypes import wintypes as wt
import json
from pathlib import Path
import subprocess
import sys

k=ct.WinDLL("kernel32",use_last_error=True)
k.OpenProcess.argtypes=[wt.DWORD,wt.BOOL,wt.DWORD];k.OpenProcess.restype=wt.HANDLE
k.K32InitializeProcessForWsWatch.argtypes=[wt.HANDLE]
k.CloseHandle.argtypes=[wt.HANDLE]
k.VirtualAlloc.argtypes=[ct.c_void_p,ct.c_size_t,wt.DWORD,wt.DWORD];k.VirtualAlloc.restype=ct.c_void_p
k.VirtualFree.argtypes=[ct.c_void_p,ct.c_size_t,wt.DWORD]

class Change(ct.Structure):
    _fields_=[(name,ct.c_size_t) for name in ("pc","address","tid","flags")]
k.K32GetWsChangesEx.argtypes=[wt.HANDLE,ct.POINTER(Change),ct.POINTER(wt.DWORD)]

def worker():
    base=k.VirtualAlloc(None,256*65536,0x3000,4)
    assert base
    print(json.dumps([base,k.GetCurrentThreadId()]),flush=True)
    for line in sys.stdin:
        if line.strip()=="stop":break
        start,count=map(int,line.split())
        for i in range(start,start+count):
            ct.memset(base+i*65536,0x47,64)
        print("touched",flush=True)
    assert k.VirtualFree(base,0,0x8000)

def drain(handle,buffer):
    size=wt.DWORD(ct.sizeof(buffer))
    if not k.K32GetWsChangesEx(handle,buffer,ct.byref(size)):
        error=ct.get_last_error()
        if error==259:return [],0
        raise ct.WinError(error)
    out=[]
    for x in buffer:
        if not x.pc:return out,x.address
        out.append((x.pc,x.address,x.tid))
    raise ValueError("No terminator")

def main():
    sizeof=ct.sizeof(Change);assert sizeof==32
    proc=subprocess.Popen([sys.executable,"-B",__file__,"child"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          text=True,creationflags=subprocess.CREATE_NO_WINDOW)
    handles=[];access=[];trials=[]
    try:
        base,thread=json.loads(proc.stdout.readline())
        for mask in (0x400,0x600):
            handle=k.OpenProcess(mask,False,proc.pid);assert handle;handles.append(handle)
            ct.set_last_error(0)
            initialized=bool(k.K32InitializeProcessForWsWatch(handle))
            access.append(dict(mask=hex(mask),initialized=initialized,error=ct.get_last_error() if not initialized else 0))
            if initialized:break
        assert any(a["initialized"] for a in access)
        buffer=(Change*8192)()
        drain(handle,buffer)
        for start,count in ((0,12),(30,40),(100,96)):
            print(start,count,file=proc.stdin,flush=True)
            assert proc.stdout.readline().strip()=="touched"
            rows,lost=drain(handle,buffer)
            touched=[(pc,(addr-base)//4096) for pc,addr,tid in rows if tid==thread and base<=addr<base+256*65536]
            expected={i*16 for i in range(start,start+count)}
            got={p for _,p in touched}
            trials.append(dict(requested_pages=count,seen_requested=len(got&expected),
                               distinct_instruction_count=len({pc for pc,p in touched if p in expected}),
                               unrelated_test_region_pages=len(got-expected),reported_lost=lost))
        print("stop",file=proc.stdin,flush=True)
        assert proc.wait(timeout=5)==0
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=5)
        for h in handles:k.CloseHandle(h)
    report=dict(scope="Owned ordinary child, creating and touching isolated test pages only.",
                spacing_B=65536,handle_tests=access,observations=trials)
    Path(__file__).with_name("工作集触页接口自有进程校准.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(access,trials)

if __name__=="__main__":
    if sys.argv[1:]==["child"]:worker()
    else:main()

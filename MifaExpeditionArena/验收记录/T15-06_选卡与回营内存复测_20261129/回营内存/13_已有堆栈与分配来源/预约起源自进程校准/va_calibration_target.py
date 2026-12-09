"""Self-owned, deterministic Windows reservation workload. Has no PID or executable argument."""
import ctypes as c
import json
import os
from pathlib import Path
import sys
import time
import traceback

here=Path.cwd()
if not here.name.startswith('mifa_va_self_') or os.environ.get('MIFA_VA_SELF')!=here.name:
    raise SystemExit('Expected the fixture working directory.')
def fixture_error(kind,exc,tb):
    (here/'fixture-error.txt').write_text(''.join(traceback.format_exception(kind,exc,tb)),encoding='utf8')
sys.excepthook=fixture_error
k=c.WinDLL('kernel32', use_last_error=True)
nt=c.WinDLL('ntdll')
ps=c.WinDLL('psapi')
ptr=c.c_void_p
size=c.c_size_t
u32=c.c_uint32
def native(lib,name,ret,*args):
    f=getattr(lib,name); f.restype=ret; f.argtypes=args; return f
alloc=native(k,'VirtualAlloc',ptr,ptr,size,u32,u32)
free=native(k,'VirtualFree',c.c_int,ptr,size,u32)
nt_alloc=native(nt,'NtAllocateVirtualMemory',c.c_long,ptr,c.POINTER(ptr),size,c.POINTER(size),u32,u32)
nt_free=native(nt,'NtFreeVirtualMemory',c.c_long,ptr,c.POINTER(ptr),c.POINTER(size),u32)
process=native(k,'GetCurrentProcess',ptr)()
enum=native(ps,'EnumProcessModules',c.c_int,ptr,c.POINTER(ptr),u32,c.POINTER(u32))
filename=native(k,'GetModuleFileNameW',u32,ptr,c.c_wchar_p,u32)
class Module(c.Structure):
    _fields_=[('base',ptr),('bytes',u32),('entry',ptr)]
module_info=native(ps,'GetModuleInformation',c.c_int,ptr,ptr,c.POINTER(Module),u32)
class MBI(c.Structure):
    _fields_=[('base',ptr),('allocation_base',ptr),('protect_at_birth',u32),('partition',c.c_ushort),
              ('bytes',size),('state',u32),('protect',u32),('kind',u32)]
query=native(k,'VirtualQuery',size,ptr,c.POINTER(MBI),size)
def save(n,v):
    (here/n).write_text(json.dumps(v),encoding='utf8')
def module_map():
    handles=(ptr*500)(); needed=u32()
    assert enum(process,handles,c.sizeof(handles),c.byref(needed)) and needed.value<=c.sizeof(handles)
    result=[]
    for h in handles[:needed.value//c.sizeof(ptr)]:
        m=Module(); name=c.create_unicode_buffer(1024)
        assert module_info(process,h,c.byref(m),c.sizeof(m)) and filename(h,name,len(name))
        result.append([m.base,m.base+m.bytes,Path(name.value).name])
    return result
def pointer(fn): return c.cast(fn,ptr).value
records=[]; tick=time.perf_counter_ns
def operation(label,kind,addr,n,flags,direct=False):
    before=tick()
    if kind=='alloc' and direct:
        address=ptr(addr); extent=size(n)
        status=nt_alloc(process,c.byref(address),0,c.byref(extent),flags,4)
        assert status==0
        base=address.value
    elif kind=='alloc':
        base=alloc(addr,n,flags,4)
        assert base,c.get_last_error()
    else:
        assert free(addr,n,flags),c.get_last_error()
        base=addr
    records.append(dict(label=label,op=kind,input_address=addr or 0,requested=n,flags=flags,returned_base=base,
                        before_ns=before,after_ns=tick(),front_end='ntdll' if direct else 'Win32'))
    if os.environ.get('MIFA_VA_SELF_MODE') in ('event_limit','paused_limit'):time.sleep(.015)
    return base
def check(address):
    info=MBI();assert query(address,c.byref(info),c.sizeof(info))==c.sizeof(info)
    return [info.allocation_base,info.state]
mode=os.environ.get('MIFA_VA_SELF_MODE')
debug=mode!='normal'
previous=alloc(None,32*1048576,0x2000,4)
assert previous and alloc(previous+0x20000,4096,0x1000,4)==previous+0x20000
save('ready.json',dict(pid=os.getpid(),tid=k.GetCurrentThreadId(),modules=module_map(),
    fixture_preexisting=previous,allocate_entry=pointer(nt_alloc),free_entry=pointer(nt_free)))
if mode=='realtime':
    deadline=time.monotonic()+12
    while not (here/'run-fixture').is_file() and time.monotonic()<deadline:time.sleep(.005)
    assert (here/'run-fixture').is_file()
if debug and k.IsDebuggerPresent():k.DebugBreak()
if mode=='idle_limit':time.sleep(.3)
start=tick()
a=operation('reserve32','alloc',0,32*1048576,0x2000,True)
b=operation('reserve15','alloc',0,16580608,0x2000)
small=operation('arena1','alloc',0,1048576,0x3000)
operation('commit32','alloc',a+65536,3*4096,0x1000)
operation('commit15','alloc',b+65536,2*4096,0x1000)
operation('decommit32','free',a+65536+4096,4096,0x4000)
operation('release32','free',a,0,0x8000)
a2=operation('reuse32','alloc',a,32*1048576,0x2000,True)
assert a2==a
operation('commit_reused32','alloc',a+65536,4096,0x1000)
operation('late_commit15','alloc',b+65536+8192,4096,0x1000)
operation('commit_existing32','alloc',previous+0x30000,4096,0x1000)
c.c_ubyte.from_address(previous+0x20000).value=19
checkpoint=[check(a+65536),check(b+65536+8192),check(small)]
assert checkpoint==[[a,0x1000],[b,0x1000],[small,0x1000]]
save('camp.json',dict(bases=[a,b,small,previous]))
if mode=='debug' and k.IsDebuggerPresent():k.DebugBreak()
operation('release_reused32','free',a2,0,0x8000)
operation('release15','free',b,0,0x8000)
operation('release1','free',small,0,0x8000)
operation('release_existing32','free',previous,0,0x8000)
save('completed.json',dict(pid=os.getpid(),tid=k.GetCurrentThreadId(),records=records,checkpoint=checkpoint,
                          elapsed_ns=tick()-start,debugger_before_final_marker=bool(k.IsDebuggerPresent())))
if debug and k.IsDebuggerPresent():k.DebugBreak()

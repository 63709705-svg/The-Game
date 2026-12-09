"""Record only names and mapped image+RVA of already supervised local renderer threads."""
from collections import deque
import csv
import ctypes as ct
from ctypes import wintypes as wt
import json
from pathlib import Path
import statistics
import sys
import tempfile
import time

# This runtime also supplies the collector of the D3D resource markers for the same room.
sys.path.insert(0,str(Path(tempfile.gettempdir())/'mifa_d3d11_1795916725963'))
from bound_thread_names import close, name_if_owned, open_thread, owner_of, thread_times
from d3d11_seats import snapshot

query_start=ct.WinDLL('ntdll').NtQueryInformationThread
query_start.restype=ct.c_long
query_start.argtypes=[wt.HANDLE,wt.ULONG,ct.c_void_p,wt.ULONG,ct.POINTER(wt.ULONG)]

def win32_entry(allowed,pid,tid,created):
    if len(allowed)!=4 or pid not in allowed:raise ValueError('unbound process')
    h=open_thread(0x0040,False,tid) # THREAD_QUERY_INFORMATION; never request VM or control access.
    if not h:return None,'thread_gone_or_denied'
    try:
        if owner_of(h)!=pid:return None,'tid_reused'
        started,ended,k,u=(wt.FILETIME() for _ in range(4))
        if not thread_times(h,ct.byref(started),ct.byref(ended),ct.byref(k),ct.byref(u)):return None,'time_unavailable'
        if (int(started.dwHighDateTime)<<32 | int(started.dwLowDateTime))!=created:return None,'creation_changed'
        addr=ct.c_void_p();used=wt.ULONG()
        status=query_start(h,9,ct.byref(addr),ct.sizeof(addr),ct.byref(used)) # ThreadQuerySetWin32StartAddress
        if status or used.value!=ct.sizeof(addr):return None,'query_0x%08x'%(status&0xffffffff)
        return addr.value,'ok'
    finally:close(h)

def module_and_rva(addr,mods):
    if not addr:return '',None,'unavailable'
    for base,(size,name) in mods.items():
        if base<=addr<base+size:return name,hex(addr-base),'mapped'
    return '',None,'outside_published_image'

class ThreadIdentities:
    def __init__(self,target_by_seat,dest):
        self.seat={item['pid']:seat for seat,item in target_by_seat.items()}
        assert len(self.seat)==4
        self.allowed=set(self.seat)
        self.seen=set()
        self.queue=deque()
        self.modules={}
        self.refresh={}
        self.cost=[]
        self.dest=Path(dest)
        self.f=self.dest.with_suffix('.thread-identities.csv').open('x',encoding='utf-8-sig',newline='')
        self.writer=csv.writer(self.f)
        self.writer.writerow(['first_qpc','lookup_qpc','seat','pid','tid','thread_creation_filetime','description_status','description','os_start_module','os_start_rva','os_mapping','win32_query','win32_start_module','win32_start_rva','win32_mapping'])
    def offer(self,t,pid,tid,created,system_addr):
        if pid not in self.allowed:raise ValueError('unbound owner')
        key=pid,tid,created
        if key not in self.seen:
            self.seen.add(key);self.queue.append((t,pid,tid,created,system_addr))
    def drain(self):
        start=time.perf_counter()
        if not self.queue:return
        for _ in range(min(12,len(self.queue))):
            t,pid,tid,created,system_addr=self.queue.popleft()
            now=time.perf_counter()
            if now>=self.refresh.get(pid,0):
                self.modules[pid]=snapshot(pid)
                self.refresh[pid]=now+10
            mods=self.modules[pid]
            state,name=name_if_owned(self.allowed,pid,tid,created)
            user_addr,q=win32_entry(self.allowed,pid,tid,created)
            os_module,os_rva,os_status=module_and_rva(system_addr,mods)
            wn,wr,wm=module_and_rva(user_addr,mods)
            # Report only image-relative observations. Unmapped and kernel addresses are deliberately omitted.
            self.writer.writerow([round(t,7),round(now,7),self.seat[pid],pid,tid,created,state,name,os_module,os_rva,os_status,q,wn,wr,wm])
        self.f.flush()
        self.cost.append((time.perf_counter()-start)*1000)
    def close(self):
        self.f.close()
        self.dest.with_suffix('.thread-identity-cost.json').write_text(json.dumps({
            'observation':'First appearance of a TID/creation FILETIME in the bound PID; up to 12 readonly name/entry lookups per 0.25-second polling cycle.',
            'seen':len(self.seen),'unresolved_queue_at_exit':len(self.queue),'nonempty_polls':len(self.cost),
            'p50_ms':statistics.median(self.cost) if self.cost else 0,'max_ms':max(self.cost,default=0),
            'total_ms':sum(self.cost)},indent=2),encoding='utf-8')

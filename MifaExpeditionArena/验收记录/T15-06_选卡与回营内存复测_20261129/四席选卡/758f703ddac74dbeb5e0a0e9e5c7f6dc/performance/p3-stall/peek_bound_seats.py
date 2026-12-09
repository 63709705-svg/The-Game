import ctypes as C
from ctypes import wintypes as W
import csv,sys,time,json
from pathlib import Path
root=Path('MifaExpeditionArena/maps/EntryMap/script/.log/758f703ddac74dbeb5e0a0e9e5c7f6dc')
perf=root/'performance'
out=perf/'p3-stall'
out.mkdir(exist_ok=True)
seats=json.loads((perf/'seat_processes.json').read_text(encoding='utf-8-sig'))['seats']
kernel=C.WinDLL('kernel32',use_last_error=True);psapi=C.WinDLL('psapi',use_last_error=True);user=C.WinDLL('user32',use_last_error=True)
kernel.OpenProcess.argtypes=(W.DWORD,W.BOOL,W.DWORD);kernel.OpenProcess.restype=W.HANDLE
kernel.GetProcessTimes.argtypes=(W.HANDLE,*([C.POINTER(C.c_ulonglong)]*4))
class IO(C.Structure):
    _fields_=[(k,C.c_ulonglong) for k in ('read_ops','write_ops','other_ops','read_bytes','write_bytes','other_bytes')]
class Mem(C.Structure):
    _fields_=[('cb',W.DWORD),('PageFaultCount',W.DWORD)]+[(k,C.c_size_t) for k in ('peak_ws','ws','peak_page_pool','page_pool','peak_nonpage_pool','nonpage_pool','pagefile','peak_pagefile','private')]
psapi.GetProcessMemoryInfo.argtypes=(W.HANDLE,C.POINTER(Mem),W.DWORD)
kernel.GetProcessIoCounters.argtypes=(W.HANDLE,C.POINTER(IO))
user.IsHungAppWindow.argtypes=(W.HWND,)
user.GetWindowThreadProcessId.argtypes=(W.HWND,C.POINTER(W.DWORD))
handles={}
for s,h in zip(('2','3'),sys.argv[1:]):
    seat=seats[s];pid=seat['pid'];handle=kernel.OpenProcess(0x1000,False,pid)
    assert handle,C.get_last_error()
    hwnd=int(h);winpid=W.DWORD();user.GetWindowThreadProcessId(hwnd,C.byref(winpid))
    assert not hwnd or winpid.value==pid,(hwnd,winpid.value,pid)
    handles[s]=(handle,hwnd)
def cpu_tail():
    path=perf/'choice-cpu'/'cpu.csv'
    with path.open('rb') as f:
        hdr=f.readline().decode('utf-8-sig').strip().split(',')
        n=f.seek(0,2);f.seek(max(0,n-4096)); parts=f.read().decode('utf-8-sig').splitlines()[1:]
    ans={}
    for line in parts:
        r=dict(zip(hdr,line.split(',')))
        if len(r)==len(hdr) and r.get('seat') in handles and r.get('hard_faults_cumulative','').isdigit():
            ans[r['seat']]=r
    return ans
with (out/'p2-p3-live-os-counts.csv').open('w',newline='',encoding='utf-8-sig') as stream:
    writer=None
    for i in range(41):
        start=time.perf_counter()
        cpu=cpu_tail()
        for s,(handle,hwnd) in handles.items():
            vals=[C.c_ulonglong() for _ in range(4)]
            assert kernel.GetProcessTimes(handle,*(C.byref(t) for t in vals))
            created,exit_time,ks,us=[t.value for t in vals]
            assert created==seats[s]['process_start_filetime']
            mem=Mem();mem.cb=C.sizeof(mem);io=IO()
            mem_ok=psapi.GetProcessMemoryInfo(handle,C.byref(mem),mem.cb)
            assert kernel.GetProcessIoCounters(handle,C.byref(io))
            logfile=root/seats[s]['log'];st=logfile.stat();c=cpu.get(s,{})
            row=dict(qpc_s=time.perf_counter(),index=i,seat=s,pid=seats[s]['pid'],created=created,
                kernel_100ns=ks,user_100ns=us,page_faults=mem.PageFaultCount if mem_ok else '',private_bytes=mem.private if mem_ok else '',
                working_set_bytes=mem.ws if mem_ok else '',hwnd=hwnd,window_hung=int(user.IsHungAppWindow(hwnd)) if hwnd else '',
                lua_file_bytes=st.st_size,lua_mtime_ns=st.st_mtime_ns,
                hard_counter_qpc=c.get('qpc_s',''),hard_faults=c.get('hard_faults_cumulative',''),
                **{k:getattr(io,k) for k,_ in io._fields_})
            if not writer: writer=csv.DictWriter(stream,fieldnames=row);writer.writeheader()
            writer.writerow(row)
        stream.flush()
        if i<40: time.sleep(max(0,start+0.25-time.perf_counter()))
for handle,_ in handles.values(): kernel.CloseHandle(W.HANDLE(handle))
print(out/'p2-p3-live-os-counts.csv')

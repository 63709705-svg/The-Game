"""Read ordinary process and host memory counters on the same clock as FrameView."""
import argparse
import csv
import ctypes as ct
from ctypes import wintypes as w
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path('MifaExpeditionArena/playtest_assets').resolve()))
from performance_memory import MemoryCounters, read_memory, exit_code, creation_filetime
from y3_test_job import api, close_handle, kernel, open_process, PROCESS_QUERY_LIMITED_INFORMATION

class Status(ct.Structure):
    _fields_=[('size',w.DWORD),('load',w.DWORD)] + [(key,ct.c_uint64) for key in ('total','available','commit_limit','commit_available','virtual','vavail','unused')]
class Io(ct.Structure):
    _fields_=[(key,ct.c_uint64) for key in ('read_ops','write_ops','other_ops','read_bytes','write_bytes','other_bytes')]
class Value(ct.Union):
    _fields_=[('value',ct.c_double),('align',ct.c_uint64)]
class Formatted(ct.Structure):
    _fields_=[('status',w.DWORD),('number',Value)]

pd=ct.WinDLL('pdh.dll'); open_query=api(pd,'PdhOpenQueryW',w.DWORD,w.LPCWSTR,ct.c_size_t,ct.POINTER(w.HANDLE)); add=api(pd,'PdhAddEnglishCounterW',w.DWORD,w.HANDLE,w.LPCWSTR,ct.c_size_t,ct.POINTER(w.HANDLE)); collect=api(pd,'PdhCollectQueryData',w.DWORD,w.HANDLE); formatted=api(pd,'PdhGetFormattedCounterValue',w.DWORD,w.HANDLE,w.DWORD,ct.c_void_p,ct.POINTER(Formatted)); close_query=api(pd,'PdhCloseQuery',w.DWORD,w.HANDLE)
mem=api(kernel,'GlobalMemoryStatusEx',w.BOOL,ct.POINTER(Status)); io=api(kernel,'GetProcessIoCounters',w.BOOL,w.HANDLE,ct.POINTER(Io))

def main(mapping,dest,seconds):
    until=time.monotonic()+seconds
    while not mapping.exists() and time.monotonic()<until:time.sleep(.5)
    data=json.loads(mapping.read_text(encoding='utf-8-sig')); query=w.HANDLE(); assert not open_query(None,0,ct.byref(query)); counters={}; seats={}
    for title,path in [('system_page_reads_per_s',r'\Memory\Page Reads/sec'),('system_pages_input_per_s',r'\Memory\Pages Input/sec')]:
        handle=w.HANDLE(); code=add(query,path,0,ct.byref(handle)); print(title,code,flush=True)
        if code==0: counters[title]=handle
    try:
        for seat,record in data['seats'].items():
            handle=open_process(PROCESS_QUERY_LIMITED_INFORMATION,False,record['pid']); assert handle
            if 'process_start_filetime' in record: assert record['process_start_filetime']==creation_filetime(handle)
            seats[seat]=(handle,record['pid'])
        with dest.open('x',encoding='utf8',newline='') as stream:
            writer=csv.writer(stream); writer.writerow(['qpc_s','seat','pid','available_B','physical_total_B','commit_headroom_B','total_process_page_faults','process_read_bytes','process_read_operations','working_set_B','private_B',*counters]); first=True
            while time.monotonic()<until:
                timestamp=time.perf_counter(); host=Status(size=ct.sizeof(Status)); assert mem(ct.byref(host)); collect(query); metrics=[]
                for h in counters.values():
                    val=Formatted(); code=formatted(h,0x200,None,ct.byref(val)); metrics.append(round(val.number.value,3) if not first and code==0 and val.status in (0,1) else '')
                alive=0
                for seat,(h,pid) in seats.items():
                    result=w.DWORD(); stat=MemoryCounters(size=ct.sizeof(MemoryCounters)); iodata=Io()
                    if not exit_code(h,ct.byref(result)) or result.value!=259: continue
                    alive+=1; ok=read_memory(h,ct.byref(stat),stat.size); io_ok=io(h,ct.byref(iodata))
                    writer.writerow([f'{timestamp:.7f}',seat,pid,host.available,host.total,host.commit_available,stat.page_faults if ok else '',iodata.read_bytes if io_ok else '',iodata.read_ops if io_ok else '',stat.working_set if ok else '',stat.private_bytes if ok else '',*metrics])
                if not alive:break
                stream.flush(); first=False; time.sleep(max(.01,.5-time.perf_counter()+timestamp))
    finally:
        for h,_ in seats.values():close_handle(h)
        close_query(query)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('mapping',type=Path);parser.add_argument('dest',type=Path);parser.add_argument('--seconds',type=int,default=1100);a=parser.parse_args();main(a.mapping,a.dest,a.seconds)

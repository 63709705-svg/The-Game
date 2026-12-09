"""Read host memory only; one GlobalMemoryStatusEx call per 2 s while the named room runs."""
import argparse
import csv
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import time

class MemoryStatus(C.Structure):
    _fields_=[('size',W.DWORD),('load',W.DWORD)]+[(x,C.c_ulonglong) for x in
        'physical available limit headroom virtual free_virtual extended'.split()]

def sample(room,out):
    read=C.WinDLL('kernel32',use_last_error=True).GlobalMemoryStatusEx
    read.restype=W.BOOL
    read.argtypes=[C.POINTER(MemoryStatus)]
    info=MemoryStatus();info.size=C.sizeof(info)
    t=time.perf_counter()
    with out.open('x',encoding='utf8',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(('qpc','available_mib','commit_headroom_mib','physical_mib','read_us'))
        while time.perf_counter()-t<650 and not (room/'performance/seat_exits.json').exists():
            begin=time.perf_counter()
            if not read(C.byref(info)):raise C.WinError(C.get_last_error())
            end=time.perf_counter()
            writer.writerow([begin,info.available/1048576,info.headroom/1048576,info.physical/1048576,
                             round((end-begin)*1e6,3)])
            f.flush()
            time.sleep(2.)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room',type=Path);parser.add_argument('out',type=Path)
    args=parser.parse_args();sample(args.room,args.out)

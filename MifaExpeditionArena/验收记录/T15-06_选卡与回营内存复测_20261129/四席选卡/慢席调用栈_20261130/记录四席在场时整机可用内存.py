"""Read aggregate Windows physical and commit headroom while the specified four-seat test is live."""
import argparse
import ctypes as ct
from ctypes import wintypes as wt
import csv
import json
from pathlib import Path
import time

class MemoryStatus(ct.Structure):
    _fields_=[("length",wt.DWORD),("load",wt.DWORD)]+[(k,ct.c_ulonglong) for k in
        ("physical","available","commit_limit","commit_available","user_max","user_available","reserved")]

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("room",type=Path); parser.add_argument("output",type=Path)
args=parser.parse_args()
binding=json.loads((args.room/"performance/seat_processes.json").read_text(encoding="utf-8-sig"))
assert binding["run"]==args.room.name and binding["players"]==4 and set(binding["seats"])==set("1234")
status=MemoryStatus(length=ct.sizeof(MemoryStatus))
last=time.perf_counter()+550
with args.output.open("x",encoding="utf-8-sig",newline="") as dest:
    writer=csv.writer(dest)
    writer.writerow(["qpc_s","physical_B","available_B","commit_limit_B","commit_available_B","load_percent"])
    while time.perf_counter()<last and not (args.room/"cleanup.json").exists() and not (args.room/"performance/seat_exits.json").exists():
        assert ct.windll.kernel32.GlobalMemoryStatusEx(ct.byref(status))
        writer.writerow([time.perf_counter(),status.physical,status.available,status.commit_limit,status.commit_available,status.load])
        dest.flush()
        time.sleep(.5)

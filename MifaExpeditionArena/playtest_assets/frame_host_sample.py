"""Sample adapter load and cumulative CPU time for the four already-bound game processes."""
import argparse
import csv
import ctypes as ct
from ctypes import wintypes as wt
import json
from pathlib import Path
import time


class Util(ct.Structure):
    _fields_ = [("gpu", ct.c_uint), ("memory", ct.c_uint)]


def sample(run):
    native = ct.WinDLL("kernel32", use_last_error=True)
    native.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    native.OpenProcess.restype = wt.HANDLE
    native.CloseHandle.argtypes = [wt.HANDLE]
    native.GetProcessTimes.argtypes = [wt.HANDLE] + [ct.POINTER(ct.c_ulonglong)] * 4
    nv = ct.WinDLL("nvml")
    adapter = ct.c_void_p()
    if nv.nvmlInit_v2() or nv.nvmlDeviceGetHandleByIndex_v2(0, ct.byref(adapter)):
        raise RuntimeError("NVML adapter unavailable")
    performance = run / "performance"
    mapping = performance / "seat_processes.json"
    deadline = time.monotonic() + 270
    handles = {}
    try:
        while not mapping.exists() and time.monotonic() < deadline:
            time.sleep(.1)
        seats = json.loads(mapping.read_text(encoding="utf-8"))["seats"]
        for key, owner in seats.items():
            handle = native.OpenProcess(0x1000, False, owner["pid"])
            if not handle:
                raise ct.WinError(ct.get_last_error())
            handles[int(key)] = handle
        with (performance / "host-cpu-gpu.csv").open("x", newline="", encoding="utf-8") as stream:
            out = csv.writer(stream)
            out.writerow(["qpc_s", "adapter0_gpu_percent", "adapter0_memory_busy_percent",
                          *[f"P{s}_cpu_100ns" for s in sorted(handles)]])
            while time.monotonic() < deadline and not (performance / "stop_present").exists():
                stamp = time.perf_counter()
                util = Util()
                if nv.nvmlDeviceGetUtilizationRates(adapter, ct.byref(util)):
                    raise RuntimeError("NVML utilization unavailable")
                cpu = []
                for seat in sorted(handles):
                    times = [ct.c_ulonglong() for _ in range(4)]
                    if not native.GetProcessTimes(handles[seat], *map(ct.byref, times)):
                        raise ct.WinError(ct.get_last_error())
                    cpu.append(times[2].value + times[3].value)
                out.writerow([f"{stamp:.8f}", util.gpu, util.memory, *cpu])
                stream.flush()
                time.sleep(.2)
    finally:
        for handle in handles.values():
            native.CloseHandle(handle)
        nv.nvmlShutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    sample(parser.parse_args().run)

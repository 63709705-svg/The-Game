"""Read aggregate Windows virtual-region and resident-page metadata for one supervised PID."""
import ctypes as ct
from ctypes import wintypes as wt
import json
import re
import time

import numpy as np

from performance_memory import MemoryCounters, creation_filetime, read_memory
from y3_test_job import api, checked, close_handle, kernel, open_process, user


class Region(ct.Structure):
    _fields_ = [("base", ct.c_void_p), ("allocation", ct.c_void_p), ("allocation_protect", wt.DWORD),
                ("partition", wt.WORD), ("size", ct.c_size_t), ("state", wt.DWORD),
                ("protect", wt.DWORD), ("kind", wt.DWORD)]


class SystemInfo(ct.Structure):
    _fields_ = [("architecture", wt.DWORD), ("page_size", wt.DWORD), ("minimum", ct.c_void_p),
                ("maximum", ct.c_void_p), ("active_mask", ct.c_size_t), ("processors", wt.DWORD),
                ("processor_type", wt.DWORD), ("allocation_granularity", wt.DWORD),
                ("level", wt.WORD), ("revision", wt.WORD)]


system_info = api(kernel, "GetNativeSystemInfo", None, ct.POINTER(SystemInfo))
virtual_query = api(kernel, "VirtualQueryEx", ct.c_size_t, wt.HANDLE, ct.c_void_p, ct.POINTER(Region), ct.c_size_t)
query_ws = api(kernel, "K32QueryWorkingSet", wt.BOOL, wt.HANDLE, ct.c_void_p, wt.DWORD)
get_handles = api(kernel, "GetProcessHandleCount", wt.BOOL, wt.HANDLE, ct.POINTER(wt.DWORD))
gui_resources = api(user, "GetGuiResources", wt.DWORD, wt.HANDLE, wt.DWORD)
COMMIT, RESERVE = 0x1000, 0x2000
TYPES = {0x20000: "private", 0x40000: "mapped", 0x1000000: "image"}
LABELS = ("unclassified", "private", "mapped", "image")


def process_counters(handle):
    counts = MemoryCounters()
    counts.size = ct.sizeof(counts)
    checked(read_memory(handle, ct.byref(counts), counts.size))
    handles = wt.DWORD()
    handle_count = handles.value if get_handles(handle, ct.byref(handles)) else None
    gui = []
    for category in (0, 1):
        ct.set_last_error(0)
        n = gui_resources(handle,category)
        gui.append(n if n or not ct.get_last_error() else None)
    return {"working_set_B": counts.working_set, "private_B": counts.private_bytes,
            "page_faults_cumulative": counts.page_faults, "handle_count": handle_count,
            "gdi_count": gui[0], "user_object_count": gui[1]}


def regions(handle, config):
    starts, ends, kinds = [], [], []
    summary = {name: {"committed_B": 0, "reserved_uncommitted_B": 0, "committed_regions": 0}
               for name in LABELS}
    allocations = {}
    protected = {name: 0 for name in ("read_write", "read_only", "executable", "no_access", "other")}
    rec = Region()
    cursor = 0
    while cursor <= config.maximum:
        size = virtual_query(handle, cursor, ct.byref(rec), ct.sizeof(rec))
        if not size:
            raise ct.WinError(ct.get_last_error())
        base, length = rec.base or 0, rec.size
        if size != ct.sizeof(rec) or base > cursor or base+length <= cursor:
            raise RuntimeError("VirtualQueryEx returned an incomplete or non-advancing region")
        cursor = base+length
        label = TYPES.get(rec.kind, "unclassified")
        totals = summary[label]
        if rec.state == COMMIT:
            totals["committed_B"] += length
            totals["committed_regions"] += 1
            starts.append(base // config.page_size)
            ends.append(cursor // config.page_size)
            kinds.append(LABELS.index(label))
            if label == "private":
                allocations[rec.allocation] = allocations.get(rec.allocation, 0)+length
                protection = rec.protect & 0xff
                group = {1:"no_access", 2:"read_only", 4:"read_write", 8:"read_write"}.get(protection, "other")
                if protection in (0x10, 0x20, 0x40, 0x80):
                    group = "executable"
                protected[group] += length
        elif rec.state == RESERVE:
            totals["reserved_uncommitted_B"] += length
    return summary, protected, allocations, (np.array(starts,dtype=np.uintp),
                                           np.array(ends,dtype=np.uintp), np.array(kinds,dtype=np.uint8))


def resident(handle, config, ws_bytes, lookup):
    entries = ws_bytes // config.page_size + 8192
    for _ in range(6):
        buffer = (ct.c_size_t*(entries+1))()
        if query_ws(handle, buffer, ct.sizeof(buffer)):
            break
        error = ct.get_last_error()
        if error != 24:  # ERROR_BAD_LENGTH
            raise ct.WinError(error)
        entries = max(entries+8192, entries*2, buffer[0]+1024)
    else:
        raise RuntimeError("Working-set page count kept exceeding the snapshot buffer")
    count = buffer[0]
    if count > entries:
        raise RuntimeError("Invalid QueryWorkingSet entry count")
    blocks = np.frombuffer(buffer,dtype=np.uintp,count=count,offset=ct.sizeof(ct.c_size_t))
    pages = blocks >> 12  # PSAPI_WORKING_SET_BLOCK.VirtualPage (x64 psapi.h).
    starts, ends, kinds = lookup
    indexes = np.searchsorted(starts,pages,side="right")-1
    valid = (indexes >= 0) & (pages < ends[indexes])
    types = np.where(valid,kinds[indexes],0)
    shareable = (blocks & (1 << 8)) != 0
    shared_now = shareable & (((blocks >> 5) & 7) > 1)
    total = np.bincount(types,minlength=len(LABELS))*config.page_size
    to_share = np.bincount(types[shareable],minlength=len(LABELS))*config.page_size
    shared = np.bincount(types[shared_now],minlength=len(LABELS))*config.page_size
    by_type = {key: {"resident_B":int(total[i]), "nonshareable_resident_B":int(total[i]-to_share[i]),
                     "shareable_resident_B":int(to_share[i]), "shared_by_multiple_processes_B":int(shared[i])}
               for i,key in enumerate(LABELS)}
    return np.sort(pages), by_type


class Attribution:
    """Raw virtual addresses live only in this observer, for comparison of adjacent snapshots."""

    def __init__(self, pid, identity, folder):
        self.identity = identity
        self.config = SystemInfo()
        system_info(ct.byref(self.config))
        if ct.sizeof(ct.c_void_p) != 8 or ct.sizeof(Region) != 48 or self.config.page_size != 4096:
            raise RuntimeError("This collector requires Windows x64 with 4 KiB virtual pages")
        self.previous = {}
        self.count = 0
        self.handle = checked(open_process(0x0400 | 0x0010, False, pid))  # QueryWorkingSet requires both read-only rights.
        try:
            if creation_filetime(self.handle) != identity["creation_filetime"]:
                raise RuntimeError("Process identity changed before memory attribution")
            self.stream = (folder/"memory_attribution.jsonl").open("x", encoding="utf-8")
        except BaseException:
            close_handle(self.handle)
            raise

    def sample(self, line):
        fields = dict(re.findall(r"([A-Za-z0-9_]+)=([^\s]+)", line.decode("utf-8").split("[MIFA]",1)[1]))
        if fields.get("run") != self.identity["run"] or fields.get("client") != "1":
            raise ValueError("Memory marker belongs to another run or client")
        stage, n = fields["stage"], int(fields["round"])
        self.count += 1
        start = time.perf_counter()
        before = process_counters(self.handle)
        by_type, protection, allocations, lookup = regions(self.handle, self.config)
        pages, by_ws = resident(self.handle,self.config,before["working_set_B"],lookup)
        after = process_counters(self.handle)
        finish = time.perf_counter()
        previous = self.previous.get(stage)
        change = None
        if previous is not None:
            last_n, last_count, last_pages, last_alloc = previous
            both = len(np.intersect1d(last_pages,pages,assume_unique=True))
            change = {"previous_round":last_n, "previous_point":last_count, "retained_resident_addresses_B":both*self.config.page_size,
                      "new_resident_addresses_B":(len(pages)-both)*self.config.page_size,
                      "no_longer_resident_addresses_B":(len(last_pages)-both)*self.config.page_size,
                      "private_commit_new_base_B":sum(v for k,v in allocations.items() if k not in last_alloc),
                      "private_commit_gone_base_B":sum(v for k,v in last_alloc.items() if k not in allocations),
                      "private_commit_change_at_existing_bases_B":sum(v-last_alloc[k] for k,v in allocations.items() if k in last_alloc)}
        self.previous[stage] = n, self.count, pages, allocations
        record = {"run":fields["run"],"pid":self.identity["pid"],"creation_filetime":self.identity["creation_filetime"],
                  "point":self.count,"stage":stage,"round":n,"cycle":int(fields["cycle"]),"phase":fields["phase"],
                  "block":int(fields["block"]) if "block" in fields else None,
                  "sink":fields.get("sink"),"native_counter_ns":int(fields["counter_ns"]),
                  "qpc_start_s":start,"qpc_end_s":finish,"page_size_B":self.config.page_size,
                  "before":before,"after":after,"regions":by_type,"resident":by_ws,
                  "private_committed_allocations":len(allocations), "private_commit_by_protection_B":protection,
                  "since_previous_same_stage":change}
        self.stream.write(json.dumps(record,separators=(",",":"))+"\n")
        self.stream.flush()

    def close(self):
        self.stream.close()
        close_handle(self.handle)

"""Read OS-provided identity metadata for threads in the supervisor's four game processes."""
import csv
import ctypes as C
from ctypes import wintypes as W
from collections import deque
import json
from pathlib import Path
import statistics
import time

from performance_memory import close_handle, kernel
from y3_test_job import api


THREAD_QUERY = 0x0040
THREAD_QUERY_LIMITED = 0x0800
open_thread = api(kernel, 'OpenThread', W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
owner_of = api(kernel, 'GetProcessIdOfThread', W.DWORD, W.HANDLE)
times_of = api(kernel, 'GetThreadTimes', W.BOOL, W.HANDLE, *([C.POINTER(W.FILETIME)] * 4))
name_of = api(kernel, 'GetThreadDescription', C.c_long, W.HANDLE, C.POINTER(C.c_void_p))
local_free = api(kernel, 'LocalFree', W.HANDLE, W.HANDLE)
start_of = api(C.WinDLL('ntdll'), 'NtQueryInformationThread', C.c_long,
               W.HANDLE, W.ULONG, C.c_void_p, W.ULONG, C.POINTER(W.ULONG))
HEADERS = ('first_qpc lookup_qpc seat pid tid thread_creation_filetime description_status description '
           'os_start_module os_start_rva os_mapping win32_query win32_start_module win32_start_rva win32_mapping').split()


def module_address(address, modules):
    if not address:
        return '', '', 'unavailable'
    for base, (size, name) in modules.items():
        if base <= address < base + size:
            return name, hex(address - base), 'mapped'
    return '', '', 'outside_published_image'


def thread_metadata(pid, tid, created):
    handle = open_thread(THREAD_QUERY, False, tid)
    query_error = 0 if handle else C.get_last_error()
    if not handle:
        handle = open_thread(THREAD_QUERY_LIMITED, False, tid)
    if not handle:
        return 'thread_unavailable', '', 'open_' + str(query_error), None
    try:
        born, ended, kernel_time, user_time = (W.FILETIME() for _ in range(4))
        if owner_of(handle) != pid or not times_of(handle, C.byref(born), C.byref(ended),
                                                  C.byref(kernel_time), C.byref(user_time)):
            return 'owner_unconfirmed', '', 'owner_unconfirmed', None
        if (born.dwHighDateTime << 32 | born.dwLowDateTime) != created:
            return 'thread_reused', '', 'thread_reused', None
        buf = C.c_void_p()
        hr = name_of(handle, C.byref(buf))
        try:
            name = C.wstring_at(buf) if hr >= 0 and buf.value else ''
        finally:
            if buf.value:
                local_free(buf)
        name_status = 'description_unavailable' if hr < 0 else ('named' if name else 'unnamed')
        if query_error:
            return name_status, name, 'open_' + str(query_error), None
        addr = C.c_void_p()
        size = W.ULONG()
        status = start_of(handle, 9, C.byref(addr), C.sizeof(addr), C.byref(size))
        if status or size.value != C.sizeof(addr):
            return name_status, name, 'query_0x%08x' % (status & 0xffffffff), None
        return name_status, name, 'ok', addr.value
    finally:
        close_handle(handle)


class ThreadIdentities:
    def __init__(self, seats, folder, module_snapshot):
        self.seats = {item['pid']: seat for seat, item in seats.items()}
        if len(self.seats) != 4:
            raise ValueError('Four bound renderers are required')
        self.folder = Path(folder)
        self.module_snapshot = module_snapshot
        self.pending = deque()
        self.seen = set()
        self.modules = {}
        self.next_refresh = {}
        self.costs = []
        self.out = (self.folder / 'thread-identities.csv').open('x', encoding='utf-8-sig', newline='')
        self.writer = csv.writer(self.out)
        self.writer.writerow(HEADERS)

    def offer(self, now, pid, tid, created, os_start):
        if pid not in self.seats:
            raise ValueError('Thread owner is outside the four bound renderers')
        key = pid, tid, created
        if key not in self.seen:
            self.seen.add(key)
            self.pending.append((now, pid, tid, created, os_start))

    def drain(self):
        if not self.pending:
            return
        start = time.perf_counter()
        for _ in range(min(12, len(self.pending))):
            first, pid, tid, created, os_start = self.pending.popleft()
            now = time.perf_counter()
            if now >= self.next_refresh.get(pid, 0):
                self.modules[pid] = self.module_snapshot(pid)
                self.next_refresh[pid] = now + 10
            name_status, name, query, entry = thread_metadata(pid, tid, created)
            modules = self.modules[pid]
            self.writer.writerow([round(first, 7), round(now, 7), self.seats[pid], pid, tid, created,
                                  name_status, name, *module_address(os_start, modules), query,
                                  *module_address(entry, modules)])
        self.out.flush()
        self.costs.append((time.perf_counter() - start) * 1000)

    def close(self):
        self.out.close()
        cost = {'seen': len(self.seen), 'unresolved_queue_at_exit': len(self.pending),
                'nonempty_polls': len(self.costs), 'total_ms': sum(self.costs),
                'p50_ms': statistics.median(self.costs) if self.costs else 0,
                'max_ms': max(self.costs, default=0)}
        (self.folder / 'thread-identity-cost.json').write_text(json.dumps(cost, indent=2), encoding='utf-8')

"""Windows x64 native call stacks for this project's bound choice-stall study."""
from contextlib import ExitStack
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import struct
import time

from heap_trace_guard import modules
from mifa_choice_wct import (api, close, image_name, is_active, exit_proc, open_proc,
                             open_thread, owner, require, thread_times, time_id)

KERNEL = C.WinDLL("kernel32", use_last_error=True)
DBG = C.WinDLL("dbghelp", use_last_error=True)
H = W.HANDLE
D = W.DWORD
Q = C.c_ulonglong
P = C.POINTER
V = C.c_void_p
pss_capture = api(KERNEL, "PssCaptureSnapshot", D, H, D, D, P(H))
pss_query = api(KERNEL, "PssQuerySnapshot", D, H, D, V, D)
pss_free = api(KERNEL, "PssFreeSnapshot", D, H, H)
marker_new = api(KERNEL, "PssWalkMarkerCreate", D, V, P(H))
marker_free = api(KERNEL, "PssWalkMarkerFree", D, H)
pss_walk = api(KERNEL, "PssWalkSnapshot", D, H, D, H, V, D)
current = api(KERNEL, "GetCurrentProcess", H)
sym_init = api(DBG, "SymInitializeW", W.BOOL, H, W.LPCWSTR, W.BOOL)
sym_load = api(DBG, "SymLoadModuleExW", Q, H, H, W.LPCWSTR, W.LPCWSTR, Q, D, V, D)
sym_cleanup = api(DBG, "SymCleanup", W.BOOL, H)
sym_options = api(DBG, "SymSetOptions", D, D)
symbol_at = api(DBG, "SymFromAddr", W.BOOL, H, Q, P(Q), V)
unwind = api(DBG, "StackWalk64", W.BOOL, D, H, H, V, V, V, V, V, V)
process_id = api(KERNEL, "GetProcessId", D, H)
wait_handle = api(KERNEL, "WaitForSingleObject", D, H, D)
terminate = api(KERNEL, "TerminateProcess", W.BOOL, H, W.UINT)

class ThreadEntry(C.Structure):
    _fields_ = [("exit_status", D), ("teb", V), ("pid", D), ("tid", D),
                ("affinity", C.c_size_t), ("priority", C.c_int), ("base_priority", C.c_int),
                ("last_arg", V), ("syscall", W.WORD), ("created", W.FILETIME),
                ("exited", W.FILETIME), ("kernel", W.FILETIME), ("user", W.FILETIME),
                ("start", V), ("captured", W.FILETIME), ("flags", D), ("suspend", W.WORD),
                ("size", W.WORD), ("context", V)]

class Address(C.Structure):
    _fields_ = [("offset", Q), ("segment", W.WORD), ("mode", C.c_int)]

class StackFrame(C.Structure):
    _fields_ = [("pc", Address), ("ret", Address), ("frame", Address), ("stack", Address),
                ("backing", Address), ("function", V), ("params", Q * 4),
                ("far", W.BOOL), ("virtual", W.BOOL), ("reserved", Q * 3),
                ("kdhelp", C.c_ubyte * 128)]

class Symbol(C.Structure):
    _fields_ = [("size", D), ("type_index", D), ("reserved", Q * 2), ("index", D),
                ("length", D), ("base", Q), ("flags", D), ("value", Q), ("address", Q),
                ("register", D), ("scope", D), ("tag", D), ("name_length", D),
                ("name_capacity", D), ("name", C.c_char * 1)]

def checked_status(code, action):
    if code:
        raise OSError(code, action + ": " + C.FormatError(code))

def filetime(value):
    return value.dwLowDateTime | value.dwHighDateTime << 32

def release_snapshot(snapshot, original_pid, lifecycle):
    disposition=pss_free(current(),snapshot)
    lifecycle['pss_free_status']=disposition
    checked_status(disposition,"PssFreeSnapshot")
    if 'clone_pid' not in lifecycle:
        return
    # A zero-thread process can outlive PssFreeSnapshot if another process holds
    # a handle. Dispose only the VA clone whose identity came from this snapshot.
    pid=lifecycle['clone_pid']
    if pid==original_pid or not pid:
        raise ValueError("Invalid VA clone identity")
    guard=open_proc(0x1000|0x100000|0x0001,False,pid)
    if not guard:
        error=C.get_last_error()
        if error in (87,1168):
            lifecycle['after_free']='gone'
            return
        raise C.WinError(error)
    try:
        if time_id(guard)!=lifecycle['clone_creation_filetime']:
            lifecycle['after_free']='original_clone_gone_pid_reused'
            return
        if wait_handle(guard,0)==258:
            lifecycle['after_free']='clone_remained'
            require(terminate(guard,0))
        else:
            lifecycle['after_free']='already_signaled'
        lifecycle['wait_for_exit']=wait_handle(guard,2000)
        if lifecycle['wait_for_exit']!=0:
            raise RuntimeError("VA clone failed to signal exit")
    finally:
        close(guard)

def acquire(pid, expected_creation, expected_image, allow_va_clone=True):
    # The context-only sampler needs query and read access. A VA clone also needs PROCESS_CREATE_PROCESS.
    process = open_proc(0x0400 | 0x0010 | (0x0080 if allow_va_clone else 0), False, pid)
    require(process)
    try:
        name = C.create_unicode_buffer(32768)
        length = D(len(name))
        require(image_name(process, 0, name, C.byref(length)))
        if (Path(name.value).name.casefold() != expected_image.casefold()
                or time_id(process) != expected_creation or not is_active(exit_proc, process)):
            raise ValueError("Bound process identity has changed")
        return process
    except BaseException:
        close(process)
        raise

def describe(memory, pc, images):
    result = {"module": None}
    for image in images:
        if image["base"] <= pc < image["base"] + image["size"]:
            result = {"module": image["name"], "rva": hex(pc - image["base"])}
            break
    if result["module"]:
        data = C.create_string_buffer(C.sizeof(Symbol) + 512)
        info = Symbol.from_buffer(data)
        info.size, info.name_capacity = C.sizeof(Symbol), 512
        distance = Q()
        if symbol_at(memory, pc, C.byref(distance), data) and info.name_length:
            label = C.string_at(C.addressof(data) + Symbol.name.offset, info.name_length)
            result.update(nearest_symbol=label.decode("utf8","replace"), symbol_offset=distance.value)
    return result

def trace_thread(memory, thread, images, reader=None):
    # Fixed offsets below are x64 WinNT CONTEXT Rsp, Rbp, Rip. Never persist register contents.
    if thread.size < 256 or not thread.context:
        return []
    backing = C.create_string_buffer(thread.size+15)
    aligned = (C.addressof(backing)+15) & ~15
    C.memmove(aligned,thread.context,thread.size)
    ctx = (C.c_ubyte*thread.size).from_address(aligned)
    sp, bp = struct.unpack_from("<QQ",ctx,152)
    pc, = struct.unpack_from("<Q",ctx,248)
    frame = StackFrame()
    frame.pc = Address(pc, 0, 3)
    frame.frame = Address(bp, 0, 3)
    frame.stack = Address(sp, 0, 3)
    result = [describe(memory, pc, images)]
    thread_handle=open_thread(0x0800,False,thread.tid)
    if not thread_handle:
        return result
    try:
        if owner(thread_handle)!=thread.pid or time_id(thread_handle,thread_times)!=filetime(thread.created):
            return result
        seen = {(pc,sp)}
        for index in range(40):
            if not unwind(0x8664,memory,thread_handle,C.byref(frame),ctx,reader,
                          C.cast(DBG.SymFunctionTableAccess64,V),C.cast(DBG.SymGetModuleBase64,V),None):
                break
            key = (frame.pc.offset,frame.stack.offset)
            if not key[0] or not key[1]:
                break
            if key in seen:
                if index==0:
                    continue
                break
            result.append(describe(memory,key[0],images))
            seen.add(key)
    finally:
        close(thread_handle)
    return result

def capture(process, pid, selected, images, cpu_baseline=None):
    """Return code locations only. The transient COW view makes all unwinds consistent."""
    assert C.sizeof(V)==8 and C.sizeof(Symbol)==88 and ThreadEntry.context.offset==112
    start=time.perf_counter()
    lifecycle={}
    with ExitStack() as cleanup:
        snapshot=H()
        checked_status(pss_capture(process,0x00000001 | 0x80 | 0x100,0x100003,C.byref(snapshot)),
                       "PssCaptureSnapshot")
        sampled=time.perf_counter()
        cleanup.callback(release_snapshot,snapshot,pid,lifecycle)
        clone=H()
        checked_status(pss_query(snapshot,1,C.byref(clone),C.sizeof(clone)),"PssQuerySnapshot")
        clone_pid=process_id(clone)
        if not clone_pid or clone_pid==pid:
            raise ValueError("Expected an independent VA clone")
        lifecycle.update(clone_pid=clone_pid,clone_creation_filetime=time_id(clone))
        # Empty explicit search directory, no server, and no automatic dialogs or symbol prompts.
        sym_options(0x4 | 0x200 | 0x2000 | 0x80000)
        require(sym_init(clone, str(Path(__file__).parent),False))
        cleanup.callback(sym_cleanup,clone)
        for image in images:
            sym_load(clone,None,image['path'],None,image['base'],image['size'],None,0)
        marker=H()
        checked_status(marker_new(None,C.byref(marker)),"PssWalkMarkerCreate")
        cleanup.callback(marker_free,marker)
        entries=[]
        while True:
            entry=ThreadEntry()
            status=pss_walk(snapshot,3,marker,C.byref(entry),C.sizeof(entry))
            if status==259:
                break
            checked_status(status,"PssWalkSnapshot")
            if entry.pid!=pid:
                raise ValueError("Foreign thread")
            entries.append(entry)
        chosen=dict(selected)
        if cpu_baseline is not None:
            earliest=min(entries,key=lambda entry:filetime(entry.created))
            chosen.setdefault(earliest.tid,"initial_thread")
            active=[]
            for entry in entries:
                if entry.tid in cpu_baseline:
                    delta=filetime(entry.user)+filetime(entry.kernel)-cpu_baseline[entry.tid]
                    if delta>0:
                        active.append((delta,entry.tid))
            for _,tid in sorted(active,reverse=True)[:6]:
                chosen.setdefault(tid,"recent_cpu")
        threads=[]
        for entry in entries:
            if entry.tid not in chosen:
                continue
            threads.append(dict(tid=entry.tid,thread_created=filetime(entry.created),
                                role=chosen[entry.tid],user_100ns=filetime(entry.user),
                                kernel_100ns=filetime(entry.kernel),frames=trace_thread(clone,entry,images)))
    return dict(pid=pid,before_qpc=start,after_capture_qpc=sampled,after_release_qpc=time.perf_counter(),
                capture_ms=(sampled-start)*1000,threads=threads,lifecycle=lifecycle)

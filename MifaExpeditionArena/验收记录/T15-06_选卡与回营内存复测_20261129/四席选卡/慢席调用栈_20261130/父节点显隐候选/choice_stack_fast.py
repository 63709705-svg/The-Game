"""On-demand Windows thread-context snapshots and consistency-checked bounded native stacks."""
import ctypes as C
from ctypes import wintypes as W
from contextlib import ExitStack
from functools import lru_cache
import hashlib
from pathlib import Path
import struct
import time

from choice_stack_snapshot import (D,DBG,H,KERNEL,Q,V,ThreadEntry,api,checked_status,current,describe,
    filetime,marker_free,marker_new,modules,pss_capture,pss_free,pss_walk,require,sym_cleanup,
    sym_init,sym_load,sym_options,trace_thread)
from choice_texture_reservation import reservation

read_mem=api(KERNEL,'ReadProcessMemory',W.BOOL,H,V,V,C.c_size_t,C.POINTER(C.c_size_t))
Reader=C.WINFUNCTYPE(W.BOOL,H,Q,V,D,C.POINTER(D))
SymbolCallback=C.WINFUNCTYPE(W.BOOL,H,W.ULONG,Q,Q)
register_callback=api(DBG,'SymRegisterCallback64',W.BOOL,H,SymbolCallback,Q)
active_readers={}
TEXTURE_ENGINE_SHA256='e0ea7374ebf15da0c45bf7572b66b8b60f9c988035ed1a065a2e22b0f920d6ed'
TEXTURE_CLEAR_RVA=0x329e6b9

@lru_cache(maxsize=2)
def engine_matches(path):
    with Path(path).open('rb') as image:
        return hashlib.file_digest(image,'sha256').hexdigest()==TEXTURE_ENGINE_SHA256

def texture_clear_counts(context,pc,verified_pc):
    if verified_pc is None or pc!=verified_pc:
        return None
    # Windows x64 CONTEXT. Only this verified REP STOSB uses these registers as sizes and fill.
    return {'rcx_remaining_bytes':struct.unpack_from('<Q',context,128)[0],
            'r8_input_bytes':struct.unpack_from('<Q',context,184)[0], 'al_fill_byte':context[120],
            'destination_page_offset':struct.unpack_from('<H',context,176)[0]&0xfff}

class SymbolRead(C.Structure):
    _fields_=[('addr',Q),('buf',V),('size',D),('read',C.POINTER(D))]

@SymbolCallback
def symbol_callback(process,action,data,unused):
    if action!=6 or not data or process not in active_readers:return 0
    request=SymbolRead.from_address(data)
    return active_readers[process](process,request.addr,request.buf,request.size,request.read)

def prepare(process,images):
    for image in images:
        if image['name'].lower()=='game_x64h.exe':engine_matches(image['path'])
    sym_options(0x4|0x200|0x2000|0x80000)
    require(sym_init(process,str(Path(__file__).parent),False))
    try:
        require(register_callback(process,symbol_callback,0))
        for img in images:
            sym_load(process,None,img['path'],None,img['base'],img['size'],None,0)
    except BaseException:
        sym_cleanup(process)
        raise

def bounded_stack(process,sp):
    # Stop at the first unreadable page. No bytes from either read are persisted.
    chunks=[];total=0
    while total<8192:
        n=min(4096-(sp+total)%4096,8192-total)
        buf=C.create_string_buffer(n);got=C.c_size_t()
        if not read_mem(process,sp+total,buf,n,C.byref(got)) or got.value!=n:break
        chunks.append(buf.raw);total+=n
    return b''.join(chunks)

def contexts(process,pid,selected):
    seen={};start=time.perf_counter()
    with ExitStack() as cleanup:
        snap=H()
        checked_status(pss_capture(process,0x80|0x100,0x100003,C.byref(snap)),'PssCaptureSnapshot(contexts)')
        taken=time.perf_counter()
        cleanup.callback(lambda:checked_status(pss_free(current(),snap),'PssFreeSnapshot(contexts)'))
        marker=H()
        checked_status(marker_new(None,C.byref(marker)),'PssWalkMarkerCreate')
        cleanup.callback(marker_free,marker)
        while True:
            ent=ThreadEntry()
            code=pss_walk(snap,3,marker,C.byref(ent),C.sizeof(ent))
            if code==259:break
            checked_status(code,'PssWalkSnapshot')
            if ent.pid!=pid:raise ValueError('Foreign thread in a bound snapshot')
            if ent.tid not in selected or ent.size<256 or not ent.context:continue
            born,role=selected[ent.tid]
            if filetime(ent.created)!=born:continue
            data=C.string_at(ent.context,ent.size)
            sp,=struct.unpack_from('<Q',data,152);pc,=struct.unpack_from('<Q',data,248)
            seen[ent.tid]=(ent,data,sp,pc)
    return start,taken,time.perf_counter(),seen

def fast_capture(process,pid,selected,images):
    a,b,done,first=contexts(process,pid,selected)
    copied={tid:bounded_stack(process,sp) for tid,(_,_,sp,_) in first.items()}
    c,d,done2,second=contexts(process,pid,selected)
    second_bytes={tid:bounded_stack(process,sp) for tid,(_,_,sp,_) in second.items() if tid in first}
    reads_done=time.perf_counter()
    threads=[]
    target=next((m['base']+TEXTURE_CLEAR_RVA for m in images
                 if m['name'].lower()=='game_x64h.exe' and engine_matches(m['path'])),None)
    reservations={}
    for tid,(_,ctx,_,pc) in first.items():
        later=second.get(tid)
        meta=reservation(process,ctx,pc,later[1] if later else None,later[3] if later else None,target)
        if meta:
            meta['after_second_walk_ms']=round((meta['begin_qpc']-done2)*1000,4)
            reservations[tid]=meta
    for tid,(ent,ctx,sp,pc) in first.items():
        later=second.get(tid);buf=copied[tid]
        same_sp=bool(later and sp==later[2])
        same_pc=bool(later and pc==later[3])
        stable=bool(later and len(buf)>=32 and buf==second_bytes.get(tid))
        entry=dict(tid=tid,role=selected[tid][1],thread_created=selected[tid][0],same_sp=same_sp,
                   same_pc=same_pc,identical_bounded_stack=stable,stack_bytes_checked=len(buf),
                   first_kernel_100ns=filetime(ent.kernel),first_user_100ns=filetime(ent.user),
                   second_kernel_100ns=filetime(later[0].kernel) if later else None,
                   second_user_100ns=filetime(later[0].user) if later else None,
                   first_pc=describe(process,pc,images),second_pc=describe(process,later[3],images) if later else None)
        first_counts=texture_clear_counts(ctx,pc,target)
        second_counts=texture_clear_counts(later[1],later[3],target) if later else None
        if first_counts is not None or second_counts is not None:
            entry['texture_clear_counts']={'first':first_counts,'second':second_counts,
                'minimum_sample_separation_ms':round((c-b)*1000,4),
                'maximum_sample_separation_ms':round((d-a)*1000,4)}
        if tid in reservations:
            entry['texture_reservation']=reservations[tid]
        if same_sp and same_pc and stable:
            @Reader
            def reader(_,address,dest,n,actual):
                actual[0]=0
                if sp<=address and address+n<=sp+len(buf):
                    C.memmove(dest,buf[address-sp:address-sp+n],n);actual[0]=n;return 1
                if not any(m['base']<=address and address+n<=m['base']+m['size'] for m in images):return 0
                got=C.c_size_t()
                if not read_mem(process,address,dest,n,C.byref(got)) or got.value!=n:return 0
                actual[0]=n;return 1
            backing=C.create_string_buffer(ctx);ent.context=C.addressof(backing)
            active_readers[process]=reader
            try:
                frames=trace_thread(process,ent,images,reader)
            finally:
                active_readers.pop(process,None)
            clean=[]
            for frame in frames:
                if not frame.get('module'):break
                clean.append(frame)
            entry['frames']=clean
            entry['stack_status']='verified_two_contexts_and_bytes' if len(clean)>1 else 'leaf_only'
        else:
            entry.update(frames=[entry['first_pc']],stack_status='leaf_only_changed_or_unreadable')
        threads.append(entry)
    return dict(method='two_thread_context_snapshots_no_va_clone',pid=pid,before_qpc=a,after_capture_qpc=b,
                first_walk_done_qpc=done,second_begin_qpc=c,second_capture_end_qpc=d,second_walk_done_qpc=done2,
                stable_reads_end_qpc=reads_done,after_release_qpc=time.perf_counter(),capture_ms=(b-a)*1000,
                second_capture_ms=(d-c)*1000,threads=threads)

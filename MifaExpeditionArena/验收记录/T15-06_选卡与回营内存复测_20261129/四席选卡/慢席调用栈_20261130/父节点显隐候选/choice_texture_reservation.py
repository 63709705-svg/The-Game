"""Query only the reservation for an in-flight, engine-verified texture clear."""
import ctypes as C
from ctypes import wintypes as W
import struct
import time


class MemoryRegion(C.Structure):
    _fields_=[('base',C.c_void_p),('allocation',C.c_void_p),('allocation_protect',W.DWORD),
              ('partition',W.WORD),('size',C.c_size_t),('state',W.DWORD),('protect',W.DWORD),('kind',W.DWORD)]


assert C.sizeof(MemoryRegion)==48
query=C.WinDLL('kernel32',use_last_error=True).VirtualQueryEx
query.argtypes=[W.HANDLE,C.c_void_p,C.POINTER(MemoryRegion),C.c_size_t]
query.restype=C.c_size_t
COMMIT,RESERVE=0x1000,0x2000
KIND={0x20000:'MEM_PRIVATE',0x40000:'MEM_MAPPED',0x1000000:'MEM_IMAGE'}
STATE={COMMIT:'MEM_COMMIT',RESERVE:'MEM_RESERVE'}
CAPACITIES={0xfd0000:'15.8125 MiB',0x2000000:'32 MiB'}
SIZES={4<<20,8<<20}


def clear_span(context,pc,verified_pc):
    if verified_pc is None or pc!=verified_pc or context[120]!=0:
        return None
    remaining=struct.unpack_from('<Q',context,128)[0]
    current,length=struct.unpack_from('<QQ',context,176)
    if length not in SIZES or remaining>length:
        return None
    start=current-(length-remaining)
    if start<=0 or start+length>1<<64:
        return None
    return start,current,length,remaining


def reservation(process,first_context,first_pc,second_context,second_pc,verified_pc):
    first=clear_span(first_context,first_pc,verified_pc)
    second=clear_span(second_context,second_pc,verified_pc) if second_context else None
    if first is None and second is None:
        return None
    started=time.perf_counter()
    result={'after_snapshots':True,'begin_qpc':started,'query_calls':0}
    def region(address):
        m=MemoryRegion()
        result['query_calls']+=1
        if query(process,address,C.byref(m),C.sizeof(m))!=C.sizeof(m):
            raise OSError(C.get_last_error(),'VirtualQueryEx')
        return m
    def inspect():
        # For two observations of different fills, the first is too old to describe as the second.
        if first and second and (first[0],first[2])!=(second[0],second[2]):
            return 'sampled_spans_differ'
        start,current,length,remaining=second or first
        result.update(sample='second' if second else 'first',start_page_offset=start%4096,
                      last_byte_page_offset=(start+length-1)%4096,remaining_at_selected_sample=remaining,
                      current_page_offset=current%4096,current_on_page_boundary=(current%4096==0))
        if not remaining:
            return 'destination_is_one_past_buffer'
        last=start+length-1
        probes=[region(x) for x in (start,current,last)]
        if any(m.state not in STATE or not m.allocation for m in probes):
            return 'span_unallocated_at_query_time'
        allocation=probes[0].allocation
        if any(m.allocation!=allocation for m in probes[1:]):
            return 'span_crosses_reservations'
        if any(m.kind not in (0x20000,0x40000) for m in probes):
            return 'allocation_type_outside_private_or_mapped'
        result['start_current_last_same_reservation']=True
        result['sample_page_states']=[{'state':STATE[m.state],'type':KIND.get(m.kind,'other'),
                                       'protect':m.protect} for m in probes]
        cursor=allocation
        committed=0
        segments=[]
        while True:
            if result['query_calls']>=512 or time.perf_counter()-started>.010:
                return 'enumeration_limit'
            m=region(cursor)
            if m.allocation!=allocation:
                break
            if m.base!=cursor or m.size==0 or m.state not in STATE:
                return 'region_changed_during_enumeration'
            segments.append({'state':STATE[m.state],'type':KIND.get(m.kind,'other'),
                             'bytes':m.size,'protect':m.protect,'allocation_protect':m.allocation_protect})
            if m.state==COMMIT:committed+=m.size
            cursor+=m.size
        if cursor<=last or not segments:
            return 'reservation_changed_during_enumeration'
        for address,baseline in zip((start,current,last),probes):
            again=region(address)
            if (again.allocation,again.base,again.size,again.state,again.kind,again.protect)!=(
                    allocation,baseline.base,baseline.size,baseline.state,baseline.kind,baseline.protect):
                return 'span_changed_during_enumeration'
        capacity=cursor-allocation
        result.update(reservation_bytes=capacity,committed_bytes=committed,segments=segments,
                      capacity_group=CAPACITIES.get(capacity,'other'))
        return 'verified_at_query_time'
    try:
        result['status']=inspect()
    except OSError as exc:
        result.update(status='query_failed',winerror=exc.errno)
    ended=time.perf_counter()
    result.update(end_qpc=ended,query_ms=round((ended-started)*1000,4))
    return result

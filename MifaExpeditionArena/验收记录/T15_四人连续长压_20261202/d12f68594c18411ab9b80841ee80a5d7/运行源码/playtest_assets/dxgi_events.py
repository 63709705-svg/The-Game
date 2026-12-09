"""Read the original QPC from an EVENT_RECORD consumer of our DXGI ETL."""
import ctypes as ct
from ctypes import wintypes as wt
import struct
import uuid


class Header(ct.Structure):
    _fields_=[("size",ct.c_ushort),("type",ct.c_ushort),("flags",ct.c_ushort),("property",ct.c_ushort),
              ("tid",wt.ULONG),("pid",wt.ULONG),("qpc",ct.c_longlong),("provider",ct.c_ubyte*16),
              ("event_id",ct.c_ushort),("descriptor_other",ct.c_ubyte*14),("cpu",ct.c_ulonglong),
              ("activity",ct.c_ubyte*16)]


class Record(ct.Structure):
    _fields_=[("header",Header),("buffer_context",wt.ULONG),("extension_count",ct.c_ushort),
              ("length",ct.c_ushort),("extended",ct.c_void_p),("payload",ct.c_void_p),("context",ct.c_void_p)]


Callback=ct.WINFUNCTYPE(None,ct.POINTER(Record))


class Logfile(ct.Structure):
    # EVENT_TRACE_LOGFILEW contains an EVENT_TRACE and TRACE_LOGFILE_HEADER.
    # OpenTrace fills these output structures; the consumer needs only the callback.
    _fields_=[("file",wt.LPWSTR),("logger",wt.LPWSTR),("now",ct.c_longlong),("read",wt.ULONG),
              ("mode",wt.ULONG),("current_event",ct.c_byte*88),("file_header",ct.c_byte*280),
              ("buffer_callback",ct.c_void_p),("size",wt.ULONG),("filled",wt.ULONG),("lost",wt.ULONG),
              ("callback",Callback),("kernel",wt.ULONG),("ctx",ct.c_void_p)]


def consume_records(path,callback):
    assert ct.sizeof(Logfile)==448 and ct.sizeof(Record)==112
    adv=ct.WinDLL("advapi32",use_last_error=True)
    adv.OpenTraceW.argtypes=[ct.POINTER(Logfile)]
    adv.OpenTraceW.restype=ct.c_ulonglong
    adv.ProcessTrace.argtypes=[ct.POINTER(ct.c_ulonglong),wt.ULONG,ct.c_void_p,ct.c_void_p]
    adv.CloseTrace.argtypes=[ct.c_ulonglong]
    log=Logfile(file=str(path.resolve()),mode=0x10001000,callback=callback)
    handle=ct.c_ulonglong(adv.OpenTraceW(ct.byref(log)))
    if handle.value==2**64-1:
        raise ct.WinError(ct.get_last_error())
    try:
        status=adv.ProcessTrace(ct.byref(handle),1,None,None)
        if status:
            raise ct.WinError(status)
        # TRACE_LOGFILE_HEADER.PerfFreq, after BootTime in the 280-byte Win64 header.
        return struct.unpack_from("<q",bytes(log.file_header),256)[0]
    finally:
        adv.CloseTrace(handle)

def qpc_events(path, include_frequency=False):
    provider=uuid.UUID("ca11c036-0102-4a2d-a6ad-f03cfed5d3c9").bytes_le
    records=[]
    unexpected=[]
    @Callback
    def append(raw):
        event=raw.contents
        head=event.header
        if bytes(head.provider)!=provider or head.event_id in (10,11,12,45,46):
            return  # ETL header and clock calibration metadata
        if head.event_id in (42,55) and event.length>=16:
            chain,flags,sync=struct.unpack("<QII",ct.string_at(event.payload,16))
            data={"pIDXGISwapChain":hex(chain),"SyncInterval":sync,"Flags":flags}
        elif head.event_id in (43,56) and event.length>=4:
            data={"Result":str(struct.unpack("<I",ct.string_at(event.payload,4))[0])}
        else:
            unexpected.append((head.event_id,event.length))
            return
        records.append((head.qpc,head.pid,head.tid,head.event_id,data))
    frequency = consume_records(path,append)
    if unexpected or not records:
        raise ValueError(f"Unexpected native DXGI trace: {unexpected[:3]}, records={len(records)}")
    return (records, frequency) if include_frequency else records

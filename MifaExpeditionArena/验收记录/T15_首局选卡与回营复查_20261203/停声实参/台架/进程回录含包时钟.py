"""Capture PCM from one playtest process tree with Windows process loopback."""
import argparse
import ctypes as c
from ctypes import wintypes as w
import json
from pathlib import Path
import threading
import time
from uuid import UUID
import wave

ptr = c.c_void_p
pp = c.POINTER(ptr)
hr = c.c_long
method = c.WINFUNCTYPE
RATE = 44100


def guid(value):
    return (c.c_ubyte * 16).from_buffer_copy(UUID(value).bytes_le)


def call(obj, slot, args, *values):
    table = c.cast(obj, c.POINTER(pp))[0]
    return method(hr, ptr, *args)(table[slot])(obj, *values)


def check(result, operation):
    if result < 0:
        raise OSError(f"{operation}: HRESULT 0x{result & 0xffffffff:08x}")


def activate(pid):
    class Blob(c.Structure):
        _fields_ = [("size", w.DWORD), ("data", ptr)]

    class Variant(c.Structure):
        _fields_ = [("type", w.WORD), ("reserved", w.WORD*3), ("blob", Blob)]

    args = (w.DWORD*3)(1, pid, 0)  # PROCESS_LOOPBACK, include this PID tree
    variant = Variant(65, (w.WORD*3)(), Blob(c.sizeof(args), c.addressof(args)))
    completion = threading.Event()
    result, interface = hr(-1), ptr()
    supported = {bytes(guid(s)) for s in (
        "00000000-0000-0000-C000-000000000046", "94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90",
        "41D949AB-9862-444A-80F6-C261334DA5EB")}

    @method(hr, ptr, ptr, pp)
    def query(self, iid, out):
        if c.string_at(iid,16) in supported:
            out[0] = self
            return 0
        out[0] = None
        return -2147467262

    @method(w.ULONG, ptr)
    def ref(self):
        return 2

    @method(hr, ptr, ptr)
    def finished(self, op):
        code = call(op, 3, [c.POINTER(hr), pp], c.byref(result), c.byref(interface))
        if code < 0:
            result.value = code
        completion.set()
        return 0

    table = (ptr*4)(*(c.cast(v,ptr).value for v in (query,ref,ref,finished)))
    owner = ptr(c.addressof(table))
    op = ptr()
    fn = c.windll.mmdevapi.ActivateAudioInterfaceAsync
    fn.argtypes = [w.LPCWSTR,ptr,ptr,ptr,pp]
    check(fn("VAD\\Process_Loopback",c.byref(guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")),
             c.byref(variant),c.byref(owner),c.byref(op)), "ActivateAudioInterfaceAsync")
    if not completion.wait(8):
        raise TimeoutError("Audio activation timed out")
    check(result.value, "ActivateCompleted")
    call(op, 2, [])
    return interface


def record(pid, wav, seconds, stop):
    c.windll.ole32.CoInitializeEx(None, 0)
    client = activate(pid)
    # WAVEFORMATEX (PCM, stereo s16). The Windows SDK uses a packed layout.
    import struct
    fmt = c.create_string_buffer(struct.pack("<HHIIHHH",1,2,RATE,RATE*4,4,16,0))
    check(call(client,3,[w.DWORD,w.DWORD,c.c_int64,c.c_int64,ptr,ptr],
               0,0x80020000,200000,0,fmt,None),"IAudioClient.Initialize")
    capture = ptr()
    check(call(client,14,[ptr,pp],c.byref(guid("C8ADBD64-E71E-48A0-A4DE-185C395CD317")),
               c.byref(capture)),"GetService")
    first_qpc = last_qpc = None
    anomalies = []
    frames_written = discontinuities = peak = 0
    check(call(client,10,[]),"IAudioClient.Start")
    started = time.perf_counter()
    with wave.open(str(wav),"wb") as out:
        out.setparams((2,2,RATE,0,"NONE","not compressed"))
        while time.perf_counter()-started < seconds and not (stop and stop.exists()):
            size = w.UINT()
            check(call(capture,5,[c.POINTER(w.UINT)],c.byref(size)),"GetNextPacketSize")
            if not size.value:
                time.sleep(.004)
                continue
            data,n,flags,device,qpc = ptr(), w.UINT(), w.DWORD(), c.c_uint64(), c.c_uint64()
            check(call(capture,3,[pp,c.POINTER(w.UINT),c.POINTER(w.DWORD),c.POINTER(c.c_uint64),c.POINTER(c.c_uint64)],
                       c.byref(data),c.byref(n),c.byref(flags),c.byref(device),c.byref(qpc)),"GetBuffer")
            payload = bytes(n.value*4) if flags.value & 2 else c.string_at(data,n.value*4)
            check(call(capture,4,[w.UINT],n.value),"ReleaseBuffer")
            stamp = qpc.value/10000000 if qpc.value else time.perf_counter()-n.value/RATE
            if first_qpc is None:
                first_qpc = stamp
            last_qpc = stamp
            delta = round((stamp-first_qpc)*RATE)-frames_written
            if abs(delta)>RATE//100 or flags.value & 5 or not qpc.value:
                anomalies.append(dict(time=stamp-first_qpc, frames_before=frames_written, delta=delta, frames=n.value, flags=flags.value, qpc_from_device=bool(qpc.value)))
            if delta>RATE//100:
                out.writeframesraw(bytes(delta*4))
                frames_written += delta
                discontinuities += 1
            out.writeframesraw(payload)
            frames_written += n.value
            if data and not flags.value & 2:
                samples = memoryview(payload).cast("h")
                peak = max(peak,max(samples),-min(samples))
    call(client,11,[])
    call(capture,2,[])
    call(client,2,[])
    summary = dict(pid=pid, rate=RATE, first_qpc=first_qpc, first_wall=(time.time()-time.perf_counter()+first_qpc) if first_qpc else None, last_packet_qpc=last_qpc, frames=frames_written,
                   length=frames_written/RATE, peak=peak, inserted_silent_gaps=discontinuities, packet_anomalies=anomalies)
    wav.with_suffix(".json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print(json.dumps(summary),flush=True)
    if not frames_written or not peak:
        raise RuntimeError("No audible output from the selected process")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pid",type=int)
    parser.add_argument("wav",type=Path)
    parser.add_argument("--seconds",type=float,default=800)
    parser.add_argument("--stop",type=Path)
    args=parser.parse_args()
    record(args.pid,args.wav,args.seconds,args.stop)

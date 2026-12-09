"""Only the four verified Y3 processes can produce D3D11 resource events in this session."""
import argparse
import bisect
from collections import Counter
from contextlib import ExitStack
import ctypes as C
from ctypes import wintypes as W
import csv
import json
from pathlib import Path
import re
import struct
import sys
import time
import uuid

ROOT=Path.cwd().resolve()
PROJECT=ROOT/"MifaExpeditionArena"
sys.path.insert(0,str(PROJECT/"playtest_assets"))
from frame_dxgi import Filter, Guid, Parameters, Properties
from dxgi_events import Callback, Logfile, Record
from performance_memory import creation_filetime,open_process,close_handle,kernel,exit_code,PROCESS_QUERY_LIMITED_INFORMATION

GUID=uuid.UUID("db6f6ddb-ac77-4e88-8253-819df9bbf140")
TASKS={6:"Buffer.create",7:"Buffer.destroy",9:"Texture1D.create",10:"Texture1D.destroy",
       12:"Texture2D.create",13:"Texture2D.destroy",15:"Texture3D.create",16:"Texture3D.destroy",
       1714:"OfferResources.enter",1715:"OfferResources.return",1716:"ReclaimResources.enter",
       1717:"ReclaimResources.return",1804:"Trim.enter",1805:"Trim.return"}
KEYWORDS=0x4000000000000006  # locally verified manifest: Resources=4, Devices=2, API-call channel bit 62
PID_FILTER,ID_FILTER=0x80000004,0x80000200
ADV=C.WinDLL("advapi32",use_last_error=True)
def api(dll,name,result,*args):
    f=getattr(dll,name);f.argtypes=list(args);f.restype=result
    return f
def status(code):
    if code:raise C.WinError(code)

Q64=C.c_uint64
ptr=C.c_void_p
begin=api(ADV,"StartTraceW",W.ULONG,C.POINTER(Q64),W.LPCWSTR,ptr)
end=api(ADV,"ControlTraceW",W.ULONG,Q64,W.LPCWSTR,ptr,W.ULONG)
enable=api(ADV,"EnableTraceEx2",W.ULONG,Q64,C.POINTER(Guid),W.ULONG,W.BYTE,Q64,Q64,W.ULONG,C.POINTER(Parameters))
open_trace=api(ADV,"OpenTraceW",Q64,C.POINTER(Logfile))
process_trace=api(ADV,"ProcessTrace",W.ULONG,C.POINTER(Q64),W.ULONG,ptr,ptr)
close_trace=api(ADV,"CloseTrace",W.ULONG,Q64)
image_name=api(kernel,"QueryFullProcessImageNameW",W.BOOL,W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD))
qfrequency=api(kernel,"QueryPerformanceFrequency",W.BOOL,C.POINTER(C.c_longlong))
class Module(C.Structure):
    _fields_=[("size",W.DWORD),("module_id",W.DWORD),("pid",W.DWORD),("global_count",W.DWORD),("process_count",W.DWORD),("base",ptr),("image_size",W.DWORD),("handle",W.HMODULE),("name",W.WCHAR*256),("path",W.WCHAR*260)]
snap=api(kernel,"CreateToolhelp32Snapshot",W.HANDLE,W.DWORD,W.DWORD)
first=api(kernel,"Module32FirstW",W.BOOL,W.HANDLE,C.POINTER(Module))
next_module=api(kernel,"Module32NextW",W.BOOL,W.HANDLE,C.POINTER(Module))

def require(ok,msg):
    if not ok: raise ValueError(msg)

def snapshot(pid):
    # Only the target's published module map. No VM_READ, remote assertions, target suspension or remote writes.
    for _ in range(4):
        handle=snap(0x8|0x10,pid)
        if handle!=C.c_void_p(-1).value:break
        if C.get_last_error()!=24:return {}
    else:return {}
    item=Module(size=C.sizeof(Module)); result={}
    try:
        ok=first(handle,C.byref(item))
        while ok:
            if item.pid==pid and item.base and item.image_size:
                result[int(item.base)]=(int(item.image_size),item.name)
            ok=next_module(handle,C.byref(item))
        return result
    finally:close_handle(handle)

def make_filters(pids):
    require(len(set(pids))==len(pids)==4 and all(i>0 for i in pids),"four distinct live PIDs required")
    ids=list(TASKS)
    # EVENT_FILTER_EVENT_ID: BOOLEAN FilterIn, UCHAR Reserved, USHORT Count, USHORT Events[].
    blob=struct.pack("<BBH"+"H"*len(ids),1,0,len(ids),*ids)
    ids_buffer=C.create_string_buffer(blob,len(blob))
    pid_buffer=(W.ULONG*4)(*pids)
    filters=(Filter*2)(Filter(C.addressof(pid_buffer),C.sizeof(pid_buffer),PID_FILTER),
                         Filter(C.addressof(ids_buffer),len(blob),ID_FILTER))
    return pid_buffer,ids_buffer,filters

def start_params(name,target):
    raw=C.create_string_buffer(C.sizeof(Properties)+4096)
    p=Properties.from_buffer(raw)
    p.Wnode.BufferSize=len(raw);p.Wnode.ClientContext=1;p.Wnode.Flags=0x20000
    p.BufferSize,p.MinimumBuffers,p.MaximumBuffers=64,4,32
    p.MaximumFileSize=32;p.LogFileMode=1;p.FlushTimer=1
    p.LoggerNameOffset=C.sizeof(Properties);p.LogFileNameOffset=p.LoggerNameOffset+256
    for text,offset in ((name,p.LoggerNameOffset),(str(target),p.LogFileNameOffset)):
        data=(text+"\x00").encode("utf-16le")
        require(offset+len(data)<=len(raw),"trace filename too long")
        C.memmove(C.addressof(raw)+offset,data,len(data))
    return raw,p

def decode(path,out,seats,maps,ticks):
    freq=C.c_longlong()
    require(qfrequency(C.byref(freq)) and freq.value>0,"QPC frequency unavailable")
    stable={pid:sorted(m) for pid,m in maps.items()}; errors=[];counts=Counter()
    inside_count=with_stack=matched_frames=0
    observed={pid:[None,None] for pid in seats}
    def label(pid,addr):
        nonlocal matched_frames
        bases=stable[pid];i=bisect.bisect_right(bases,addr)-1
        if i>=0:
            base=bases[i];size,name=maps[pid][base]
            if addr<base+size:
                matched_frames+=1;return f"{name}+0x{addr-base:x}"
        return "unmapped"  # map changes, other bitness or kernel addresses are intentionally unresolved
    with out.open("x",encoding="utf-8",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow(["qpc_s","seat","pid","tid","event_id","task","width","height","depth","format","source_stack"])
        @Callback
        def consume(ptr_rec):
            nonlocal with_stack,inside_count
            try:
                rec=ptr_rec.contents;h=rec.header
                if bytes(h.provider)!=GUID.bytes_le:return
                if h.pid not in seats or h.event_id not in TASKS:
                    if not errors:errors.append("source/provider filter mismatch")
                    return
                counts[f"{seats[h.pid]}/{h.event_id}"]+=1
                qpc_s=h.qpc/freq.value
                lo,hi=observed[h.pid]
                observed[h.pid]=[min(lo,qpc_s) if lo is not None else qpc_s,max(hi,qpc_s) if hi is not None else qpc_s]
                if ticks[0] <= qpc_s <= ticks[1]:inside_count+=1
                shapes=[""]*4
                if h.event_id in (6,7,9,10,12,13,15,16) and h.descriptor_other[0]==0:
                    pointer_width=4 if h.flags&0x20 else 8
                    offset=3*pointer_width
                    if rec.length>=offset+32:
                        dims=struct.unpack("<8I", C.string_at(rec.payload+offset,32))
                        shapes=[dims[2],dims[3],dims[4],dims[7]]
                stack=[]
                for i in range(rec.extension_count):
                    reserved,typ,linkage,size,data=struct.unpack("<HHHHQ",C.string_at(rec.extended+i*16,16))
                    if typ not in (5,6):continue
                    width=8 if typ==6 else 4
                    if size<8 or (size-8)%width:continue
                    raw=C.string_at(data+8,size-8)
                    stack.extend(label(h.pid,entry[0]) for entry in struct.iter_unpack("<Q" if width==8 else "<I",raw))
                if stack:with_stack+=1
                writer.writerow([f"{h.qpc/freq.value:.7f}",seats[h.pid],h.pid,h.tid,h.event_id,TASKS[h.event_id],*shapes,";".join(stack)])
            except Exception as exc:
                if not errors:errors.append(str(exc))
        source=Logfile(file=str(path),mode=0x10001000,callback=consume)
        rt=Q64(open_trace(C.byref(source)))
        if rt.value==(1<<64)-1:raise C.WinError(C.get_last_error())
        try:status(process_trace(C.byref(rt),1,None,None))
        finally:close_trace(rt)
    require(not errors,"; ".join(errors))
    return dict(counts=dict(counts),traced_in_window=inside_count,records_with_event_stack=with_stack,
                matched_user_module_frames=matched_frames,first_last_event_qpc_by_pid=observed)

def live(run,duration):
    run=run.resolve(strict=True)
    require(run.parent==(PROJECT/"maps/EntryMap/script/.log").resolve(strict=True) and re.fullmatch(r"[0-9a-f]{32}",run.name),
            "supply the current project run directory")
    require(5<=duration<=650,"bounded capture duration must be 5–650 seconds")
    perf=run/"performance"
    def completed():return (perf/"stop_present").exists() or (perf/"seat_exits.json").exists()
    require(not completed(), "run ended")
    manifest=json.loads((perf/"seat_processes.json").read_text(encoding="utf-8"))
    require(manifest["run"]==run.name and manifest["players"]==4 and set(manifest["seats"])==set("1234"),"unexpected run identity")
    receipt={"run":run.name,"provider":str(GUID),"ids":list(TASKS),"filter":"4 bound PIDs + event IDs at source"}
    with ExitStack() as close:
        handles={};seats={}
        for seat,item in manifest["seats"].items():
            pid=int(item["pid"]);h=open_process(PROCESS_QUERY_LIMITED_INFORMATION,False,pid)
            if not h:raise C.WinError(C.get_last_error())
            close.callback(close_handle,h)
            size=W.DWORD(1024);name=C.create_unicode_buffer(size.value);ec=W.DWORD()
            require(image_name(h,0,name,C.byref(size)) and Path(name.value).name.casefold()=="game_x64h.exe" and
                    creation_filetime(h)==item["process_start_filetime"] and exit_code(h,C.byref(ec)) and ec.value==259,
                    "seat process identity changed")
            handles[pid]=h;seats[pid]=seat
        require(len(handles)==4,"duplicate PID")
        before={pid:snapshot(pid) for pid in handles}
        dest=perf/("d3d11-targets-"+uuid.uuid4().hex[:12]);dest.mkdir()
        target=dest/"resource-events.etl";session="MifaD3D11-"+uuid.uuid4().hex
        receipt.update(session=session,pids=seats)
        raw,prop=start_params(session,target);sh=Q64()
        pidbuf,idbuf,filters=make_filters(list(seats))
        args=Parameters(Version=2,EnableProperty=4,EnableFilterDesc=filters,FilterDescCount=2)
        guid=Guid.from_buffer_copy(GUID.bytes_le)
        status(begin(C.byref(sh),session,raw))
        reason="duration"
        try:
            status(enable(sh, C.byref(guid),1,5,KEYWORDS,0,2000,C.byref(args)))
            t0=time.perf_counter();deadline=t0+duration
            while time.perf_counter()<deadline:
                if completed():
                    reason="run_finished";break
                if not all(exit_code(h,C.byref(ec)) and ec.value==259 for h in handles.values()):
                    reason="seat_exited";break
                if target.exists() and target.stat().st_size>=30*1024*1024:
                    reason="size_limit";break
                time.sleep(.1)
            t1=time.perf_counter()
        finally:
            # Stop only the owned trace handle, no global-name based stop, including on errors.
            stopped=end(sh,None,raw,1)
            if stopped==4201 and target.is_file() and target.stat().st_size>=30*1024*1024:
                reason="hard_file_limit"
            else:
                status(stopped)
        receipt.update(stop_reason=reason,file_bytes=target.stat().st_size,start_qpc_s=t0,end_qpc_s=t1,events_lost=prop.EventsLost,buffers_lost=prop.LogBuffersLost)
        after={pid:snapshot(pid) for pid in handles if exit_code(handles[pid],C.byref(ec)) and ec.value==259}
        maps={pid:{base:v for base,v in m.items() if after.get(pid,{}).get(base)==v} for pid,m in before.items()}
        receipt.update(decode(target,dest/"events.csv",seats,maps,(t0,t1)))
        receipt["status"]="observed" if receipt["traced_in_window"] and not receipt["events_lost"] and not receipt["buffers_lost"] and reason not in ("size_limit","hard_file_limit") else "partial_or_inconclusive"
        (dest/"receipt.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf-8")
        print(dest,receipt["status"],"events in window",receipt["traced_in_window"])

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--arm",metavar="ACTIVE_RUN",type=Path,help="explicitly enable the targeted provider")
    cli.add_argument("--seconds",type=int,default=25)
    args=cli.parse_args()
    if args.arm:live(args.arm,args.seconds)
    else:
        require(C.sizeof(Module)==1080 and C.sizeof(Logfile)==448 and C.sizeof(Record)==112,"unexpected 64-bit ABI")
        pb,ib,filters=make_filters([101,102,103,104])
        require(bytes(ib)==struct.pack("<BBH"+"H"*len(TASKS),1,0,len(TASKS),*TASKS) and filters[0].Size==16,"filter layout")
        print("Plan only; no session started. Validated x64 ABI, four-PID and per-ID filters:",list(TASKS))

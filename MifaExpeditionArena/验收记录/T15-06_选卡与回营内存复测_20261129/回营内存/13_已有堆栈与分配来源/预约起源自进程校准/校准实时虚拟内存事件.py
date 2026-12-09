"""In-memory ETW on two deterministic, self-created processes; persist only matched positive fixture facts."""
import ctypes as c
from ctypes import wintypes as w
from collections import defaultdict
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[4]/'playtest_assets'))
from frame_dxgi import Properties, Guid
from solo_heap_trace import StackEvent
from dxgi_events import Callback, Logfile

PAGE=uuid.UUID('3d6fa8d3-fe05-11d0-9dda-00c04fd7ba7c').bytes_le
STACK=uuid.UUID('def2fe46-7bd6-4b80-bd94-f57fe20d0ce3').bytes_le
MODE=0x02000000|0x100
ULONG=w.ULONG;U64=c.c_uint64;P=c.c_void_p
api=c.WinDLL('advapi32',use_last_error=True)
def win(name,out,*types):
    f=getattr(api,name);f.restype=out;f.argtypes=types;return f
start=win('StartTraceW',ULONG,c.POINTER(U64),w.LPCWSTR,P)
stop=win('ControlTraceW',ULONG,U64,w.LPCWSTR,P,ULONG)
config=win('TraceSetInformation',ULONG,U64,ULONG,P,ULONG)
open_trace=win('OpenTraceW',U64,c.POINTER(Logfile))
process=win('ProcessTrace',ULONG,c.POINTER(U64),ULONG,P,P)
close=win('CloseTrace',ULONG,U64)
def props(name,guid):
    raw=c.create_string_buffer(4096);p=Properties.from_buffer(raw)
    p.Wnode.BufferSize=len(raw);p.Wnode.Guid=Guid.from_buffer_copy(guid.bytes_le)
    p.Wnode.ClientContext=1;p.Wnode.Flags=0x20000
    p.BufferSize=64;p.MinimumBuffers=4;p.MaximumBuffers=32;p.FlushTimer=1
    p.LogFileMode=MODE;p.EnableFlags=0x4000;p.LoggerNameOffset=c.sizeof(Properties)
    n=(name+'\0').encode('utf-16-le');c.memmove(c.addressof(raw)+p.LoggerNameOffset,n,len(n))
    return raw,p
def check(rc,stage):
    if rc:raise RuntimeError(f'{stage}: {rc} {c.FormatError(rc).strip()}')
def read(p):return json.loads(p.read_text(encoding='utf8'))
def child(work,name,extra=()):
    env=os.environ.copy();env['MIFA_VA_SELF']=work.name;env['MIFA_VA_SELF_MODE']='realtime'
    return subprocess.Popen([sys.executable,'-I','-B',str(here/name),*extra],cwd=work,env=env,creationflags=0x08000000)
def phase(work,file):
    deadline=time.monotonic()+6
    while not (work/file).is_file() and time.monotonic()<deadline:time.sleep(.005)
    assert (work/file).is_file(),file
def guard(work,guid):
    assert work.name=='mifa_va_self_'+os.environ['MIFA_VA_SELF'].removeprefix('mifa_va_self_')
    name='MifaVASelf_'+guid.hex
    end=time.monotonic()+4.5
    while time.monotonic()<end:
        if (work/'guard-done').is_file():return
        time.sleep(.025)
    raw,pr=props(name,guid)
    code=stop(0,name,raw,0)
    if code==4201:return
    check(code,'query uniquely named self session')
    assert bytes(pr.Wnode.Guid.data)==guid.bytes_le and pr.LogFileMode&MODE==MODE and pr.LogFileNameOffset==0
    check(stop(0,name,raw,1),'stop owned session at watchdog deadline')
def trace(work,positive,negative):
    row=read(work/'ready.json')
    assert row['pid']==positive.pid and positive.poll() is None and negative.poll() is None
    target,tid=row['pid'],row['tid']
    guid=uuid.uuid4();name='MifaVASelf_'+guid.hex;raw,pr=props(name,guid);handle=U64()
    events=[];stacks=defaultdict(list);allowed=set();errors=[];reader_result=[]
    def normalize(pc):
        for low,high,n in row['modules']:
            if low<=pc<high:return f'{n}+{pc-low:#x}'
        return None
    @Callback
    def receive(r):
        if errors:return
        try:
            e=r.contents;h=e.header;provider=bytes(h.provider);op=h.descriptor_other[3]
            if provider==PAGE and op in (98,99):
                if h.pid!=target or h.tid!=tid or e.length<24:return
                if c.c_uint32.from_address(e.payload+16).value!=target:return
                # First and only copy of a VA payload, after verifying both owner and origin.
                base,extent,_,flags=struct.unpack('<QQII',c.string_at(e.payload,24))
                if len(events)>=1024:raise ValueError('fixture VA event budget')
                events.append((h.qpc,h.tid,op,base,extent,flags));allowed.add((h.qpc,h.tid))
            elif provider==STACK and op==32 and e.length>=16:
                if c.c_uint32.from_address(e.payload+8).value!=target or c.c_uint32.from_address(e.payload+12).value!=tid:return
                q=c.c_uint64.from_address(e.payload).value
                if (q,tid) not in allowed:return
                if (e.length-16)%8:raise ValueError('64-bit stack schema')
                # No foreign PID or unmatched timestamp reaches this point, no kernel address is retained.
                words=struct.unpack('<'+'Q'*((e.length-16)//8),c.string_at(e.payload+16,e.length-16))
                frames=[n for a in words if (n:=normalize(a))]
                if frames:stacks[q,tid].append(frames)
        except Exception as ex:errors.append(type(ex).__name__+': '+str(ex))
    logfile=Logfile(logger=name,mode=0x10001100,callback=receive)
    watchdog=child(work,Path(__file__).name,('--owned-session-watchdog',guid.hex))
    reader=None;consumer=None;active=False;retired=None;elapsed=0
    try:
        check(start(c.byref(handle),name,raw),'StartTrace real-time named SystemTrace')
        active=True;at=time.perf_counter()
        specs=(StackEvent*2)(*(StackEvent(Guid.from_buffer_copy(PAGE),op) for op in (98,99)))
        check(config(handle,3,specs,c.sizeof(specs)),'TraceStackTracingInfo')
        consumer=U64(open_trace(c.byref(logfile)))
        if consumer.value==2**64-1:raise c.WinError(c.get_last_error())
        reader=threading.Thread(target=lambda:reader_result.append(process(c.byref(consumer),1,None,None)),daemon=True);reader.start()
        (work/'run-fixture').touch()
        positive.wait(timeout=1.8);negative.wait(timeout=1.8)
        assert positive.returncode==negative.returncode==0
    finally:
        if active:
            code=stop(handle,None,raw,1)
            check(code,'stop own handle')
            elapsed=(time.perf_counter()-at)*1000
            q,_=props(name,guid);retired=stop(0,name,q,0)
            assert retired==4201
        if reader:reader.join(3)
        if consumer and consumer.value!=2**64-1:close(consumer)
        (work/'guard-done').touch();watchdog.wait(timeout=2)
    if errors:raise ValueError(errors)
    assert reader_result==[0] and not reader.is_alive()
    assert not any((pr.EventsLost,pr.LogBuffersLost,pr.RealTimeBuffersLost,logfile.lost))
    truth=read(work/'completed.json');negative_truth=read(work/'negative-done.json')
    hz=c.c_longlong();assert c.windll.kernel32.QueryPerformanceFrequency(c.byref(hz))
    out=[];serial={row['fixture_preexisting']:'existing'};sizes={row['fixture_preexisting']:33554432};generation={row['fixture_preexisting']:0}
    for v in truth['records']:
        lo=v['before_ns']*hz.value/1e9;hi=v['after_ns']*hz.value/1e9
        candidates=[(q,t,addr,n,flags) for q,t,op,addr,n,flags in events if lo<=q<=hi and
            (op==98)==(v['op']=='alloc') and addr==v['returned_base'] and flags&v['flags']==v['flags']]
        matched=[]
        for q,t,address,n,flags in candidates:
            if v['op']=='alloc' and v['flags']&0x2000:
                if address not in serial:serial[address]='reservation'+str(len(serial))
                sizes[address]=v['requested'];generation[address]=generation.get(address,0)+1
            owner=next((base for base in sizes if base<=address<base+sizes[base]),None)
            matched.append(dict(qpc=q,origin_tid=t,owner_pid=target,flags=flags,size_B=n,
                reservation=serial.get(owner),generation=generation.get(owner) or 'preexisting_unknown',
                offset=address-owner if owner is not None else None,stacks=stacks[q,t]))
        out.append(dict(operation=v['label'],matches=matched))
    result=dict(positive_pid=target,positive_tid=tid,known_operations=len(out),exact_matches=sum(len(x['matches'])==1 for x in out),
        with_user_stack=sum(bool(v['matches']) and any(x['stacks'] for x in v['matches'])for v in out),
        retained_owner_pids=sorted({x['owner_pid']for v in out for x in v['matches']}),
        negative_fixture=negative_truth,retained_negative_rows=0,etl_files_created=len(list(work.glob('*.etl'))),
        kernel_session_enabled_ms=elapsed,session_freed_query_status=retired,real_time_buffers_lost=pr.RealTimeBuffersLost,
        etw_events_lost=pr.EventsLost,consumer_events_lost=logfile.lost,target_thread_total_virtual_events=len(events),
        enabled_flags=hex(pr.EnableFlags),positive_operations=out)
    return result
def main():
    if len(sys.argv)==3 and sys.argv[1]=='--owned-session-watchdog':
        guard(Path.cwd(),uuid.UUID(hex=sys.argv[2]));return
    assert len(sys.argv)==1
    with tempfile.TemporaryDirectory(prefix='mifa_va_self_',dir=here) as d:
        work=Path(d);workers=[child(work,n) for n in ('va_calibration_target.py','va_negative_control.py')]
        try:
            phase(work,'ready.json');phase(work,'negative-ready')
            result=trace(work,*workers)
        finally:
            (work/'run-fixture').touch(exist_ok=True)
            for wkr in workers:
                try:wkr.wait(timeout=2)
                except subprocess.TimeoutExpired:wkr.terminate();wkr.wait(timeout=2)
    (here/'实时预约正负校准实测.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print('known/exact/stack',result['known_operations'],result['exact_matches'],result['with_user_stack'],
          'session_ms',result['kernel_session_enabled_ms'],'gone',result['session_freed_query_status'])
if __name__=='__main__':
    if len(sys.argv)==1:
        try:main()
        except Exception as exc:
            (here/'实时预约校准启动回执.json').write_text(json.dumps(dict(status='failed',error=repr(exc)),ensure_ascii=False,indent=2),encoding='utf8')
            raise
        (here/'实时预约校准启动回执.json').write_text(json.dumps(dict(status='completed',evidence='实时预约正负校准实测.json')),encoding='utf8')
    else:main()

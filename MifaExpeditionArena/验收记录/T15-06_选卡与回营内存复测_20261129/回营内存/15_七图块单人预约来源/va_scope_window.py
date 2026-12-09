"""Real-time VA events for one supervisor-owned solo playtest. The ETW session never has a log file."""
from bisect import bisect_right
from collections import Counter,defaultdict
import ctypes as ct
from ctypes import wintypes as wt
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import threading
import time
import uuid
sys.path.insert(0,str(Path(__file__).resolve().parent))
from camp_region_sidecar import snapshot,SystemInfo,system_info
from dxgi_events import Callback,Logfile
from frame_dxgi import Guid,Properties
from heap_trace_guard import modules
from solo_heap_trace import StackEvent,atomic_json

CAPS=(1048576,16580608,33554432)
PF=uuid.UUID('3d6fa8d3-fe05-11d0-9dda-00c04fd7ba7c').bytes_le
STACK=uuid.UUID('def2fe46-7bd6-4b80-bd94-f57fe20d0ce3').bytes_le
MODE=0x02000100
U64=ct.c_uint64;P=ct.c_void_p
adv=ct.WinDLL('advapi32',use_last_error=True)
def api(name,out,*args):
    f=getattr(adv,name);f.restype=out;f.argtypes=args;return f
start_etw=api('StartTraceW',wt.ULONG,ct.POINTER(U64),wt.LPCWSTR,P)
control_etw=api('ControlTraceW',wt.ULONG,U64,wt.LPCWSTR,P,wt.ULONG)
set_etw=api('TraceSetInformation',wt.ULONG,U64,wt.ULONG,P,wt.ULONG)
open_etw=api('OpenTraceW',U64,ct.POINTER(Logfile))
process_etw=api('ProcessTrace',wt.ULONG,ct.POINTER(U64),wt.ULONG,P,P)
close_etw=api('CloseTrace',wt.ULONG,U64)
def checked(code,what):
    if code:raise OSError(code,f'{what} returned {code}')
def props(name,guid):
    raw=ct.create_string_buffer(4096);p=Properties.from_buffer(raw)
    p.Wnode.BufferSize=len(raw);p.Wnode.Guid=Guid.from_buffer_copy(guid.bytes_le)
    p.Wnode.ClientContext=1;p.Wnode.Flags=0x20000
    p.LogFileMode=MODE;p.EnableFlags=0x4000;p.BufferSize=64;p.MinimumBuffers=4;p.MaximumBuffers=32;p.FlushTimer=1
    p.LoggerNameOffset=ct.sizeof(Properties);label=(name+'\0').encode('utf-16-le')
    ct.memmove(ct.addressof(raw)+p.LoggerNameOffset,label,len(label))
    return raw,p
def token(run,address):return hashlib.blake2s(address.to_bytes(8,'little'),key=bytes.fromhex(run),digest_size=12).hexdigest()
def watch(folder,guid):
    root=Path(__file__).resolve().parents[1]
    assert root.parent.name=='.mifa_va_solo_20261130' and folder.resolve()==folder and folder.parent.parent==root/'maps/EntryMap/script/.log'
    run=folder.parent.name;assert folder.name=='performance' and re.fullmatch('[0-9a-f]{32}',run)
    name='MifaVA_'+run+'_'+guid.hex
    until=time.monotonic()+25
    while time.monotonic()<until:
        if (folder/'va-watchdog-done').is_file():return
        time.sleep(.05)
    raw,p=props(name,guid)
    code=control_etw(0,name,raw,0)
    if code==4201:return
    checked(code,'verify own session')
    assert bytes(p.Wnode.Guid.data)==guid.bytes_le and p.LogFileMode&MODE==MODE and p.LogFileNameOffset==0
    checked(control_etw(0,name,raw,1),'watchdog stop')
    atomic_json(folder/'va-watchdog-fired.json',dict(run=run,reason='25s deadline'))

class BoundVA:
    def __init__(self,parent):
        self.parent=parent;self.folder=parent.folder;self.run=parent.run;self.pid=parent.job.root_pid
        self.guid=uuid.uuid4();self.name='MifaVA_'+self.run+'_'+self.guid.hex
        self.regions={};self.generations={};self.bounds=[];self.events={};self.duplicates=set();self.stacks=defaultdict(list)
        self.raw,self.p=props(self.name,self.guid);self.handle=U64();self.consumer=None;self.reader=None;self.watchdog=None
        self.active=False;self.closed=False;self.error=None;self.reason=None;self.ret=[];self.counts=Counter()
        self.open_qpc=None;self.stop_qpc=None;self.start_snap=None
    def _verify(self):
        self.parent.verify_target()
        root=Path(__file__).resolve().parents[1]
        assert root.parent.name=='.mifa_va_solo_20261130' and self.folder.parent.parent==root/'maps/EntryMap/script/.log'
        assert re.fullmatch('[0-9a-f]{32}',self.run)
        cfg=json.loads((self.folder/'camp_options.json').read_text(encoding='utf8'))
        o=set(cfg['lua_options'])
        assert cfg['run']==self.run and cfg['players']==1 and cfg['suite']=='campmemory' and cfg['game_camera'] and not cfg['screenshots']
        assert {'lua_mifa_run@'+self.run,'lua_mifa_meta_profile@T'+self.run,'lua_mifa_natural_heap_window@yes','lua_mifa_comparison_seed@150628'}<=o
        signed=json.loads((root.parent/'va_stage.json').read_text(encoding='utf8'))
        assert signed['single_client'] and hashlib.sha256((root/'maps/EntryMap/script/mifa_choice_view.lua').read_bytes()).hexdigest()==signed['panel_sha256']
    def _seed(self):
        si=SystemInfo();system_info(ct.byref(si));base_ids={}
        def remember(a):
            k=token(self.run,a);base_ids[k]=a;return k
        snap=snapshot(self.parent.job.root_process_handle,si,remember,CAPS)
        for k,v in snap['private_allocations'].items():
            n=sum(v.values())
            if n in CAPS:self.regions[base_ids[k]]=n;self.generations[base_ids[k]]=0
        self.bounds=sorted(self.regions)
        self.start_snap=dict(scan_start_qpc_s=snap['scan_start_qpc_s'],scan_end_qpc_s=snap['scan_end_qpc_s'],
                             preexisting_counts=dict(Counter(self.regions.values())))
    def _label(self,a):
        i=bisect_right(self.image_starts,a)-1
        if i>=0:
            low,high,name=self.images[i]
            if a<high:return f'{name}+{a-low:#x}'
        return None
    def _on(self,e):
        if self.reason:return
        h=e.header;source=bytes(h.provider);op=h.descriptor_other[3]
        if source==STACK and op==32 and e.length>=16:
            if ct.c_uint32.from_address(e.payload+8).value!=self.pid:return
            tid=ct.c_uint32.from_address(e.payload+12).value;q=ct.c_uint64.from_address(e.payload).value;key=(q,tid)
            if key not in self.events:return
            width=4 if h.flags&0x20 else 8
            if (e.length-16)%width:raise ValueError('stack width')
            words=struct.unpack('<'+('I' if width==4 else 'Q')*((e.length-16)//width),ct.string_at(e.payload+16,e.length-16))
            frames=[name for a in words if (name:=self._label(a))]
            if frames:
                if len(self.stacks[key])>=4:raise ValueError('multiple stack budget')
                self.stacks[key].append(frames)
            return
        if source!=PF or op not in (98,99) or h.pid!=self.pid or e.length<24:return
        if ct.c_uint32.from_address(e.payload+16).value!=self.pid:return
        self.counts['target_va_records']+=1
        if self.counts['target_va_records']>65536:
            self.reason='target_event_limit';return
        base,n,_,flags=struct.unpack('<QQII',ct.string_at(e.payload,24))
        reserve=op==98 and flags&0x2000
        if reserve and n in CAPS:
            self.regions[base]=n;self.generations[base]=self.generations.get(base,0)+1;self.bounds=sorted(self.regions)
        i=bisect_right(self.bounds,base)-1
        if i<0:return
        owner=self.bounds[i];cap=self.regions[owner]
        if base>=owner+cap:return
        if len(self.events)>=4096:
            self.reason='matched_event_limit';return
        key=(h.qpc,h.tid)
        if key in self.events:
            self.duplicates.add(key);return
        self.events[key]=dict(qpc=h.qpc,tid=h.tid,opcode=op,type_flags=flags,capacity_B=cap,reservation=token(self.run,owner),
                              generation=self.generations[owner] or 'prewindow_unknown',offset_B=base-owner,region_size_B=n)
        if op==99 and flags&0x8000 and base==owner:
            self.regions.pop(owner);self.bounds=sorted(self.regions)
    def start(self):
        self._verify();self._seed()
        self.images=sorted((m['base'],m['base']+m['size'],m['name']) for m in modules(self.pid))
        self.image_starts=[r[0]for r in self.images]
        if (self.folder/'va-target-events.json').exists():raise FileExistsError('fresh run required')
        @Callback
        def cb(r):
            if self.error:return
            try:self._on(r.contents)
            except Exception as ex:self.error=repr(ex);self.reason='callback_error'
        self.cb=cb;self.log=Logfile(logger=self.name,mode=0x10001100,callback=cb)
        self.watchdog=subprocess.Popen([sys.executable,'-I','-B',str(Path(__file__).resolve()),'--watchdog',str(self.folder),self.guid.hex],
                                       creationflags=0x08000000)
        checked(start_etw(ct.byref(self.handle),self.name,self.raw),'StartTrace')
        self.active=True;self.open_qpc=time.perf_counter()
        ids=(StackEvent*2)(*(StackEvent(Guid.from_buffer_copy(PF),n) for n in (98,99)))
        checked(set_etw(self.handle,3,ids,ct.sizeof(ids)),'TraceStackTracingInfo')
        self.consumer=U64(open_etw(ct.byref(self.log)))
        if self.consumer.value==2**64-1:raise ct.WinError(ct.get_last_error())
        self.reader=threading.Thread(target=lambda:self.ret.append(process_etw(ct.byref(self.consumer),1,None,None)),daemon=True)
        self.reader.start()
    def poll(self):
        if self.active and (self.reason or time.perf_counter()-self.open_qpc>=22):self.finish(self.reason or '22s limit')
    def finish(self,reason):
        if self.closed:return
        self.closed=True;self.stop_qpc=time.perf_counter();stop_result=None;query=None
        try:
            if self.active:
                stop_result=control_etw(self.handle,None,self.raw,1)
                if stop_result not in (0,4201):raise OSError(stop_result,'stop own VA session')
                qr,_=props(self.name,self.guid);query=control_etw(0,self.name,qr,0)
                if query!=4201:raise OSError(query,'session still registered')
            if self.reader:self.reader.join(3)
            if self.consumer and self.consumer.value!=2**64-1:close_etw(self.consumer)
        finally:
            if self.watchdog and query in (None,4201):
                (self.folder/'va-watchdog-done').touch();self.watchdog.wait(timeout=2)
        rows=[]
        for k,v in sorted(self.events.items()):
            stacks=[] if k in self.duplicates else self.stacks.get(k,[])
            rows.append(dict(**v,stacks=stacks,ambiguous=k in self.duplicates))
        atomic_json(self.folder/'va-target-events.json',dict(run=self.run,pid=self.pid,creation_filetime=self.parent.meta['creation_filetime'],
            session=self.name,file_mode='real-time only',source='named Windows system session; user consumer retains owner/origin PID and same TID/QPC only',
            field_seed=self.start_snap,opened_qpc_s=self.open_qpc,stop_requested_qpc_s=self.stop_qpc,
            qpc_frequency_hz=self.parent.meta['qpc_frequency_hz'],reason=self.reason or reason,error=self.error,stop_status=stop_result,
            session_gone_status=query,watchdog_fired=(self.folder/'va-watchdog-fired.json').exists(),reader_status=self.ret,
            events_lost=self.p.EventsLost,real_time_buffers_lost=self.p.RealTimeBuffersLost,
            counts=self.counts,matched=len(rows),unique_stack=sum(len(v['stacks'])==1 for v in rows),events=rows))
        self.active=False
if __name__=='__main__':
    assert len(sys.argv)==4 and sys.argv[1]=='--watchdog'
    watch(Path(sys.argv[2]),uuid.UUID(hex=sys.argv[3]))

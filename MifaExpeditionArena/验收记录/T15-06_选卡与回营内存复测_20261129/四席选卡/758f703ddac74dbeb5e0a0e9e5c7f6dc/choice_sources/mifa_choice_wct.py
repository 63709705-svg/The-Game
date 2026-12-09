"""Windows wait-chain snapshots for four Y3 seat PIDs. No elevation, remote walks or object names."""
import ctypes as C
from ctypes import wintypes as W
from contextlib import ExitStack
from pathlib import Path
import json
import re
import time

kernel=C.WinDLL('kernel32',use_last_error=True)
adv=C.WinDLL('advapi32',use_last_error=True)
def api(lib,name,ret,*args):
    fn=getattr(lib,name);fn.argtypes=args;fn.restype=ret
    return fn
P=C.POINTER
handle=W.HANDLE
dword=W.DWORD
close=api(kernel,'CloseHandle',W.BOOL,handle)
open_proc=api(kernel,'OpenProcess',handle,dword,W.BOOL,dword)
open_thread=api(kernel,'OpenThread',handle,dword,W.BOOL,dword)
owner=api(kernel,'GetProcessIdOfThread',dword,handle)
image_name=api(kernel,'QueryFullProcessImageNameW',W.BOOL,handle,dword,W.LPWSTR,P(dword))
times=api(kernel,'GetProcessTimes',W.BOOL,handle,*([P(W.FILETIME)]*4))
thread_times=api(kernel,'GetThreadTimes',W.BOOL,handle,*([P(W.FILETIME)]*4))
exit_code=api(kernel,'GetExitCodeThread',W.BOOL,handle,P(dword))
exit_proc=api(kernel,'GetExitCodeProcess',W.BOOL,handle,P(dword))
current=api(kernel,'GetCurrentProcess',handle)
open_token=api(adv,'OpenProcessToken',W.BOOL,handle,dword,P(handle))
class Luid(C.Structure):
    _fields_=[('low',dword),('high',W.LONG)]
lookup=api(adv,'LookupPrivilegeValueW',W.BOOL,W.LPCWSTR,W.LPCWSTR,P(Luid))
class Privilege(C.Structure):
    _fields_=[('id',Luid),('attributes',dword)]
class PrivilegeSet(C.Structure):
    _fields_=[('count',dword),('control',dword),('privilege',Privilege)]
check_priv=api(adv,'PrivilegeCheck',W.BOOL,handle,P(PrivilegeSet),P(W.BOOL))
class Lock(C.Structure):
    _fields_=[('unused_name',W.WCHAR*128),('timeout',C.c_int64),('alertable',W.BOOL)]
class Thread(C.Structure):
    _fields_=[('pid',dword),('tid',dword),('wait_ms',dword),('switches',dword)]
class Obj(C.Union):
    _fields_=[('lock',Lock),('thread',Thread)]
class Node(C.Structure):
    _fields_=[('type',C.c_uint32),('status',C.c_uint32),('data',Obj)]
assert C.sizeof(Node)==280 and Node.data.offset==8
wopen=api(adv,'OpenThreadWaitChainSession',handle,dword,C.c_void_p)
wclose=api(adv,'CloseThreadWaitChainSession',None,handle)
wquery=api(adv,'GetThreadWaitChain',W.BOOL,handle,C.c_size_t,dword,dword,P(dword),P(Node),P(W.BOOL))
TYPES=('','critical_section','send_message','mutex','alpc','com','thread_wait','process_wait','thread','com_activation','unknown','socket_io','smb_io')
STATES=('','no_access','running','blocked','pid_only','pid_only_rpcss','owned','not_owned','abandoned','unknown','error')
def label(names,index):
    return names[index] if 0<index<len(names) else str(index)
def require(value):
    if not value:raise C.WinError(C.get_last_error())
def time_id(h,clock_api=times):
    f=[W.FILETIME() for _ in range(4)]
    require(clock_api(h,*(C.byref(t) for t in f)))
    return (f[0].dwHighDateTime<<32)|f[0].dwLowDateTime
def check_token():
    token=handle()
    require(open_token(current(),8,C.byref(token)))
    try:
        perms=PrivilegeSet();perms.count=1;perms.control=1;perms.privilege.attributes=2
        require(lookup(None,'SeDebugPrivilege',C.byref(perms.privilege.id)))
        enabled=W.BOOL()
        require(check_priv(token,C.byref(perms),C.byref(enabled)))
        if enabled.value:raise PermissionError('WCT requires an effective token without enabled SeDebugPrivilege')
    finally:close(token)
def is_active(api,handle):
    code=dword()
    return bool(api(handle,C.byref(code))) and code.value==259

class BoundWct:
    @classmethod
    def from_run(cls,run):
        run=Path(run).resolve(strict=True)
        if run.parent.name!='.log' or not re.fullmatch('[0-9a-f]{32}',run.name):
            raise ValueError('expected a supervised run')
        perf=run/'performance'
        if (perf/'seat_exits.json').exists() or (perf/'stop_present').exists():
            raise ValueError('run has ended')
        manifest=json.loads((perf/'seat_processes.json').read_text('utf-8'))
        seats=manifest['seats']
        if manifest['run']!=run.name or manifest['players']!=4 or set(seats)!={'1','2','3','4'}:
            raise ValueError('four bound seat records required')
        values={int(x['pid']):int(x['process_start_filetime']) for x in seats.values()}
        if len(values)!=4:raise ValueError('duplicate seat PID')
        return cls(values,'game_x64h.exe',perf)

    def __init__(self,bindings,image,perf=None):
        self.handles={};self.stack=ExitStack();self.perf=perf
        try:
            check_token()
            for pid,creation in bindings.items():
                h=open_proc(0x1000,False,pid);require(h);self.stack.callback(close,h)
                size=dword(1024);name=C.create_unicode_buffer(size.value)
                require(image_name(h,0,name,C.byref(size)))
                if Path(name.value).name.casefold()!=image.casefold() or time_id(h)!=creation or not is_active(exit_proc,h):
                    raise ValueError('process identity mismatch')
                self.handles[pid]=h
            self.session=wopen(0,None);require(self.session);self.stack.callback(wclose,self.session)
        except BaseException:
            self.close()
            raise

    def close(self):self.stack.close();self.handles.clear()
    def __enter__(self):return self
    def __exit__(self,*_):self.close()
    def sample(self,pid,tid,expected_thread_creation_filetime=None):
        start=time.perf_counter();nodes=[]
        if pid not in self.handles:raise ValueError('PID outside bound seats')
        result={'qpc_start':start,'qpc_end':None,'pid':pid,'tid':tid,'status':'','nodes':nodes,'cycle':None}
        if self.perf and ((self.perf/'seat_exits.json').exists() or (self.perf/'stop_present').exists()):
            raise ValueError('run has ended')
        if not is_active(exit_proc,self.handles[pid]):raise ValueError('bound process exited')
        h=open_thread(0x0800,False,tid)
        try:
            if not h or owner(h)!=pid or not is_active(exit_code,h):
                result['status']='thread_unavailable_or_not_owned';return result
            if expected_thread_creation_filetime is not None:
                creation=time_id(h,thread_times)
                if creation!=expected_thread_creation_filetime:
                    result['status']='identity_mismatch';return result
                result['thread_creation_filetime']=creation
            data=(Node*16)();count=dword(16);cyclic=W.BOOL()
            C.set_last_error(0)
            ok=wquery(self.session,0,0,tid,C.byref(count),data,C.byref(cyclic))
            err=0 if ok else C.get_last_error()
            if not ok and err not in (234,565):
                result.update(status='api_error',winerror=err);return result
            if not is_active(exit_code,h) or owner(h)!=pid:
                result['status']='thread_ended';return result
            if not count.value or data[0].type!=8 or data[0].data.thread.pid!=pid or data[0].data.thread.tid!=tid:
                result['status']='identity_unavailable';return result
            result['status']='ok' if ok else 'partial'
            external=False
            for node in data[:min(count.value,16)]:
                item={'type':label(TYPES,node.type),'status':label(STATES,node.status)}
                if node.type==8:
                    t=node.data.thread
                    if t.pid!=pid:
                        external=True;break
                    item['tid']=int(t.tid)
                nodes.append(item)
            result['external_boundary']=external
            result['cycle']=None if external else bool(cyclic)
            return result
        finally:
            if h:close(h)
            result['qpc_end']=time.perf_counter()

"""Use installed DbgEng on this fixed allocation fixture only. Never attach to an existing process."""
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from uuid import UUID

here=Path(__file__).resolve().parent
child=here/'va_calibration_target.py'
P=c.c_void_p; U=c.c_uint32; Q=c.c_uint64; L=c.c_long
def guid(s):return (c.c_byte*16).from_buffer_copy(UUID(s).bytes_le)
def check(rc,what):
    if rc<0:raise RuntimeError(f'{what}: HRESULT 0x{rc&0xffffffff:08x}')
def method(obj,slot,types,*args):
    table=c.cast(obj,c.POINTER(c.POINTER(P))).contents
    call=c.WINFUNCTYPE(L,P,*types)(table[slot])
    return call(obj,*args)
class Frame(c.Structure):
    _fields_=[('pc',Q),('ret',Q),('frame',Q),('sp',Q),('ft',Q),('params',Q*4),('reserved',Q*6),('virt',U),('num',U)]
assert c.sizeof(Frame)==128
class FixtureDebugger:
    def __init__(self,folder):
        self.folder=folder
        self.client=P();self.control=P()
        self.target_handle=None
        lib=c.WinDLL(str(Path(os.environ['SystemRoot'])/'System32/dbgeng.dll'))
        create=lib.DebugCreate;create.argtypes=[P,c.POINTER(P)];create.restype=L
        check(create(guid('27fe5639-8407-4f47-8364-ee118fb08ac8'),c.byref(self.client)),'DebugCreate')
        check(method(self.client,0,[P,c.POINTER(P)],guid('5182e668-105e-416e-ad92-24ef800424ba'),c.byref(self.control)),'IDebugControl')
    def m(self,slot,sig,*args):
        check(method(self.control,slot,sig,*args),f'DebugControl[{slot}]')
    def command(self,cmd):
        self.m(66,[U,c.c_char_p,U],0,cmd.encode('ascii'),0)
    def val(self,expr):
        value=(c.c_byte*32)()
        self.m(63,[c.c_char_p,U,P,P],expr.encode('ascii'),4,value,None)
        return Q.from_buffer(value).value
    def wait(self,ms=5500):
        rc=method(self.control,93,[U,U],0,ms)
        if rc!=0:raise RuntimeError(f'WaitForEvent HRESULT {rc&0xffffffff:#x}')
    def go(self):
        self.m(50,[U],1)
        self.wait()
    def launch(self):
        # No symbol server or user-supplied program, command, PID or address.
        self.m(54,[U],0x20)
        cmd=subprocess.list2cmdline([sys.executable,'-I','-B',str(child)]).encode('mbcs')
        check(method(self.client,13,[Q,c.c_char_p,U],0,cmd,0x08000002),'CreateProcess DEBUG_ONLY_THIS_PROCESS')
        self.wait()
    def frames(self):
        records=(Frame*36)();count=U()
        self.m(31,[Q,Q,Q,P,U,P],0,0,0,records,len(records),c.byref(count))
        return [r.pc for r in records[:count.value]]
    def end(self):
        if self.target_handle:
            c.windll.kernel32.CloseHandle(P(self.target_handle));self.target_handle=None
        if self.client:method(self.client,26,[U],1)
        for o in (self.control,self.client):
            if o:method(o,2,[])
    def arm(self):
        self.launch()
        for _ in range(5):
            if (self.folder/'ready.json').is_file():break
            self.go()
        setup=json.loads((self.folder/'ready.json').read_text())
        assert self.val('@$tpid')==setup['pid']
        api=c.windll.kernel32
        api.OpenProcess.restype=P
        self.target_handle=api.OpenProcess(0x100000|0x400|0x10,False,setup['pid'])
        assert self.target_handle and api.GetProcessId(P(self.target_handle))==setup['pid']
        entries={setup['allocate_entry']:'alloc',setup['free_entry']:'free'}
        for slot,entry in enumerate(entries):
            self.command(f'ba{slot} e 1 0x{entry:x}')
        return setup,entries
    def count_breakpoints(self):
        count=U();self.m(68,[P],c.byref(count));return count.value
    def clean_exit(self):
        assert c.windll.kernel32.WaitForSingleObject(P(self.target_handle),3500)==0
        code=U();assert c.windll.kernel32.GetExitCodeProcess(P(self.target_handle),c.byref(code))
        if code.value:
            detail=self.folder/'fixture-error.txt'
            raise RuntimeError(f'owned fixture process exited 0x{code.value:08x}: '+(detail.read_text(encoding='utf8') if detail.is_file() else 'no Python error'))
        return code.value
    def collect(self):
        setup,entries=self.arm()
        before,token=self.scan()
        observed_bases,initial_ranges=before
        region_sizes=dict(observed_bases)
        assert region_sizes[setup['fixture_preexisting']]==33554432
        pending=None;matched=[];unexpected=[];skipped=0;camp=None
        for _ in range(1000):
            self.go()
            if (self.folder/'completed.json').is_file() and pending is None:break
            pc=self.val('@rip')
            if pending and pc==pending['return_pc']:
                tid=self.val('@$tid')
                assert tid==pending['tid'] and self.val('@rsp')==pending['return_sp']
                pending['status']=self.val('@eax')
                pending['out_base']=self.val(f"poi(0x{pending['base_pointer']:x})")
                pending['out_size']=self.val(f"poi(0x{pending['size_pointer']:x})")
                pending['return_observed_ns']=time.perf_counter_ns()
                matched.append(pending);self.command('bc 2')
                if pending['status']==0:
                    if pending['op']=='alloc' and pending['flags']&0x2000:
                        region_sizes[pending['out_base']]=pending['out_size']
                    elif pending['op']=='free' and pending['flags']==0x8000:
                        region_sizes.pop(pending['in_base'],None)
                pending=None;continue
            if pc not in entries and camp is None and (self.folder/'camp.json').is_file():
                camp=self.scan(token)[0];continue
            if pc not in entries:
                unexpected.append(pc);continue
            assert pending is None,'Unpaired nested operation in single workload'
            op=entries[pc];base_ptr=self.val('@rdx');size_ptr=self.val('@r9' if op=='alloc' else '@r8')
            base=self.val(f'poi(0x{base_ptr:x})');extent=self.val(f'poi(0x{size_ptr:x})')
            flags=self.val('dwo(@rsp+0x28)' if op=='alloc' else '@r9d')
            if not ((op=='alloc' and flags&0x2000 and extent in (1048576,16580608,33554432))
                    or any(b<=base<b+n for b,n in region_sizes.items())):
                skipped+=1;continue
            tid=self.val('@$tid');assert tid==setup['tid']
            ret=self.val('poi(@rsp)')
            pending=dict(op=op,tid=tid,in_base=base,requested=extent,flags=flags,base_pointer=base_ptr,size_pointer=size_ptr,
                         return_pc=ret,return_sp=self.val('@rsp')+8,stack=self.frames(),entry_observed_ns=time.perf_counter_ns())
            self.command(f'ba2 e 1 0x{ret:x}')
        else:raise AssertionError('fixture event limit')
        result=json.loads((self.folder/'completed.json').read_text())
        self.command('bc *')
        assert self.count_breakpoints()==0
        self.m(50,[U],1)
        final=method(self.control,93,[U,U],0,3000)
        exit_code=self.clean_exit()
        p=setup['fixture_preexisting'];t=token(p)
        assert initial_ranges[t]==[[0x20000,4096]] and camp[1][t]==[[0x20000,4096],[0x30000,4096]]
        kept=dict(preexisting_token=t,capacity_B=observed_bases[p],
            before_ranges=initial_ranges[t],camp_ranges=camp[1][t],
            same_salt_camp_tokens=[token(x) for x in json.loads((self.folder/'camp.json').read_text())['bases']])
        return setup,matched,result,skipped,unexpected,final,exit_code,kept,token
    def scan(self,token=None):
        sys.path.insert(0,str(here.parents[4]/'playtest_assets'))
        from camp_region_sidecar import snapshot
        from memory_attribution import SystemInfo,system_info
        si=SystemInfo();system_info(c.byref(si))
        if token is None:
            salt=os.urandom(24)
            def token(a):return hashlib.blake2s(a.to_bytes(8,'little'),key=salt,digest_size=12).hexdigest()
        roots={}
        def remember(a):
            t=token(a);roots[t]=a;return t
        s=snapshot(self.target_handle,si,remember,(1048576,16580608,33554432))
        return ({roots[t]:sum(v.values()) for t,v in s['private_allocations'].items() if sum(v.values()) in (1048576,16580608,33554432)},s['private_commit_ranges']),token
def normalized(address,modules):
    for low,high,name in modules:
        if low<=address<high:return f'{name}+{address-low:#x}'
    return 'unmapped'
def run():
    assert len(sys.argv)==1
    default_dir=Path.cwd();old_env={k:os.environ.get(k)for k in ('MIFA_VA_SELF','MIFA_VA_SELF_MODE','_NT_SYMBOL_PATH','_NT_ALT_SYMBOL_PATH')}
    try:
        with tempfile.TemporaryDirectory(prefix='mifa_va_self_',dir=here) as d:
            work=Path(d).resolve();os.chdir(work);os.environ['MIFA_VA_SELF']=work.name
            for k in ('_NT_SYMBOL_PATH','_NT_ALT_SYMBOL_PATH'):os.environ[k]=''
            os.environ['MIFA_VA_SELF_MODE']='normal'
            subprocess.run([sys.executable,'-I','-B',str(child)],cwd=work,check=True,timeout=8,creationflags=0x08000000)
            normal=json.loads((work/'completed.json').read_text())['elapsed_ns']
            for filename in ('ready.json','completed.json'):(work/filename).unlink()
            os.environ['MIFA_VA_SELF_MODE']='debug'
            dbg=FixtureDebugger(work)
            try:
                setup,matched,result,skip,unexpected,final,exit_code,kept,token=dbg.collect()
            finally:dbg.end()
            assert len(matched)==len(result['records'])==15
            existing=setup['fixture_preexisting']
            out=[];serial={existing:'preexisting'};generation={existing:0};caps={existing:33554432}
            for real,observed in zip(result['records'],matched):
                b=observed['out_base'];assert real['op']==observed['op'] and real['requested']==observed['requested']
                assert real['flags']==observed['flags'] and real['input_address']==observed['in_base']
                assert real['returned_base']==b and observed['status']==0
                assert real['before_ns']<=observed['entry_observed_ns']<=observed['return_observed_ns']<=real['after_ns']
                stack=[normalized(a,setup['modules']) for a in observed['stack']]
                assert stack[0].lower().startswith('ntdll.dll+') and len(stack)>=4
                if real['op']=='alloc' and real['flags']&0x2000:
                    if b not in serial:serial[b]='R'+str(len(serial)+1)
                    generation[b]=generation.get(b,0)+1
                    caps[b]=observed['out_size']
                owner=next(x for x,n in caps.items() if x<=b<x+n)
                out.append(dict(operation=real['label'],actor=real['front_end'],tid=observed['tid'],reservation=serial[owner],
                         generation=generation[owner] or 'preexisting_unknown',token=token(owner),offset=b-owner,in_size=real['requested'],nt_flags=observed['flags'],
                         out_size=observed['out_size'],status=observed['status'],stack=stack,entry_ns=observed['entry_observed_ns'],
                         return_ns=observed['return_observed_ns']))
            assert out[0]['reservation']==out[7]['reservation'] and out[7]['generation']==2
            result=dict(pid=result['pid'],thread=result['tid'],processes_debugged=1,whole_system_trace=False,
                workload_elapsed_normal_ms=normal/1e6,workload_elapsed_debug_ms=result['elapsed_ns']/1e6,
                unrelated_operations_in_this_fixture=skip,unexpected_stops=len(unexpected),final_wait_hresult=f'{final&0xffffffff:#x}',
                verified_natural_exit_code=exit_code,breakpoints_before_exit=0,real_page_snapshot=kept,
                matched_calls=len(out),debug_program=str(child.name),checkpoint_allocation_ids=[serial[x] for x,state in result['checkpoint']],
                checkpoint_states=[state for x,state in result['checkpoint']],events=out)
            (here/'独立进程预约实测.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
            print('matched',len(out),'baseline/debug ms',result['workload_elapsed_normal_ms'],result['workload_elapsed_debug_ms'])
            os.chdir(default_dir)
    finally:
        os.chdir(default_dir)
        for key,v in old_env.items():
            if v is None:os.environ.pop(key,None)
            else:os.environ[key]=v
if __name__=='__main__':run()

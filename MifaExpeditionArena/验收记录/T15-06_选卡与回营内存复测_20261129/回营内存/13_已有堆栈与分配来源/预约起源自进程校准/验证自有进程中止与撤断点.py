"""Verify cleanup and cutoff against three fixed synthetic scenarios. No arbitrary process can be selected."""
import ctypes as c
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time

here=Path(__file__).resolve().parent
engine=runpy.run_path(str(here/'校准单子进程虚拟预约.py'))
Debugger,method,U=engine['FixtureDebugger'],engine['method'],engine['U']
def one(mode):
    original=Path.cwd()
    with tempfile.TemporaryDirectory(prefix='mifa_va_self_',dir=here) as raw:
        work=Path(raw).resolve()
        os.environ['MIFA_VA_SELF']=work.name;os.environ['MIFA_VA_SELF_MODE']=mode
        os.chdir(work);dbg=Debugger(work)
        try:
            setup,entries=dbg.arm()
            begin=time.perf_counter();paused=0.;events=0
            wall=.09 if mode=='idle_limit' else 2.
            count=2 if mode=='event_limit' else 64
            pause=.0002 if mode=='paused_limit' else .25
            reason=None;running=False;hwm=0
            while reason is None:
                if not running:
                    dbg.m(50,[U],1);running=True
                rc=method(dbg.control,93,[U,U],0,15)
                now=time.perf_counter()
                if rc==0:
                    running=False
                    if dbg.val('@rip') in entries:
                        events+=1
                        assert dbg.val('@$tid')==setup['tid']
                        hwm=max(hwm,len(dbg.frames()))
                    paused+=time.perf_counter()-now
                elif rc!=1:raise RuntimeError(f'WaitForEvent {rc&0xffffffff:#x}')
                if events>=count:reason='entry_count'
                elif paused>=pause:reason='observed_pause'
                elif now>=begin+wall:reason='wall_time'
            cutoff=time.perf_counter()
            # No asynchronous break-in thread. DbgEng clears its own logical breakpoints and detaches, including while idle.
            dbg.command('bc *')
            remaining=dbg.count_breakpoints()
            assert remaining==0
            if not running:
                dbg.m(50,[U],2)
                resume_rc=method(dbg.control,93,[U,U],0,4)
                assert resume_rc==1,f'The fixture did not enter the running state, HRESULT {resume_rc&0xffffffff:#x}'
            detached=method(dbg.client,25,[])
            assert detached==0,f'DetachProcesses {detached&0xffffffff:#x}'
            detached_at=time.perf_counter()
            code=dbg.clean_exit()
            child=json.loads((work/'completed.json').read_text())
            assert not child['debugger_before_final_marker']
            expected={'event_limit':'entry_count','idle_limit':'wall_time','paused_limit':'observed_pause'}[mode]
            assert reason==expected,(mode,reason)
            return dict(scenario=mode,pid=setup['pid'],reason=reason,limits=dict(entries=count,wall_ms=wall*1000,
                measured_stop_ms=pause*1000),observed_entries=events,largest_verified_stack_frames=hwm,
                measured_stop_ms=paused*1000,cutoff_after_ms=(cutoff-begin)*1000,detach_ms=(detached_at-cutoff)*1000,
                at_debug_event_when_stopped=not running,remaining_breakpoints=remaining,detach_hresult=detached,
                child_completed_operations=len(child['records']),child_saw_debugger_at_end=child['debugger_before_final_marker'],exit_code=code)
        finally:
            dbg.end();os.chdir(original)
def main():
    env={k:os.environ.get(k) for k in ('MIFA_VA_SELF','MIFA_VA_SELF_MODE','_NT_SYMBOL_PATH','_NT_ALT_SYMBOL_PATH')}
    try:
        os.environ['_NT_SYMBOL_PATH']=os.environ['_NT_ALT_SYMBOL_PATH']=''
        modes=('event_limit','paused_limit','idle_limit')
        if len(sys.argv)==3 and sys.argv[1]=='--scenario' and sys.argv[2] in modes:
            print(json.dumps(one(sys.argv[2])));return
        assert len(sys.argv)==1
        result=[]
        for m in modes:
            p=subprocess.run([sys.executable,'-I','-B',str(Path(__file__).resolve()),'--scenario',m],
                             capture_output=True,creationflags=0x08000000,timeout=8)
            if p.returncode:
                detail=p.stderr.decode('utf8',errors='replace')
                kinds=[s.strip() for s in detail.splitlines() if s.startswith(('OSError:','RuntimeError:','AssertionError:'))]
                result.append(dict(scenario=m,status='failed',error=kinds[:2],returncode=p.returncode))
            else:result.append(dict(status='passed',**json.loads(p.stdout)))
        (here/'三种预算退出实测.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
        print([(r['scenario'],r['status'],r.get('reason')) for r in result])
    finally:
        for k,v in env.items():
            if v is None:os.environ.pop(k,None)
            else:os.environ[k]=v
if __name__=='__main__':main()

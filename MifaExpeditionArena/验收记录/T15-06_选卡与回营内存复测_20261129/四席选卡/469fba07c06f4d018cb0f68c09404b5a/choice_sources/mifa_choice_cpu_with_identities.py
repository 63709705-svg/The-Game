"""Whole-process CPU and scheduler counters for the four bound Y3 process IDs, on QPC."""
import ctypes as ct
from ctypes import wintypes as wt
import csv, json, struct,sys,time
from pathlib import Path
sys.path.insert(0,str(Path('MifaExpeditionArena/playtest_assets').resolve()))
from frame_threads import THREAD,ROW
from performance_memory import creation_filetime,exit_code,process_times
from y3_test_job import close_handle,open_process,PROCESS_QUERY_LIMITED_INFORMATION

sys.path.insert(0,str(Path(__file__).resolve().parent))
from choice_thread_identity import ThreadIdentities
from d3d11_seats import image_name

def val(x):return x.dwHighDateTime<<32 | x.dwLowDateTime
base=Path(sys.argv[1]);dest=Path(sys.argv[2]); deadline=time.monotonic()+1100
while not base.exists() and time.monotonic()<deadline:time.sleep(.2)
record=json.loads(base.read_text(encoding='utf8'))
folder=base.parent.parent
assert base.name=='seat_processes.json' and base.parent.name=='performance' and record['run']==folder.name and len(folder.name)==32
assert record['players']==4 and set(record['seats'])==set('1234') and not (base.parent/'stop_present').exists()
seats=record['seats'];handles={};target=set()
for item in seats.values():assert item.get('image','').lower()=='game_x64h.exe'
assert len({x['pid'] for x in seats.values()})==4
for seat,item in seats.items():
    h=open_process(PROCESS_QUERY_LIMITED_INFORMATION,False,item['pid'])
    assert h and creation_filetime(h)==item['process_start_filetime']
    b=ct.create_unicode_buffer(32768);size=wt.DWORD(len(b))
    assert image_name(h,0,b,ct.byref(size)) and Path(b.value).name.lower()=='game_x64h.exe'
    handles[seat]=(h,item['pid']);target.add(item['pid'])
identities=ThreadIdentities(seats,dest)
nt=ct.WinDLL('ntdll');query=nt.NtQuerySystemInformation;query.argtypes=[wt.DWORD,ct.c_void_p,wt.ULONG,ct.POINTER(wt.ULONG)];buf=ct.create_string_buffer(8*1024*1024);n=wt.ULONG();assert ct.sizeof(ct.c_void_p)==8 and THREAD.size==80
try:
    with dest.with_suffix('.csv').open('x',encoding='utf8',newline='') as s,dest.with_suffix('.bin').open('xb') as raw:
        writer=csv.writer(s);writer.writerow(['qpc_s','seat','pid','kernel_100ns','user_100ns','hard_faults_cumulative','threads','sample_cost_ms']);i=0
        while time.monotonic()<deadline:
            t=time.perf_counter();rc=query(5,buf,len(buf),ct.byref(n));assert rc==0;offset=0;snapshot={};out=bytearray()
            while True:
                step,num=struct.unpack_from('<II',buf,offset);pid=struct.unpack_from('<Q',buf,offset+80)[0]
                if pid in target:
                    hard=struct.unpack_from('<I',buf,offset+16)[0];snapshot[pid]=hard,num
                    for j in range(num):
                        k,u,thread_created,_,entry,owner,tid,_,_,sw,state,reason=THREAD.unpack_from(buf,offset+256+j*THREAD.size)
                        assert owner==pid and state<16
                        out.extend(ROW.pack(t,pid,tid,k,u,sw,state,reason))
                        identities.offer(t,pid,tid,thread_created,entry)
                if not step:break
                offset+=step
            if not snapshot:break
            raw.write(out);active=0
            for seat,(h,pid) in handles.items():
                if pid not in snapshot:continue
                e=wt.DWORD()
                if not exit_code(h,ct.byref(e)) or e.value!=259:continue
                created,ended,k,u=(wt.FILETIME() for _ in range(4)); assert process_times(h,ct.byref(created),ct.byref(ended),ct.byref(k),ct.byref(u));active+=1
                writer.writerow([round(t,7),seat,pid,val(k),val(u),*snapshot[pid],round((time.perf_counter()-t)*1000,3)])
            if not active:break
            identities.drain()
            if i%8==0:s.flush();raw.flush()
            i+=1;time.sleep(max(.005,.25-time.perf_counter()+t))
finally:
    identities.close()
    for h,_ in handles.values():close_handle(h)


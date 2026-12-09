"""Arm an x64 native stack capture only in a supervised natural four-seat expedition."""
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from collections import deque
import argparse
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
import re
import sys
import time

ASSETS=Path(__file__).resolve().parent
sys.path.insert(0,str(ASSETS))
from choice_stack_snapshot import acquire, capture, close, modules, filetime
from choice_thread_identity import thread_metadata
from choice_stack_fast import fast_capture,prepare
from choice_stack_snapshot import sym_cleanup
from mifa_choice_wct import api, open_thread, owner, thread_times
from choice_wait_observer import PulseState, nominations, parse_stamp
from frame_threads import ROW

class ThreadRecord(C.Structure):
    _fields_=[("size",W.DWORD),("usage",W.DWORD),("tid",W.DWORD),("pid",W.DWORD),
              ("priority",W.LONG),("delta",W.LONG),("flags",W.DWORD)]

kernel=C.WinDLL('kernel32',use_last_error=True)
thread_list=api(kernel,'CreateToolhelp32Snapshot',W.HANDLE,W.DWORD,W.DWORD)
first_thread=api(kernel,'Thread32First',W.BOOL,W.HANDLE,C.POINTER(ThreadRecord))
next_thread=api(kernel,'Thread32Next',W.BOOL,W.HANDLE,C.POINTER(ThreadRecord))

def bound_thread_times(pids):
    """Open only threads owned by these already verified targets; record creation and CPU."""
    handle=thread_list(4,0)
    if handle==C.c_void_p(-1).value:raise C.WinError(C.get_last_error())
    rows={pid:{} for pid in pids}
    try:
        record=ThreadRecord();record.size=C.sizeof(record)
        more=first_thread(handle,C.byref(record))
        while more:
            if record.pid in rows:
                thread=open_thread(0x0800,False,record.tid)
                if thread:
                    try:
                        born,ended,k,u=(W.FILETIME() for _ in range(4))
                        if owner(thread)==record.pid and thread_times(thread,C.byref(born),C.byref(ended),C.byref(k),C.byref(u)):
                            rows[record.pid][record.tid]=(filetime(born),filetime(k)+filetime(u))
                    finally:close(thread)
            record.size=C.sizeof(record)
            more=next_thread(handle,C.byref(record))
        error=C.get_last_error()
        if error!=18:raise C.WinError(error)
        return rows
    finally:close(handle)

def one_time_presenters(seats,images):
    ids={};groups={}
    rows=bound_thread_times({seats[s]['pid'] for s in images})
    for seat,mods in images.items():
        pid=seats[seat]['pid']
        game=next(m for m in mods if m['name'].lower()=='game_x64h.exe')
        matches=[];targets={}
        first=min(rows[pid],key=lambda tid:rows[pid][tid][0])
        targets[first]=(rows[pid][first][0],'initial_thread')
        for tid,(born,_) in rows[pid].items():
            _,name,status,address=thread_metadata(pid,tid,born)
            if status=='ok' and address==game['base']+0x85d0e0:
                targets[tid]=(born,'game_dispatch_entry')
                if name.lower()=='0xdd100001':
                    matches.append((tid,born));targets[tid]=(born,'presenter')
        if len(matches)==1:ids[seat]=matches[0]
        groups[seat]=targets
    return ids,groups

def previous_cpu(path,pid,until):
    """Select one earlier batch of the supervisor's 250-ms four-client counter."""
    if not path.exists():
        return None,{}
    matching={}
    with path.open('rb') as data:
        size=data.seek(0,2)
        count=size//ROW.size
        data.seek(max(0,count-12000)*ROW.size)
        for q,owner,tid,k,u,_,_,_ in ROW.iter_unpack(data.read((count-min(count,max(0,count-12000)))*ROW.size)):
            if owner==pid and q<=until:
                matching.setdefault(q,{})[tid]=k+u
    if not matching:
        return None,{}
    latest=max(matching)
    return latest,matching[latest]

def monitor(room,on_demand=False):
    room=room.resolve(strict=True)
    if room.parent!=ASSETS.parent/'maps/EntryMap/script/.log' or not re.fullmatch('[0-9a-f]{32}',room.name):
        raise ValueError('This observer needs the active local four-seat run')
    perf=room/'performance'
    data=json.loads((perf/'seat_processes.json').read_text(encoding='utf8'))
    seats=data['seats']
    if data['run']!=room.name or set(seats)!=set('1234') or data['players']!=4:
        raise ValueError('Invalid binding of four seats')
    if (perf/'seat_exits.json').exists() or (perf/'stop_present').exists():
        raise ValueError('Run already ended')
    dest=perf/'choice-stacks'
    dest.mkdir()
    start=time.perf_counter();own_cpu=time.process_time()
    bound={};images={};logs={};remainders={};states={};errors={};peer_pulses={}
    nominations_by_seat={};refresh=0.;pending=None;attempted=set();finished=[];next_capture=0.
    with ExitStack() as stack:
        receipt=stack.enter_context((dest/'captures.jsonl').open('x',encoding='utf8'))
        for seat,meta in seats.items():
            if str(meta['image']).lower()!='game_x64h.exe' or not re.fullmatch('lua_player0'+seat+r'_[^/\\]+\.log',meta['log']):
                raise ValueError('Unexpected renderer or log')
            logs[seat]=stack.enter_context((room/meta['log']).open('rb',buffering=0))
            remainders[seat]=b'';states[seat]=PulseState();peer_pulses[seat]=deque(maxlen=2)
            try:
                h=acquire(meta['pid'],meta['process_start_filetime'],meta['image'],allow_va_clone=not on_demand)
                stack.callback(close,h);bound[seat]=h
                images[seat]=modules(meta['pid'])
            except OSError as exc:
                errors[seat]=str(exc)
        if on_demand:
            nominations_by_seat,groups=one_time_presenters(seats,images)
            for seat,process in bound.items():
                prepare(process,images[seat]);stack.callback(sym_cleanup,process)
        executor=stack.enter_context(ThreadPoolExecutor(max_workers=1))
        silence=.120 if on_demand else .185
        (dest/'armed.json').write_text(json.dumps(dict(run=room.name,bound=list(bound),
                     errors=errors,armed_qpc=time.perf_counter(),natural_trigger_s=silence,
                     on_demand_threads=on_demand,initial_presenters=nominations_by_seat,
                     preselected_threads=groups if on_demand else {},
                     control='none; missed pulses only',module_counts={s:len(x) for s,x in images.items()}),indent=2))
        def complete(future,metadata):
            try:
                sample=future.result()
            except Exception as exc:
                sample=dict(error_type=type(exc).__name__,error=str(exc))
            row=dict(**metadata,sample=sample)
            receipt.write(json.dumps(row,ensure_ascii=False)+'\n')
            receipt.flush();finished.append(metadata)
        while time.perf_counter()-start<1150 and len(bound)>0:
            if (perf/'seat_exits.json').exists() or (perf/'stop_present').exists():
                break
            now=time.perf_counter()
            if not on_demand and now>=refresh and len(nominations_by_seat)<4:
                nominations_by_seat=nominations(perf/'choice-cpu/thread-identities.csv',seats)
                refresh=now+1.
            for seat,source in logs.items():
                chunk=source.read(256*1024)
                if not chunk:continue
                lines=(remainders[seat]+chunk).split(b'\n')
                remainders[seat]=lines.pop()
                for line in lines:
                    item=parse_stamp(line,room.name.encode(),seat.encode())
                    if item:
                        states[seat].add(item)
                        if item[2]=='open':peer_pulses[seat].clear()
                        elif item[2]=='pulse':peer_pulses[seat].append(item[0])
            if pending and pending[0].done():
                complete(*pending);pending=None;next_capture=time.perf_counter()+2
            if pending is None and len(attempted)<5 and time.perf_counter()>=next_capture:
                now=time.perf_counter()
                candidates=[]
                for seat,state in states.items():
                    if seat not in bound or seat not in nominations_by_seat or state.opened is None or state.tick in attempted:
                        continue
                    age=now-state.latest
                    if age<0 or now-state.opened>4:continue
                    peers={s:other.latest for s,other in states.items()
                           if s!=seat and other.opened is not None and other.tick==state.tick}
                    live_peers=[t for s,t in peers.items() if 0<=now-t<=.15 and t-state.latest>=.1
                                and (not on_demand or len(peer_pulses[s])==2 and peer_pulses[s][0]>state.latest)]
                    if age>=silence and len(live_peers)>=(2 if on_demand else 1):
                        candidates.append((0,-age,seat,'natural_silence',peers))
                if candidates and (not on_demand or len(candidates)==1):
                    _,_,seat,why,peers=min(candidates)
                    s=states[seat];pid=seats[seat]['pid']
                    tid,born=nominations_by_seat[seat]
                    attempted.add(s.tick)
                    q,baseline=(None,None) if on_demand else previous_cpu(perf/'choice-cpu/threads.bin',pid,now-.25)
                    desc=dict(run=room.name,seat=seat,tick=s.tick,trigger=why,menu_open=s.opened,last_pulse=s.latest,
                              requested=now,peer_times=peers,peer_last_two={k:list(peer_pulses[k]) for k in peers},
                              cpu_reference=q,presenter_tid=tid,presenter_created=born)
                    if on_demand:
                        future=executor.submit(fast_capture,bound[seat],pid,groups[seat],images[seat])
                    else:
                        future=executor.submit(capture,bound[seat],pid,{tid:'presenter'},images[seat],baseline)
                    pending=future,desc
            time.sleep(.0125 if on_demand else .025)
        if pending:
            complete(*pending)
    (dest/'receipt.json').write_text(json.dumps(dict(run=room.name,start=start,end=time.perf_counter(),
                    own_cpu_s=time.process_time()-own_cpu,attempted=len(attempted),finished=finished,identity_errors=errors,
                    pulses={s:dict(v.counts) for s,v in states.items()}),indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room',type=Path)
    parser.add_argument('--on-demand',action='store_true')
    args=parser.parse_args()
    monitor(args.room,args.on_demand)

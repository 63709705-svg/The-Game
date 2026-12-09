"""Arm an x64 native stack capture only in a supervised natural four-seat expedition."""
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
from pathlib import Path
import re
import sys
import time

ASSETS=Path(__file__).resolve().parent
sys.path.insert(0,str(ASSETS))
from choice_stack_snapshot import acquire, capture, close, modules
from choice_wait_observer import PulseState, nominations, parse_stamp
from frame_threads import ROW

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

def monitor(room):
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
    start=time.perf_counter()
    bound={};images={};logs={};remainders={};states={};errors={}
    nominations_by_seat={};refresh=0.;pending=None;attempted=set();finished=[]
    with ExitStack() as stack:
        executor=stack.enter_context(ThreadPoolExecutor(max_workers=1))
        receipt=stack.enter_context((dest/'captures.jsonl').open('x',encoding='utf8'))
        for seat,meta in seats.items():
            if str(meta['image']).lower()!='game_x64h.exe' or not re.fullmatch('lua_player0'+seat+r'_[^/\\]+\.log',meta['log']):
                raise ValueError('Unexpected renderer or log')
            logs[seat]=stack.enter_context((room/meta['log']).open('rb',buffering=0))
            remainders[seat]=b'';states[seat]=PulseState()
            try:
                h=acquire(meta['pid'],meta['process_start_filetime'],meta['image'])
                stack.callback(close,h);bound[seat]=h
                images[seat]=modules(meta['pid'])
            except OSError as exc:
                errors[seat]=str(exc)
        (dest/'armed.json').write_text(json.dumps(dict(run=room.name,bound=list(bound),
                     errors=errors,armed_qpc=time.perf_counter(),natural_trigger_s=.185,
                     control='P2 tick5334, continuing local pulses',module_counts={s:len(x) for s,x in images.items()}),indent=2))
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
            if now>=refresh and len(nominations_by_seat)<4:
                nominations_by_seat=nominations(perf/'choice-cpu/thread-identities.csv',seats)
                refresh=now+1.
            for seat,source in logs.items():
                chunk=source.read(256*1024)
                if not chunk:continue
                lines=(remainders[seat]+chunk).split(b'\n')
                remainders[seat]=lines.pop()
                for line in lines:
                    item=parse_stamp(line,room.name.encode(),seat.encode())
                    if item:states[seat].add(item)
            if pending and pending[0].done():
                complete(*pending);pending=None
            if pending is None and len(attempted)<5:
                now=time.perf_counter()
                candidates=[]
                for seat,state in states.items():
                    if seat not in bound or seat not in nominations_by_seat or state.opened is None or (seat,state.tick) in attempted:
                        continue
                    age=now-state.latest
                    if age<0 or now-state.opened>4:continue
                    peers={s:other.latest for s,other in states.items() if s!=seat and other.tick==state.tick}
                    live_peers=[t for t in peers.values() if 0<=now-t<=.15 and t-state.latest>=.1]
                    if age>=.185 and live_peers:
                        candidates.append((0,-age,seat,'natural_silence',peers))
                    elif seat=='2' and state.tick==5334 and 0.18<now-state.opened<.45 and age<.075 and len(peers)>=2:
                        candidates.append((1,-age,seat,'matched_normal_control',peers))
                if candidates:
                    _,_,seat,why,peers=min(candidates)
                    s=states[seat];pid=seats[seat]['pid']
                    tid,born=nominations_by_seat[seat]
                    attempted.add((seat,s.tick))
                    q,baseline=previous_cpu(perf/'choice-cpu/threads.bin',pid,now-.25)
                    desc=dict(run=room.name,seat=seat,tick=s.tick,trigger=why,menu_open=s.opened,last_pulse=s.latest,
                              requested=now,peer_times=peers,cpu_reference=q,presenter_tid=tid,presenter_created=born)
                    future=executor.submit(capture,bound[seat],pid,{tid:'presenter'},images[seat],baseline)
                    pending=future,desc
            time.sleep(.025)
        if pending:
            complete(*pending)
    (dest/'receipt.json').write_text(json.dumps(dict(run=room.name,start=start,end=time.perf_counter(),
                    attempted=len(attempted),finished=finished,identity_errors=errors,
                    pulses={s:dict(v.counts) for s,v in states.items()}),indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room',type=Path)
    monitor(parser.parse_args().room)

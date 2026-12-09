"""Ask Windows about a single nominated renderer thread when its normal open-menu pulses stall."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import csv
import json
from pathlib import Path
import re
import sys
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from mifa_choice_wct import BoundWct

FIELD=re.compile(rb'\b(\w+)=([^\s]+)')
SILENCE=.150
PEER_ALIVE=.150
REPEAT=.300
MAX_PER_WINDOW=3

def parse_stamp(line,run,seat):
    mark=b' event=NATURAL_MARK ' in line and b' source_event=CHOICE_WORLD ' in line
    if not mark and b' event=NATURAL_CARD_PULSE ' not in line:return None
    r=dict(FIELD.findall(line))
    if r[b'run']!=run or r[b'client']!=seat:raise ValueError('foreign choice marker')
    return (int(r[b'counter_ns'])/1e9,int(r[b'tick']),('open' if r[b'paused']==b'1' else 'close') if mark else 'pulse')

class PulseState:
    def __init__(self):
        self.opened=None;self.tick=None;self.latest=-1.;self.close=-1.
        self.last_query=-1.;self.queries=0;self.counts=defaultdict(int)
    def add(self,stamp):
        when,tick,action=stamp
        if action=='open':
            self.opened=when;self.tick=tick;self.latest=when;self.queries=0;self.last_query=-1.
        elif action=='close':
            self.opened=None;self.close=when;self.latest=when
        elif self.opened is not None:
            self.latest=when
        self.counts[action]+=1

def choose(states,ids,now):
    eligible=[]
    for seat,state in states.items():
        if seat not in ids or state.opened is None or state.queries>=MAX_PER_WINDOW:continue
        if now-state.opened>3.5 or now-state.latest<SILENCE or now-state.last_query<REPEAT:continue
        peers=[q for other,q in states.items() if other!=seat and q.opened is not None and q.tick==state.tick
               and 0<=now-q.latest<=PEER_ALIVE and q.latest-state.latest>=.100]
        if peers:eligible.append((state.queries,-(now-state.latest),seat))
    return min(eligible)[2] if eligible else None

def nominations(path,seats):
    if not path.exists():return {}
    candidates=defaultdict(dict)
    with path.open(encoding='utf-8-sig',errors='replace',newline='') as f:
        for r in csv.DictReader(f):
            seat=r.get('seat')
            if seat not in seats:continue
            if str(seats[seat]['pid'])!=r.get('pid'):continue
            if ((r.get('description') or '').lower()=='0xdd100001' and (r.get('win32_start_module') or '').lower()=='game_x64h.exe'
                    and (r.get('win32_start_rva') or '').lower()=='0x85d0e0'):
                tid=int(r['tid']);born=int(r['thread_creation_filetime'])
                candidates[seat][tid,born]=r
    return {seat:next(iter(values)) for seat,values in candidates.items() if len(values)==1}

def run_study(room):
    room=room.resolve(strict=True);perf=room/'performance'
    root=HERE.parent/'maps/EntryMap/script/.log'
    if room.parent!=root or not re.fullmatch('[0-9a-f]{32}',room.name):
        raise ValueError('expected an active natural expedition under this project')
    manifest=json.loads((perf/'seat_processes.json').read_text(encoding='utf-8'))
    seats=manifest['seats']
    if manifest['run']!=room.name or set(seats)!=set('1234'):raise ValueError('four bound seats required')
    dest=perf/'choice-wait'
    dest.mkdir()
    states={s:PulseState() for s in seats}
    remainders={s:b'' for s in seats};discovery={};lookup={}
    pending=None;context=None;attempts=0;max_lag=0.;next_ids=0.;polls=0
    cpu_start=time.process_time();start=time.perf_counter();reason='deadline'
    def accept(future,meta,out):
        try:
            row=future.result()
        except Exception as exc:
            row={'status':'query_failed','error_type':type(exc).__name__,'message':str(exc)}
        row.update(meta);out.write(json.dumps(row,ensure_ascii=False)+'\n');out.flush()
    with ExitStack() as resources:
        wct=resources.enter_context(BoundWct.from_run(room))
        executor=resources.enter_context(ThreadPoolExecutor(max_workers=1))
        output=resources.enter_context((dest/'wait_chains.jsonl').open('x',encoding='utf-8'))
        markers=resources.enter_context((dest/'menu_receipts.csv').open('x',encoding='utf-8',newline=''))
        writer=csv.writer(markers);writer.writerow(('seat','tick','action','event_qpc','observed_qpc','lag_ms'))
        files={}
        for seat,entry in seats.items():
            path=room/entry['log']
            if path.parent!=room or not re.fullmatch('lua_player0'+seat+r'_[^/\\]+\.log',path.name):
                raise ValueError('invalid bound seat log')
            files[seat]=resources.enter_context(path.open('rb',buffering=0))
        while time.perf_counter()-start<1150:
            now=time.perf_counter();polls+=1
            if (perf/'stop_present').exists() or (perf/'seat_exits.json').exists():reason='run_finished';break
            if len(lookup)<4 and now>=next_ids:
                lookup=nominations(perf/'choice-cpu/thread-identities.csv',seats)
                for s,v in lookup.items():discovery.setdefault(s,dict(tid=v[0],created=v[1],at_qpc=now))
                next_ids=now+.5
            for seat,source in files.items():
                chunk=source.read(256*1024)
                if not chunk:continue
                lines=(remainders[seat]+chunk).split(b'\n');remainders[seat]=lines.pop()
                for line in lines:
                    stamp=parse_stamp(line,room.name.encode('ascii'),seat.encode('ascii'))
                    if stamp is None:continue
                    observed=time.perf_counter()
                    states[seat].add(stamp)
                    if stamp[2]!='pulse':
                        lag=(observed-stamp[0])*1000
                        max_lag=max(max_lag,lag)
                        writer.writerow((seat,stamp[1],stamp[2],stamp[0],observed,round(lag,3)))
            if pending and pending.done():
                accept(pending,context,output);pending=None
            measured=time.perf_counter()
            seat=None if pending else choose(states,lookup,measured)
            if seat:
                state=states[seat];state.last_query=measured;state.queries+=1;attempts+=1
                tid,born=lookup[seat]
                context=dict(seat=seat,tick=state.tick,menu_open_qpc=state.opened,latest_local_marker_qpc=state.latest,
                    scheduled_qpc=measured,window_query=state.queries,nominated_tid=tid,
                    quiet_for_ms=round((measured-state.latest)*1000,3),
                    peer_latest_qpc={s:q.latest for s,q in states.items() if s!=seat and q.opened is not None and q.tick==state.tick})
                pending=executor.submit(wct.sample,int(seats[seat]['pid']),tid,born)
            if polls%20==0:markers.flush()
            time.sleep(max(.005,.040-(time.perf_counter()-now)))
        if pending:accept(pending,context,output)
    (dest/'receipt.json').write_text(json.dumps(dict(run=room.name,started_qpc=start,ended_qpc=time.perf_counter(),
        reason=reason,own_cpu_s=time.process_time()-cpu_start,log_polls=polls,requested_chains=attempts,
        nominated_presenters=discovery,markers={s:dict(q.counts) for s,q in states.items()},max_open_close_detection_ms=max_lag,
        minimum_silence_ms=150,minimum_peer_lead_ms=100,repeat_ms=300,max_queries_per_seat_window=MAX_PER_WINDOW,
        methodology='Same-process WCT only after the target seat misses native menu pulses and another seat in that same menu is active; offline DXGI-TID match required.'),indent=2),encoding='utf-8')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('room',type=Path)
    run_study(parser.parse_args().room)

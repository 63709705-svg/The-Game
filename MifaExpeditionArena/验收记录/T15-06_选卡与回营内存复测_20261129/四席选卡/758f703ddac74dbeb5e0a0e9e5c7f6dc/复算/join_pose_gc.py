"""Compare an existing SDK collector's timed collection and flush with the four native presents."""
import csv
import json
from pathlib import Path
import re
import sys

def dump(path, rows, fields):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fields);w.writeheader();w.writerows(rows)

def main(room, out):
    with (out/'pose_native.csv').open(encoding='utf-8-sig',newline='') as f:menus=list(csv.DictReader(f))
    summary=json.loads((out/'pose_summary.json').read_text(encoding='utf-8-sig'))
    seats=json.loads((room/'performance/seat_processes.json').read_text(encoding='utf-8-sig'))['seats']
    raw=[];coverage=[]
    for seat, row in seats.items():
        sequence=[];ends=[];streams=set();close=max(int(m['world_close']) for m in menus if m['seat']==seat)
        first=min(int(m['open_ns']) for m in menus if m['seat']==seat)
        for line in (room/row['log']).open(encoding='utf-8-sig',errors='replace'):
            if '[MIFA_POSE_GC_COVER]' not in line and '[MIFA_CHOICE_GC]' not in line:continue
            kv=dict(re.findall(r'\b(\w+)=([^\s]+)',line))
            assert kv['run']==room.name
            if '[MIFA_POSE_GC_COVER]' in line:
                sequence.append(int(kv['seen']));ends.append(int(kv['counter_ns']));streams.add(int(kv['stream_open']));continue
            a,g,b=(int(kv[k]) for k in ('begin_ns','gc_end_ns','end_ns'))
            assert a<=g<=b and b-a>20_000_000
            window=[m for m in menus if m['seat']==seat and a<int(m['world_close']) and b>int(m['open_ns'])]
            stalls=[m for m in summary['slow'] if str(m['seat'])==seat and a<int(m['end_ns']) and b>int(m['start_ns'])]
            raw.append(dict(seat=seat,start_ns=a,gc_end_ns=g,end_ns=b,total_ms=(b-a)/1e6,gc_ms=(g-a)/1e6,
                            flush_and_bookkeeping_ms=(b-g)/1e6,lua_kib=kv['lua_kib'],menu_sequences=','.join(m['sequence'] for m in window),
                            slow_intervals=','.join(f"{m['source']}/{m['sequence']}" for m in stalls)))
        assert sequence and sequence==list(range(1,sequence[-1]+1,64))
        coverage.append(dict(seat=seat,verified_callbacks_at_least=sequence[-1],file_open_states=','.join(map(str,sorted(streams))),first_mark_ns=ends[0],
                             last_mark_ns=ends[-1],first_world_ns=first,last_world_close_ns=close,
                             starts_before_first_menu=ends[0]<=first,last_mark_after_last_menu=ends[-1]>=close))
    dump(out/'gc_callbacks_over20ms.csv',raw,['seat','start_ns','gc_end_ns','end_ns','total_ms','gc_ms','flush_and_bookkeeping_ms','lua_kib','menu_sequences','slow_intervals'])
    dump(out/'gc_coverage.csv',coverage,list(coverage[0]))
    print('SDK slow collection or flush',len(raw),'crossing world menus',sum(bool(r['menu_sequences']) for r in raw),'overlapping long presents',sum(bool(r['slow_intervals']) for r in raw))

if __name__=='__main__':main(*(Path(p) for p in sys.argv[1:]))

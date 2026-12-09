from __future__ import annotations
import csv, json, re, sys
from pathlib import Path
from collections import defaultdict
from math import isclose

ROOMS = {'旧面板':'172963b3703c4edfa0b3a8ca1522e7c4','修后四活':'ab9b788685574cfdb6076bf16f11a189'}
PULSE = b'NATURAL_CARD_PULSE'
TRACE = b'NATURAL_CARD_TRACE'
MARK = b'NATURAL_MARK'
FIELDS = re.compile(rb'\b([a-z_]+)=([^\s]+)')


def get_seats(folder, ticks):
    events = defaultdict(list)
    for path in sorted(folder.glob('lua_player0[1-4]_*.log')):
        seat = int(re.search('player0([1-4])',path.name)[1])
        with path.open('rb') as f:
            for raw in f:
                if b' event=NATURAL_CARD_' not in raw and b' event=NATURAL_MARK ' not in raw:
                    continue
                d = dict(FIELDS.findall(raw.partition(b'[MIFA] ')[2]))
                tick = int(d[b'tick'])
                if tick not in ticks:
                    continue
                assert int(d[b'client']) == seat and d[b'run'].decode() == folder.name
                event = d[b'event']
                if event == PULSE:
                    op = 'pulse'
                elif event == TRACE:
                    op = d[b'action'].decode()
                elif d.get(b'source_event') == b'CHOICE_WORLD':
                    op = 'pause' if d[b'paused']==b'1' else 'resume'
                else:
                    continue
                events[(tick,seat)].append((int(d[b'counter_ns'])/1e9,op,
                                           int(d.get(b'source',0)),d.get(b'accepted')==b'1'))
    return events


def run(folder,label):
    with (folder/'DXGI'/'slow_choice_presents.csv').open(encoding='utf-8-sig',newline='') as f:
        hits = sorted((r for r in csv.DictReader(f) if float(r['ms'])>=1000),key=lambda r:int(r['tick']))
    events = get_seats(folder, {int(r['tick']) for r in hits})
    joined=[]
    for hit in hits:
        tick,who=int(hit['tick']),int(hit['seat'])
        a,b=float(hit['from_qpc']),float(hit['to_qpc'])
        assert isclose((b-a)*1000,float(hit['ms']),abs_tol=.004)
        for observer in range(1,5):
            es=events[tick,observer]
            def one(op,source=0):
                ts=[q for q,kind,src,accepted in es if kind==op and (not source or src==source)]
                if len(ts)!=1: raise ValueError((folder.name,tick,observer,op,source,ts))
                return ts[0]
            send=one('CHOICE_INPUT_SENT',observer)
            touch=one('touch_begin')
            acknowledgement={src:q for q,op,src,ok in es if op=='CHOICE_INPUT_SYNC' and ok}
            assert set(acknowledgement)=={1,2,3,4}
            pulses=[q for q,op,src,ok in es if op=='pulse' and a<q<b]
            confirmed=[src for src,q in acknowledgement.items() if a<q<b]
            joined.append(dict(room=label,run=folder.name,tick=tick,stalled_seat=who,observing_seat=observer,
                         gap_start_qpc=a,gap_end_qpc=b,interval_ms=float(hit['ms']),
                         observed_control_pulses_in_interval=len(pulses),
                         own_button_begin_after_gap_start_ms=round((touch-a)*1000,3),
                         own_send_after_gap_start_ms=round((send-a)*1000,3),
                         own_send_before_next_present=int(send<b),
                         accepted_sources_inside_gap=','.join(map(str,sorted(confirmed))),
                         stalled_seat_accept_after_gap_end_ms=round((acknowledgement[who]-b)*1000,3),
                         first_peer_accept_to_stalled_seat_accept_ms=round((acknowledgement[who]-min(q for src,q in acknowledgement.items() if src!=who))*1000,3),
                         resume_after_gap_end_ms=round((one('resume')-b)*1000,3),
                         **{f'accepted_p{src}_after_gap_start_ms':round((acknowledgement[src]-a)*1000,3) for src in (1,2,3,4)}))
    return joined


def main():
    local=Path(__file__).resolve().parent
    root=Path(sys.argv[1]) if len(sys.argv)>1 else local.parent
    target=Path(sys.argv[2]) if len(sys.argv)>2 else local/'四端逐次点击与同步.csv'
    rows=[r for label,runid in ROOMS.items() for r in run(root/runid,label)]
    if target:
        with target.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    for r in rows:
        print(r['room'],r['tick'],r['stalled_seat'],r['observing_seat'],
              r['observed_control_pulses_in_interval'],r['own_button_begin_after_gap_start_ms'],
              r['accepted_sources_inside_gap'],r['stalled_seat_accept_after_gap_end_ms'],r['resume_after_gap_end_ms'])


if __name__=='__main__':
    main()


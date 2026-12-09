"""Join captured native windows to actual card identities, prior displays and peer intervals."""
import csv
import json
from pathlib import Path
import re
import sys

def read(path):
    with path.open(encoding='utf-8-sig',newline='') as src:return list(csv.DictReader(src))

def inspect(room):
    timelines={};bounds={};slow_peers=[]
    for logfile in sorted(room.glob('lua_player0*.log')):
        seat=int(logfile.name[10:12]);timelines[seat]=[];bounds[seat]={}
        for line in logfile.open('rb'):
            if b'action=cards_visible' not in line and b'action=layout_end' not in line:continue
            fields=dict(re.findall(rb'\b(\w+)=([^\s]+)',line));tick=int(fields[b'tick'])
            if fields[b'action']==b'cards_visible':
                timelines[seat].append((tick,fields[b'options'].decode()))
            else:bounds[seat][tick]=int(fields[b'counter_ns'])/1e9
    windows={(int(r['seat']),int(r['tick'])):r for r in read(room/'DXGI/choice_windows.csv')}
    probes=[json.loads(s) for s in (room/'performance/choice-stacks/captures.jsonl').read_text().splitlines()]
    for s in probes:
        tick,slow=int(s['tick']),int(s['seat'])
        for seat in range(1,5):
            w=windows[seat,tick];cards=[(t,ids) for t,ids in timelines[seat] if t==tick]
            earlier=[t for t,ids in timelines[seat] if t<tick and ids==cards[0][1]]
            slow_peers.append(dict(tick=tick,stalled_seat=slow,seat=seat,
                offers=w['offers'],choices=w['choices'],cards_rendered='/'.join(ids for t,ids in cards),
                prior_exact_visual=len(earlier),prior_ticks=' '.join(map(str,earlier)),
                whole_menu_peak_ms=w['max_ms'],including_edges_ms=w['peak_including_edges'],
                layout_return_qpc=bounds[seat].get(tick)))
    return slow_peers

if __name__=='__main__':
    room=Path(sys.argv[1]);rows=inspect(room)
    with (room/'捕获拍逐席卡面与同组对照.csv').open('w',encoding='utf-8-sig',newline='') as dest:
        columns=('tick','stalled_seat','seat','offers','choices','cards_rendered','prior_exact_visual',
                 'prior_ticks','whole_menu_peak_ms','including_edges_ms','layout_return_qpc')
        writer=csv.DictWriter(dest,fieldnames=columns);writer.writeheader();writer.writerows(rows)
    for r in rows:
        if r['stalled_seat']==r['seat']:print(r)

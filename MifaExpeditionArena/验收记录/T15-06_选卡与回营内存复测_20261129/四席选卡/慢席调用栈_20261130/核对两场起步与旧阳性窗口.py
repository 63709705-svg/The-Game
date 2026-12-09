"""Compare identical in-game event fields and real menu windows across both native rooms."""
import csv
import hashlib
import json
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'ab9b788685574cfdb6076bf16f11a189'
ROOMS=['aa1acec455174d8f894904dd85ea834e','40e4dfe6d4b6454b9487706d3eb8808c',
       'd1fb76942f744b268e1377dd28faebd6','f046de4525244b269f7277738602ce30',
       'ccbc85d6f0f34e299fd6b958d647583d']
EVENTS=('NATURAL_STEER','ENEMY_SPAWN','CAST_COMMITTED','PACE_CHOICE','CHOICE_WORLD','NATURAL_POP')
PATTERN=re.compile(rb'\[MIFA\] client=2 round=1 mode=manual tick=(\d+) event=(\w+) (.+?) run=[0-9a-f]+\s*$')

def rows(folder):
    parts={ev:[] for ev in EVENTS}
    with (folder/'lua_player02_test_account2.log').open('rb') as f:
        for raw in f:
            r=PATTERN.search(raw)
            if not r:continue
            tick,event,detail=r.groups();kind=event.decode()
            if kind not in parts:continue
            detail=re.sub(rb'\bcounter_ns=\d+\s*',b'',detail).decode('utf8')
            parts[kind].append((int(tick),detail))
    return parts

def open_csv(file):
    with file.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def write(name,rows):
    with (HERE/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def main():
    original=rows(OLD)
    events=[];peaks=[]
    gaps=[x for x in open_csv(OLD/'DXGI/slow_choice_presents.csv') if float(x['ms'])>=1000]
    baseline={(r['seat'],r['tick']):r for r in open_csv(OLD/'DXGI/choice_windows.csv')}
    for id in ROOMS:
        folder=HERE/id
        if not (folder/'DXGI/choice_windows.csv').exists():continue
        trial=rows(folder)
        for ev in EVENTS:
            a,b=original[ev],trial[ev]
            first=next((n for n,(x,y) in enumerate(zip(a,b)) if x!=y),min(len(a),len(b)))
            events.append(dict(run=id,event=ev,old=len(a),new=len(b),matching_prefix=first,
            exact_full_sequence=int(a==b),
            old_first_difference=json.dumps(a[first],ensure_ascii=False) if first<len(a) else '',
            new_first_difference=json.dumps(b[first],ensure_ascii=False) if first<len(b) else ''))
        new={(r['seat'],r['tick']):r for r in open_csv(folder/'DXGI/choice_windows.csv')}
        for g in gaps:
            key=g['seat'],g['tick']
            r=new.get(key)
            peaks.append(dict(run=id,seat=key[0],tick=key[1],old_gap_ms=g['ms'],menu_at_same_tick=int(bool(r)),
                dxgi_max_ms=r['max_ms'] if r else '',includes_edges_ms=r['peak_including_edges'] if r else '',
                matched_offers=int(r['offers']==baseline[key]['offers']) if r else '',
                matched_choices=int(r['choices']==baseline[key]['choices']) if r else ''))
    write('两场与旧房逐事件对齐.csv',events)
    write('旧三个阳性窗口与新房对照.csv',peaks)
    for r in events:print(r['run'][:5],r['event'],r['matching_prefix'],r['old'],r['new'])
    print(peaks)

if __name__=='__main__':main()

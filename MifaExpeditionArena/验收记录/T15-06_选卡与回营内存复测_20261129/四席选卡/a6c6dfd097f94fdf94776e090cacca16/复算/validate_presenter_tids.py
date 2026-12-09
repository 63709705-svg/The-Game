"""Check every nominated renderer against this capture's real primary swap-chain thread IDs."""
from collections import Counter
from pathlib import Path
import csv,json,sys
room=Path(sys.argv[1])
def get(path): return json.loads(path.read_text(encoding='utf-8-sig'))
def csvs(path):
    with path.open(encoding='utf-8-sig',newline='') as f: yield from csv.DictReader(f)
manifest=get(room/'performance/seat_processes.json')
nom=get(room/'performance/choice-wait/receipt.json')
claims=get(room/'DXGI/choice_frames.json')['seats']
freq=get(room/'performance/frame_capture.json')['clock_start']['frequency_hz']
seat_by_pid={int(p['pid']):s for s,p in manifest['seats'].items()}
windows={s:[] for s in seat_by_pid.values()}
for w in csvs(room/'DXGI/choice_windows.csv'): windows[w['seat']].append((float(w['open_qpc']),float(w['close_qpc'])))
counts={s:Counter() for s in windows}; menus={s:Counter() for s in windows}
for r in csvs(room/'DXGI/dxgi_frames.csv'):
    s=seat_by_pid.get(int(r['ProcessId']))
    if not s or int(r['SwapChainAddress'],16)!=int(claims[s]['swapchain'],16):continue
    tid=int(r['ThreadId']);q=int(r['QpcTime'])/freq;counts[s][tid]+=1
    if any(a<=q<=b for a,b in windows[s]):menus[s][tid]+=1
data={}
for s,sent in nom['nominated_presenters'].items():
    first=min(a for a,b in windows[s])
    data[s]=dict(candidate=sent['tid'],candidate_known_before_first_open_ms=round(1000*(first-sent['at_qpc']),3),
                 actual_primary_submissions_by_tid=dict(counts[s]),actual_menu_submissions_by_tid=dict(menus[s]),
                 candidate_matches_every_submission=set(counts[s])=={sent['tid']})
out=room/'实际呈现线程身份.json';out.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
for s,x in data.items():print(s,x['candidate'],x['candidate_matches_every_submission'],x['candidate_known_before_first_open_ms'])

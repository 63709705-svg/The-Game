"""Count Windows thread states for verified presenter TIDs in a room without slow menu frames."""
from pathlib import Path
from collections import Counter,defaultdict
import struct,csv,json,sys
room=Path(sys.argv[1])
cpu=Path(sys.argv[2])
def j(p):return json.loads(p.read_text(encoding='utf-8-sig'))
nom=j(room/'实际呈现线程身份.json')
manifest=j(room/'performance/seat_processes.json')
def csvrows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:yield from csv.DictReader(f)
win=defaultdict(list)
for r in csvrows(room/'DXGI/choice_windows.csv'):
    win[r['seat']].append((float(r['open_qpc']),float(r['close_qpc'])))
binding={(int(manifest['seats'][s]['pid']),v['candidate']):s for s,v in nom.items() if v['candidate_matches_every_submission']}
assert len(binding)==4
groups=defaultdict(Counter)
record=struct.Struct('<dIIQQIHH')
with (cpu/'threads.bin').open('rb') as f:
    for raw in iter(lambda:f.read(record.size*8192),b''):
        for t,pid,tid,k,u,sw,state,why in record.iter_unpack(raw):
            s=binding.get((pid,tid))
            if not s:continue
            period='inside_menu' if any(a<=t<=b for a,b in win[s]) else 'outside_menu'
            state_key=f'state_{state}_reason_{why}' if state==5 else f'state_{state}'
            groups[s,period][state_key]+=1
out={s:{period:dict(groups[s,period]) for period in ('inside_menu','outside_menu')} for s in nom}
(room/'实测呈现线程状态.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
for period in ('inside_menu','outside_menu'):
    merged=sum((groups[s,period] for s in nom),Counter())
    print(period,'total',sum(merged.values()),'state5_reason15',merged['state_5_reason_15'],'state5_reason6',merged['state_5_reason_6'],'running',merged['state_2'])

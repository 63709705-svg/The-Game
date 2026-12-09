"""Compare all strictly matched published menus and inspect the five actual pre-fix slow seats."""
import csv
import importlib.util
import json
from pathlib import Path
import sys

here=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('inputs',here/'核对两场起步与旧阳性窗口.py')
events=importlib.util.module_from_spec(spec);spec.loader.exec_module(events)
old=here/'f046de4525244b269f7277738602ce30'
def records(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def by_window(room,source):
    return {(r['seat'],r['tick']):r for r in records(room/source/'choice_windows.csv')}

def analyze(new):
    matched=[];summary={};slow=set()
    for ln in (old/'performance/choice-stacks/captures.jsonl').read_text(encoding='utf8').splitlines():
        d=json.loads(ln);slow.add((d['seat'],str(d['tick'])))
    for source in ('DXGI','FrameView'):
        a,b=by_window(old,source),by_window(new,source)
        for key,v in a.items():
            w=b.get(key)
            if w is None or v['offers']!=w['offers'] or v['choices']!=w['choices']:continue
            matched.append(dict(source=source,seat=key[0],tick=key[1],offers=v['offers'],selection=v['choices'],
                sampled_slow_before=int(key in slow),before_ms=v['max_ms'],after_ms=w['max_ms'],
                before_including_edges_ms=v['peak_including_edges'],after_including_edges_ms=w['peak_including_edges'],
                before_frames=int(v['frames']),after_frames=int(w['frames']),before_coverage=v['coverage_pct'],
                after_coverage=w['coverage_pct']))
        rows=[t for t in matched if t['source']==source]
        comparable=[t for t in rows if t['before_frames']>0 and t['after_frames']>0]
        item={'before_windows':len(a),'after_windows':len(b),'same_tick_cards_and_choices':len(rows),
              'windows_with_frames_in_both_rooms':len(comparable)}
        for k in ('before','after'):
            vs=[float(t[k+'_ms']) for t in comparable]
            item[k]={'max_ms':max(vs),'windows_over50':sum(v>50 for v in vs),'windows_over200':sum(v>200 for v in vs),
                     'windows_over1000':sum(v>1000 for v in vs),'frames':sum(t[k+'_frames'] for t in comparable)}
        summary[source]=item
    before,after=events.rows(old),events.rows(new)
    seqs={}
    for k,a in before.items():
        b=after[k];n=next((i for i,(v,w) in enumerate(zip(a,b)) if v!=w),min(len(a),len(b)))
        seqs[k]=dict(before=len(a),after=len(b),matching_prefix=n,all_before_matched=(n==len(a)))
    outcome=dict(before_run=old.name,after_run=new.name,matched_sources=summary,matched_actual_event_prefixes=seqs,
                 five_previously_sampled=[t for t in matched if t['source']=='DXGI' and t['sampled_slow_before']])
    dest=here/'同条件文字修前后逐席帧时.csv'
    with dest.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(matched[0]));writer.writeheader();writer.writerows(matched)
    (here/'同条件文字修前后摘要.json').write_text(json.dumps(outcome,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps(outcome,ensure_ascii=False))

if __name__=='__main__':
    analyze(Path(sys.argv[1]))

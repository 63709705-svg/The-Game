"""Measure allocations with the FovSystem binding on the original target's sampled stack."""
from bisect import bisect_right
from collections import Counter
from pathlib import Path
import csv
import json
import sys

here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'playtest_assets'/'heap_etl_report.py').is_file())
sys.path.insert(0,str(project/'playtest_assets'))
import heap_etl_report as reader

def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
regions=read(here/'普通怪堆栈映像元数据.json')
survivors=read(here/'普通怪清理后全部分配栈.json')
names={r['return_rva'] for r in regions['candidate_frames'] if r['rtti_vtable_members']
       and all('FovSystem@framecore' in c['class'] for c in r['rtti_vtable_members'])}
observed=[s for s in survivors['stacks'] if any('Game_x64h.exe+'+r in s['stack'] for r in names)]
assert len(observed)==4
selected={tuple(row['stack']):index+1 for index,row in enumerate(observed)}

folder=next((project/'验收记录').glob('*/结算内存/07_单进程堆短测/02_原生压缩完整窗口'))
perf=folder/'performance'
meta=read(perf/'solo-heap.json')
pid,hz=meta['pid'],meta['qpc_frequency_hz']
ledger=reader.Ledger(reader.native_intervals(next(folder.glob('lua_player01_*.log')),meta['run'],hz),pid)
reader.read_etl(perf/'solo-heap.etl',ledger.event)
ledger.snapshot('trace_end')
work='block02_direct_work'
births=[b for b in ledger.windows['block02_direct_after'] if b.phase==work]
stacks,counts,events,ident,quality,matches=reader.stack_replay(perf/'solo-heap.etl',pid,{b.key for b in births},ledger.allocation_keys)
assert quality['overall']['exact']==quality['overall']['events']==900926
label=reader.module_resolver(meta['modules_before'])
ids={}
for b in births:
    candidates={tuple(label(ip) for ip in st if 0<ip<(1<<63)) for st in stacks[b.key]}
    if len(candidates)!=1 or counts[b.key]!=1: continue
    num=selected.get(candidates.pop())
    if num is None: continue
    site=matches[(b.key[0]<<32)|b.key[1]]
    assert isinstance(site,int) and ids.get(site,num)==num
    ids[site]=num
assert set(ids.values())==set(selected.values())
phase_start=next(a for a,b,n in ledger.spans if n==work)
rows=[]
for k,packed in ledger.allocation_keys.items():
    num=ids.get(matches.get(k))
    if num is None or packed<0: continue
    tick=k>>32
    i=bisect_right(ledger.starts,tick)-1
    phase=ledger.spans[i][2] if i>=0 and tick<ledger.spans[i][1] else 'between_windows'
    rows.append(dict(site=num,phase=phase,qpc=tick,qpc_from_work_ms=round((tick-phase_start)*1000/hz,3),
                     bytes=packed>>6,op=packed&63))
rows.sort(key=lambda x:x['qpc'])
with (here/'视野系统栈全部申请.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
summary=[]
for i,s in enumerate(observed,1):
    items=[r for r in rows if r['site']==i]
    workrows=[r for r in items if r['phase']==work]
    summary.append(dict(site=i,stack=s['stack'],stable_blocks=s['blocks'],stable_B=s['bytes'],
                        end_blocks=s['at_trace_end_blocks'],end_B=s['at_trace_end_bytes'],
                        opcodes=dict(Counter(r['op'] for r in items)),counts_by_stage=dict(Counter(r['phase'] for r in items)),
                        work_sizes=dict(Counter(r['bytes'] for r in workrows)),
                        offset_first_last_ms=[workrows[0]['qpc_from_work_ms'],workrows[-1]['qpc_from_work_ms']]))
(here/'视野系统栈各阶段.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print([(r['site'],r['stable_blocks'],r['stable_B'],r['counts_by_stage'],r['work_sizes']) for r in summary])

"""Pair a WCT query with the exact primary swap-chain thread and QPC interval in the same run."""
import argparse
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
import csv,json,statistics
from pathlib import Path
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def csvrows(p):
    with p.open(encoding='utf-8-sig',newline='') as s:return list(csv.DictReader(s))
def calculate(room,wait,cpu,out):
    m=read(room/'performance/seat_processes.json');summary=read(room/'DXGI/choice_frames.json');wr=read(wait/'receipt.json')
    assert room.name==wr['run']==m['run']==summary['run']
    hz=read(room/'performance/frame_capture.json')['clock_start']['frequency_hz']
    pidmap={v['pid']:s for s,v in m['seats'].items()}
    allframes=defaultdict(list)
    for r in csvrows(room/'DXGI/dxgi_frames.csv'):
        pid=int(r['ProcessId']);seat=pidmap.get(pid)
        if seat is None or int(r['SwapChainAddress'],16)!=int(summary['seats'][seat]['swapchain'],16):continue
        t=int(r['QpcTime'])/hz;ms=float(r['MsBetweenPresents'])
        allframes[seat].append(dict(start=t-ms/1000,end=t,ms=ms,end_tid=int(r['ThreadId']),begin_tid=int(r['PreviousThreadId'])))
    for v in allframes.values():v.sort(key=lambda q:q['end'])
    ends={s:[r['end'] for r in v] for s,v in allframes.items()}
    windows=csvrows(room/'DXGI/choice_windows.csv')
    slow=[r for r in csvrows(room/'DXGI/slow_choice_presents.csv') if float(r['ms'])>250]
    ids=csvrows(cpu/'thread-identities.csv')
    queries=[];status=Counter()
    for line in (wait/'wait_chains.jsonl').open(encoding='utf-8-sig'):
        if not line.strip():continue
        q=json.loads(line);seat=q['seat'];status[q['status']]+=1
        if 'qpc_start' not in q or q['status']!='ok' or not q.get('nodes'):
            queries.append(dict(raw=q,verified=False,reason=q['status']));continue
        pid=m['seats'][seat]['pid']
        assert q['pid']==pid
        a,b=q['qpc_start'],q['qpc_end'];wanted=q['nominated_tid']
        wins=[w for w in windows if w['seat']==seat and int(w['tick'])==q['tick'] and float(w['open_qpc'])<=a<=b<=float(w['close_qpc'])]
        nearby=allframes[seat][max(0,bisect_left(ends[seat],a)):bisect_left(ends[seat],b)+1]
        inside=[f for f in nearby if f['start']<=a<=b<=f['end']]
        chain=[f for f in inside if f['end_tid']==f['begin_tid']==wanted]
        matched=bool(chain and wins)
        for node in q['nodes']:
            if 'tid' not in node:continue
            possibilities=[e for e in ids if int(e['pid'])==pid and int(e['tid'])==node['tid'] and float(e['first_qpc'])<=b]
            if len(possibilities)==1:
                n=possibilities[0]
                node['recorded_description']=n['description'];node['recorded_entry_module']=n['win32_start_module']
                node['recorded_entry_rva']=n['win32_start_rva']
        queries.append(dict(raw=q,verified=matched,full_menu=bool(wins),fully_in_single_present=len(inside)==1,
             matched_present_interval=chain[0] if chain else None,
             observed_adjacent_present_tids=sorted({f['end_tid'] for f in nearby}|{f['begin_tid'] for f in nearby})))
    witness=[]
    for r in slow:
        seat=r['seat'];tick=int(r['tick']);a=float(r['from_qpc']);b=float(r['to_qpc'])
        sampled=[i for i,q in enumerate(queries) if q['raw']['seat']==seat and q['raw']['tick']==tick and q['verified'] and
                 a-.000002<=q['raw']['qpc_start']<=q['raw']['qpc_end']<=b+.000002]
        witness.append(dict(seat=seat,tick=tick,ms=float(r['ms']),full_verified_wct_query_indices=sampled))
    lag=[float(x['lag_ms']) for x in csvrows(wait/'menu_receipts.csv')]
    result=dict(run=room.name,receipt=wr,wct_status=dict(status),queries=queries,all_menu_peaks_over_250ms=witness,
        menu_event_lag_ms=dict(count=len(lag),median=statistics.median(lag),max=max(lag)) if lag else None,
        limits='WCT can only prove a supported, owner-carrying wait when a verified Present TID and complete sample align. A single thread node without owner is inconclusive.')
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for x in ('room','wait','cpu','out'):p.add_argument(x,type=Path)
    a=p.parse_args();r=calculate(a.room,a.wait,a.cpu,a.out)
    print('WCT outcomes',r['wct_status'],'menu peaks',r['all_menu_peaks_over_250ms'])

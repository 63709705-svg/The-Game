"""Compare observed scheduler fingerprints with independently identified threads in other rooms."""
from collections import defaultdict, Counter
import csv
import json
from pathlib import Path
import struct

out=Path(__file__).resolve().parent
cards=out.parent
system=cards/'系统计数'
row=struct.Struct('<dIIQQIHH')

def snapshot(path,fraction):
    count=path.stat().st_size//row.size
    with path.open('rb') as data:
        data.seek(int(fraction*count)*row.size)
        block=data.read(row.size*2400)
    starts=[]
    prior=None
    for index,(tick,*_) in enumerate(row.iter_unpack(block)):
        if tick!=prior:
            starts.append(index)
            prior=tick
            if len(starts)==3: break
    a,b=starts[:2] if fraction==0 else starts[1:3]
    result=defaultdict(dict)
    for tick,pid,tid,k,u,sw,state,why in row.iter_unpack(block[a*row.size:b*row.size]):
        result[pid][tid]=(k,u,sw,state,why)
    return tick,result

def csvrows(path):
    with path.open(encoding='utf-8-sig') as src:
        return list(csv.DictReader(src))

hot=csvrows(cards/'旧面板房热点线程全场对照.csv')
by_tid={int(v['tid']):v for v in hot}
groups=[]
rooms=[d for d in sorted(system.iterdir()) if (d/'cpu.csv').is_file() and
       (d/'threads.bin').is_file() and ((d/'thread-identities.csv').is_file() or d.name.startswith('1729'))]
primary=[]
stages=[(.35,.45),(.20,.30),(.65,.75)]
for d in rooms:
    ids={int(v['pid']):int(v['seat']) for v in csvrows(d/'cpu.csv')[:4]}
    first=snapshot(d/'threads.bin',0)[1]
    identity={int(v['tid']):v for v in csvrows(d/'thread-identities.csv')} if (d/'thread-identities.csv').is_file() else {}
    for pid,tids in first.items():
        t=next(iter(tids))
        ident=identity.get(t,{})
        primary.append(dict(room=d.name,seat=ids[pid],first_tid=t,old_peak_match=d.name.startswith('1729') and t in by_tid,
                            module=ident.get('win32_start_module',''),rva=ident.get('win32_start_rva','')))
    for low,high in stages:
        start,lo=snapshot(d/'threads.bin',low)
        stop,hi=snapshot(d/'threads.bin',high)
        for pid,order in first.items():
            spans=[]
            for i,tid in enumerate(order):
                a,b=lo.get(pid,{}).get(tid),hi.get(pid,{}).get(tid)
                if not a or not b or a[3:]!=b[3:] or a[3:]!=(5,15):continue
                frequency=(b[2]-a[2])/(stop-start)
                if not 350<=frequency<=750:continue
                ident=identity.get(tid,{})
                item=(i,tid,frequency,ident.get('win32_start_module',''),ident.get('win32_start_rva',''))
                if not spans or spans[-1][-1][0]+1!=i: spans.append([])
                spans[-1].append(item)
            eligible=[s for s in spans if len(s)>=4]
            groups.append(dict(room=d.name,seat=ids[pid],window=[low,high],qpc_s=[start,stop],
                groups=[dict(first_rank=g[0][0],last_rank=g[-1][0],tids=[v[1] for v in g],
                    switches_per_s=[round(v[2],3) for v in g],old_peak_tids=[v[1] for v in g if v[1] in by_tid and d.name.startswith('1729')],
                    identified_entries=dict(Counter(v[3]+'+'+v[4] for v in g if v[3] and v[4]))) for g in eligible]))

control=next(out.glob('aa*/performance'))
snap=json.loads((control/'choice-stacks/phase_control.json').read_text(encoding='utf-8-sig'))
order=list(snapshot(control/'choice-cpu/threads.bin',0)[1][snap['sample']['pid']])
threads=[]
for t in snap['sample']['threads']:
    if t['tid'] not in order:continue
    threads.append(dict(tid=t['tid'],rank=order.index(t['tid']),role=t['role'],
        frames=[f.get('module','')+'+'+f['rva'] for f in t['frames'] if f.get('module') and 'rva' in f]))
doc=dict(method='retrospective discovery at 35–45%; two disjoint sensitivity windows; no module or stack in historical 1729 trace',
    peak_table=hot,first_enumerated_threads=primary,room_seat_windows=groups,independent_control_threads=threads)
(out/'旧峰线程族与跨房实名入口对照.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
for low,high in stages:
    test=[r for r in groups if r['window']==[low,high]]
    print('window',low,high,'old',[(r['seat'],[g['old_peak_tids'] for g in r['groups']]) for r in test if r['room'].startswith('1729')])
    identified=[g for r in test for g in r['groups'] if g['identified_entries']]
    print('identified groups',len(identified),'entries',Counter({k:sum(g['identified_entries'].get(k,0) for g in identified) for g in identified for k in g['identified_entries']}))

import csv,json,struct,collections
from pathlib import Path
room=Path('MifaExpeditionArena/maps/EntryMap/script/.log/758f703ddac74dbeb5e0a0e9e5c7f6dc/performance')
out=room/'p3-stall'
with (out/'p2-p3-live-os-counts.csv').open(encoding='utf-8-sig',newline='') as f: samples=list(csv.DictReader(f))
with (room/'choice-cpu'/'thread-identities.csv').open(encoding='utf-8-sig',newline='') as f:
    ids={(int(r['pid']),int(r['tid'])):r for r in csv.DictReader(f) if r.get('pid') in ('34320','35724') and r.get('tid','').isdigit()}
s=struct.Struct('<dIIQQIHH')
low=max(min(float(r['qpc_s']) for r in samples if r['seat']==seat) for seat in ('2','3'))
high=min(max(float(r['qpc_s']) for r in samples if r['seat']==seat) for seat in ('2','3'))
hist=collections.defaultdict(list)
with (room/'choice-cpu'/'threads.bin').open('rb') as f:
    while raw:=f.read(1024*s.size):
        vals=list(s.iter_unpack(raw[:len(raw)//s.size*s.size]))
        for t,pid,tid,k,u,sw,state,reason in vals:
            if low<=t<=high and pid in (34320,35724):hist[pid,tid].append((t,k,u,sw,state,reason))
        if vals[-1][0]>high:break
res=[]
for (pid,tid),rows in hist.items():
    first=rows[0];last=rows[-1]
    if last[0]-first[0]<1: continue
    r=ids.get((pid,tid),{})
    res.append(dict(pid=pid,tid=tid,samples=len(rows),from_qpc=first[0],to_qpc=last[0],kernel_ms=(last[1]-first[1])/10000,user_ms=(last[2]-first[2])/10000,context_switch=last[3]-first[3],state_counts=dict(collections.Counter(f'{i[4]}/{i[5]}' for i in rows)),win32_start_module=r.get('win32_start_module'),rva=r.get('win32_start_rva'),created=r.get('thread_creation_filetime')))
res=sorted(res,key=lambda r:r['user_ms']+r['kernel_ms'],reverse=True)
(out/'same-interval-thread-cpu.json').write_text(json.dumps(res,indent=2)+'\n',encoding='utf-8')
for pid in (34320,35724):
    print(pid,[r for r in res if r['pid']==pid][:2])

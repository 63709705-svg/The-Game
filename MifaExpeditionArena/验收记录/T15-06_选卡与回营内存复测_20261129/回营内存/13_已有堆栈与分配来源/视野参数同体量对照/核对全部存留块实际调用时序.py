"""Group each surviving request by the measured Lua-to-engine call interval and original Windows TID."""
from pathlib import Path
from bisect import bisect_right
from collections import Counter, defaultdict
import argparse
import csv
import json

OUT=Path(__file__).resolve().parent

def read_csv(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def write_csv(p,rows):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def main(folder):
    perf=folder/'performance'
    meta=json.loads((perf/'solo-heap.json').read_text('utf8'))
    hz=meta['qpc_frequency_hz']; assert hz==10000000
    def tick(ns):return (int(ns)*hz+500000000)//1000000000
    base=OUT.parent/'同进程视野专项堆栈'
    fid={r['tid'] for r in read_csv(OUT/'具名栈逐笔分配.csv')}
    assert len(fid)==1
    fov_tid=fid.pop()
    mapping=json.loads((base/'同次三种预约与分配栈.json').read_text('utf8'))
    assert mapping['run']==meta['run'] and mapping['pid']==meta['pid']
    records=defaultdict(dict)
    for line in next(folder.glob('lua_player01_*.log')).read_text('utf8').splitlines():
        if ' event=HEAP_VISION_' not in line or ' ordinal=' not in line:continue
        f=dict(x.split('=',1) for x in line.split('[MIFA] ',1)[1].split() if '=' in x)
        if f['ordinal']=='0':continue
        records[int(f['ordinal'])][f['event'].removeprefix('HEAP_VISION_')]=f
    intervals=[]
    for ordinal,by in records.items():
        u=by['UNIT'];e=by['READY']
        intervals.extend([(tick(u['enter_ns']),tick(u['leave_ns']),ordinal,'create'),
                          (tick(u['leave_ns'])+1,tick(e['setup_enter_ns'])-1,ordinal,'test_readback'),
                          (tick(e['setup_enter_ns']),tick(e['counter_ns']),ordinal,'original_setup')])
        for k in ('REMOVE','ANIMATION'):
            a=by[k];intervals.append((tick(a['enter_ns']),tick(a['leave_ns']),ordinal,k.lower()))
    intervals.sort();starts=[a for a,b,i,n in intervals]
    def classify(row):
        q=int(row['qpc']);i=bisect_right(starts,q)-1
        if i>=0 and q<=intervals[i][1]:n,scope=intervals[i][2:]
        else:n,scope=0,'outside_measured_calls'
        return scope,n,'FovSystem_TID' if row['tid']==fov_tid else 'other_TID'
    groups=defaultdict(Counter); details=[]
    for r in read_csv(base/'同次每笔存留分配.csv'):
        scope,n,thread=classify(r)
        g=groups[int(r['capacity_B']),scope,thread]
        g['blocks']+=1;g['requested_B']+=int(r['size_B'])
        if r['growing_target']=='1':
            g['blocks_in_growing_reservation']+=1;g['requested_B_in_growing_reservation']+=int(r['size_B'])
        details.append(dict(**r,call=scope,ordinal=n,thread_group=thread))
    assert sum(g['blocks'] for g in groups.values())==mapping['stable_across_scan_blocks']
    assert sum(g['requested_B'] for g in groups.values())==mapping['stable_across_scan_bytes']
    keys=['blocks','requested_B','blocks_in_growing_reservation','requested_B_in_growing_reservation']
    result=[dict(capacity_B=c,call=s,thread_group=t,**{k:g[k] for k in keys}) for (c,s,t),g in sorted(groups.items())]
    commits=[]
    for r in read_csv(base/'同次Windows堆提交与撤回.csv'):
        scope,n,thread=classify(r);commits.append(dict(**r,call=scope,ordinal=n,thread_group=thread))
    write_csv(OUT/'全部存留块按原生操作.csv',result)
    write_csv(OUT/'每笔存留块对应的原生操作.csv',details)
    write_csv(OUT/'堆提交发生时的原生操作.csv',commits)
    print(fov_tid,[(r['call'],r['thread_group'],r['requested_B'],r['blocks']) for r in result if r['capacity_B']==16580608])
    print([(r['tid'],r['size_B'],r['call'],r['ordinal']) for r in commits])
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('folder',type=Path);main(p.parse_args().folder)

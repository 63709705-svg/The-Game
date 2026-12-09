"""Match complete camp, field and result samples in the four archived runs."""
import bisect
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

OUT = Path(__file__).resolve().parent
BASE = OUT.parent
ORIGINAL = BASE.parent.parent / 'T15-06_四席卡顿内存与拾取_20261128/结算内存/08_同进程十局自然远征'
GROUPS = {'原建怪': ORIGINAL, '复用': BASE/'03_同条件十局回营',
          '复用与宿主修正': BASE/'08_宿主修正后同条件十局',
          '再禁预放普攻': BASE/'11_西北预放单位修正后十局/第二轮中断_第十局野外'}
CONTROLS = [BASE/'05_原生死亡监听交叉', BASE/'06_宿主回收修正/原生监听']
MIB = 2 ** 20
CAPACITY = 16580608

def jsonl(path):
    return [json.loads(s) for s in path.read_text(encoding='utf-8-sig').splitlines() if s]

def write_csv(name, rows):
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def region_sum(row):
    return sum(v['committed_B'] for v in row['private_allocations'].values()
               if v['committed_B']+v['reserved_uncommitted_B']==CAPACITY)

def run_data(label,folder):
    marks={}
    phases=[]
    counts=defaultdict(Counter)
    runs=set()
    with next(folder.glob('lua_player01_*.log')).open('rb') as log:
        for line in log:
            head,sep,body=line.partition(b'[MIFA] ')
            if not sep:continue
            fields=dict(i.split(b'=',1) for i in body.split() if b'=' in i)
            kind=fields.get(b'event',b'').decode()
            if not kind:continue
            rd=int(fields[b'round'])
            q=lambda: int(fields[b'counter_ns'])/1e9
            if kind=='SOAK30_SAMPLE':
                phases.append((q(),fields[b'phase'].decode()))
            elif kind=='SOAK30_FIELD_STAGE':
                stage=fields[b'stage'].decode()
                if stage in ('2','3','4','boss'):
                    marks[rd,{'2':'野外2分','3':'野外4分','4':'野外6分','boss':'野外8分'}[stage]]=(q(),'field')
            elif kind=='SOAK30_CYCLE_END':
                marks[rd,'结算']=(q(),'result')
            elif kind=='CAMP_MEMORY_END':
                cycle=int(fields[b'cycle'])
                marks[cycle,'回营']=(q(),'prepare')
            elif kind in ('ENEMY_CREATED','DAMAGE_APPLIED','UNIT_DIED','XP_ORB_DROP','XP_PICKUP','PACE_CHOICE','ENEMY_LIFETIME_CLEAR'):
                if kind=='UNIT_DIED' and fields.get(b'team')!=b'enemy':continue
                counts[rd][kind]+=1
                if kind=='ENEMY_CREATED' and fields.get(b'reused')==b'1':
                    counts[rd]['REUSED']+=1
                if kind=='XP_PICKUP':
                    counts[rd]['PICKED_XP']+=int(fields[b'amount'])
            runs.add(fields[b'run'].decode())
    assert len(runs)==1
    with (folder/'performance/process.csv').open(encoding='utf-8-sig',newline='') as f:
        samples=list(csv.DictReader(f))
    ts=[float(r['qpc_s']) for r in samples]
    phase_ts=[x[0] for x in phases]
    assert ts==sorted(set(ts)) and phase_ts==sorted(phase_ts)
    completed=[n for n in range(1,11) if (n,'回营') in marks]
    assert completed==list(range(1,10)) if label=='再禁预放普攻' else completed==list(range(1,11))
    stage_rows=[]
    index={}
    for (rd,stage),(end,phase) in sorted(marks.items()):
        if rd not in completed or rd>9:continue
        start=end-4
        if stage=='结算':
            last=bisect.bisect_left(phase_ts,end)-1
            assert phases[last][1]=='result'
            while last>0 and phases[last-1][1]=='result':last-=1
            start=max(start,phase_ts[last])
        first=bisect.bisect_right(phase_ts,start)-1
        stop=bisect.bisect_left(phase_ts,end)
        observed={name for _,name in phases[first:stop]}
        chunk=samples[bisect.bisect_left(ts,start):bisect.bisect_right(ts,end)]
        consistent=len(chunk)>=2 and observed=={phase} and start-phase_ts[first]<1.6
        val=median(int(row['private_B']) for row in chunk)/MIB
        stage_rows.append(dict(group=label,run=next(iter(runs)),round=rd,stage=stage,
                               qpc_start=start,qpc_end=end,samples=len(chunk),
                               phases='+'.join(sorted(observed)),valid=int(consistent),private_MiB=val))
        if consistent:index[rd,stage]=val

    region={}
    path=folder/'performance/camp_regions.jsonl'
    if path.exists():
        region={r['cycle']:region_sum(r) for r in jsonl(path) if r['status']=='sampled'}
    workloads=[]
    for rd in range(1,10):
        c=counts[rd]
        workloads.append(dict(group=label,round=rd,native_new=c['ENEMY_CREATED']-c['REUSED'],
            reused=c['REUSED'],enemy_deaths=c['UNIT_DIED'],damage_events=c['DAMAGE_APPLIED'],
            orb_drops=c['XP_ORB_DROP'],pickups=c['XP_PICKUP'],picked_xp=c['PICKED_XP'],
            choice_events=c['PACE_CHOICE'],capacity_delta_MiB=(region[rd]-region[rd-1])/MIB if region else ''))
    capacities=[]
    if path.exists():
        for r in jsonl(path):
            if r['status']!='sampled' or r['cycle']>9: continue
            committed,number=Counter(),Counter()
            for d in r['private_allocations'].values():
                size=d['committed_B']+d['reserved_uncommitted_B']
                committed[size]+=d['committed_B']
                number[size]+=1
            capacities.append(dict(group=label,cycle=r['cycle'],qpc_s=r['scan_end_qpc_s'],
                private_B=sum(committed.values()),capacity_16580608_B=committed[CAPACITY],
                capacity_33554432_B=committed[32*MIB],capacity_1048576_B=committed[MIB],
                number_16580608=number[CAPACITY],number_33554432=number[32*MIB],number_1048576=number[MIB]))
    return stage_rows,workloads,index,capacities

def existing_control_rows():
    out=[]
    for folder in CONTROLS:
        rows=jsonl(folder/'performance/listener_regions.jsonl')
        assert len(rows)==16 and all(r['status']=='sampled' for r in rows)
        logs=next(folder.glob('lua_player01_*.log')).read_bytes()
        fact={}; windows={}
        for line in logs.splitlines():
            if b' event=LISTENER_BLOCK ' not in line and b' event=LISTENER_REGION_' not in line:continue
            fields=dict(i.split(b'=',1) for i in line.partition(b'[MIFA] ')[2].split() if b'=' in i)
            key=(int(fields[b'block']),fields[b'arm'].decode())
            if fields[b'event']==b'LISTENER_BLOCK':
                fact[key]={k:int(fields[k]) for k in [b'deaths',b'drops',b'cleared',b'made',b'removed',b'revived',b'binds']}
            else:
                windows[key+(fields[b'stage'].decode(),fields[b'event'].decode())]=int(fields[b'counter_ns'])/1e9
        for n,r in enumerate(rows):
            key=(r['block'],r['arm'],r['stage'])
            assert windows[key+('LISTENER_REGION_BEGIN',)] <= r['scan_start_qpc_s'] <= r['scan_end_qpc_s'] <= windows[key+('LISTENER_REGION_END',)]
            if not n: continue
            a=rows[n-1]
            work=a['block']==r['block']
            c=fact[r['block'],r['arm']] if work else Counter()
            if work: assert c[b'deaths']==c[b'drops']==c[b'cleared']==192 and c[b'made']==c[b'removed']==12 and c[b'revived']==180
            out.append(dict(run=r['run'],phase='工作' if work else '间隔',from_block=a['block'],to_block=r['block'],
                arm=r['arm'] if work else '',elapsed_s=r['scan_end_qpc_s']-a['scan_end_qpc_s'],
                matching_capacity_delta_MiB=(region_sum(r)-region_sum(a))/MIB,
                native_new=c[b'made'],revived=c[b'revived'],deaths=c[b'deaths'],drops=c[b'drops'],cleared=c[b'cleared'],binds=c[b'binds']))
    return out

def main():
    stages=[]; all_loads=[]; indices={}; cohorts=[]
    for label,folder in GROUPS.items():
        rs,loads,indices[label],capacities=run_data(label,folder)
        cohorts.extend(capacities)
        stages.extend(rs);all_loads.extend(loads)
    controls=existing_control_rows()
    write_csv('四组同阶段原始窗.csv',stages)
    write_csv('逐局工作量与同容量提交.csv',all_loads)
    write_csv('固定营地两房同规格区间.csv',controls)
    write_csv('两组营地三种容量.csv',cohorts)
    for name,index in indices.items():
        print(name, {s:round(index[9,s]-index[6,s],3) for s in ['野外2分','野外4分','野外6分','野外8分','结算','回营'] if (6,s) in index and (9,s) in index})

if __name__=='__main__':
    main()


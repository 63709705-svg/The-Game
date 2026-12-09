"""Align the same nine process-private byte time series to gameplay and VM reservation boundaries."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from pathlib import Path
from statistics import median
import csv
import json

OUT = Path(__file__).resolve().parent
MEMORY = OUT.parents[1]
RAW = MEMORY / '11_西北预放单位修正后十局/第二轮中断_第十局野外'
MIB = 1048576
CAPACITIES = (16580608, 32*MIB, MIB)


def read_table(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def save(name, rows):
    with (OUT / name).open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def analyze():
    identity = json.loads((RAW/'performance/target.json').read_text('utf8'))
    proc = read_table(RAW/'performance/process.csv')
    assert {int(x['pid']) for x in proc} == {identity['pid']}
    times = [float(x['qpc_s']) for x in proc]
    private = [int(x['private_B']) / MIB for x in proc]
    assert times == sorted(set(times))
    by_key = defaultdict(list)
    anchors = []
    phases = []
    selected = {'SEAL_END', 'SEAL_OPEN', 'SEAL_BREAK', 'ENEMY_CREATED', 'UNIT_DIED', 'XP_PICKUP',
                'CHOICE_CLOSE','CHOICE_OFFER','ACTOR_REMOVED', 'AREA_CAST', 'EXPEDITION_BOSS_ENTER',
                'BOSS_DEATH','CAST_COMMITTED','XP_ORB_DROP','CAMP_MEMORY_END','SOAK30_CYCLE_END','SOAK30_FIELD_STAGE'}
    with next(RAW.glob('lua_player01_*.log')).open('rb') as stream:
        for line_number,line in enumerate(stream,1):
            if b'[MIFA] ' not in line: continue
            f = dict(x.split(b'=',1) for x in line.split(b'[MIFA] ',1)[1].split() if b'=' in x)
            assert f[b'run'].decode() == identity['run']
            e = f[b'event'].decode()
            r, tick = int(f[b'round']), int(f[b'tick'])
            if b'counter_ns' in f:
                qpc = int(f[b'counter_ns']) / 1e9
                anchors.append((line_number, qpc))
                if e == 'SOAK30_SAMPLE': phases.append((qpc, f[b'phase'].decode()))
            if e not in selected or r > 10: continue
            if e == 'ENEMY_CREATED': e = 'body_reborn' if f[b'reused']==b'1' else 'body_new'
            if e == 'ACTOR_REMOVED' and f.get(b'team') != b'enemy': continue
            if e == 'UNIT_DIED' and f.get(b'team') != b'enemy': continue
            if e == 'CAMP_MEMORY_END': r,e = int(f[b'cycle']),'camp'
            if e == 'SOAK30_CYCLE_END': e = 'result'
            if e == 'SOAK30_FIELD_STAGE': e = 'field'+f[b'stage'].decode()
            by_key[r,e].append((line_number,tick))
    indices = [i for i,_ in anchors]
    assert all(q1<=q2 for (_,q1),(_,q2) in zip(anchors,anchors[1:]))
    phase_times = [q for q,e in phases]
    def event_bounds(i):
        j = bisect_left(indices, i)
        if j<len(indices) and indices[j] == i: return anchors[j][1],anchors[j][1]
        assert 0<j<len(anchors)
        return anchors[j-1][1], anchors[j][1]
    def sample(lo, hi):
        i,j = bisect_left(times,lo),bisect_right(times,hi)
        assert j-i>=2
        k = max(bisect_right(phase_times, lo)-1,0)
        p = sorted({name for _,name in phases[k:bisect_right(phase_times,hi)]})
        return median(private[i:j]),j-i,'+'.join(p)
    def marked(r,e):
        pairs=by_key[r,e]
        assert len(pairs)==1,(r,e,len(pairs))
        i,t=pairs[0]
        return i,t,*event_bounds(i)
    # Match the original camp and result windows; camp-to-camp increments telescope exactly.
    ref = {(int(x['round']),x['stage']):x for x in read_table(MEMORY/'12_九局持续提交归因/四组同阶段原始窗.csv') if x['group']=='再禁预放普攻'}
    stages = ['上局营地','野外2分','封像完成前','封像完成后15–20秒','野外4分','野外6分','野外8分','结算','本局营地']
    endpoints=[]; changes=[]; seal=[]; control=[]
    # Maintain alternative cuts to check sensitivity to phase mixing near level-up menus.
    def safe_field_cut(lo,hi):
        for step in range(25):
            left, right = lo-step*.5,hi-step*.5
            value,n,p = sample(left,right)
            if p == 'field': return left,right,value
        return None
    for r in range(1,10):
        camp_before=marked(r-1,'camp')[3]
        _,seal_tick,lo,hi=marked(r,'SEAL_END')
        core = {'上局营地':(camp_before-4,camp_before),
                '封像完成前':(lo-5,lo-1), '封像完成后15–20秒':(hi+15,hi+20)}
        for k in ('野外2分','野外4分','野外6分','野外8分','结算','回营'):
            z = ref[r,k]
            core['本局营地' if k=='回营' else k] = float(z['qpc_start']),float(z['qpc_end'])
        for index,k in enumerate(stages):
            a,b = core[k]
            value,n,p=sample(a,b)
            alt = safe_field_cut(a,b) if k in ('野外2分','野外4分','野外6分','野外8分') else (a,b,value)
            endpoints.append(dict(round=r,stage=k,qpc_from=a,qpc_to=b,n=n,
                                  observed_phases=p,private_MiB=value,
                                  alternative_field_end_qpc=alt[1] if alt else None,
                                  alternative_private_MiB=alt[2] if alt else None))
            if index:
                prev=endpoints[-2]
                # Endpoint centers define time attribution, keeping allocated byte deltas independent of event counts.
                left=(prev['qpc_from']+prev['qpc_to'])/2;right=(a+b)/2
                c={}
                for name in ('body_new','body_reborn','UNIT_DIED','CAST_COMMITTED','AREA_CAST','XP_PICKUP','CHOICE_OFFER'):
                    ranges=[event_bounds(i) for i,_ in by_key[r,name]]
                    c[name+'_certain']=sum(left<=x<=y<=right for x,y in ranges)
                    c[name+'_possible']=sum(y>=left and x<=right for x,y in ranges)
                pv=prev['alternative_private_MiB']
                changes.append(dict(round=r,stage_from=stages[index-1],stage_to=k,
                    delta_MiB=value-prev['private_MiB'],field_filtered_delta_MiB=(alt[2]-pv if alt and pv is not None else None),**c))
        series=[x for x in changes if x['round']==r]
        assert abs(sum(x['delta_MiB'] for x in series)-(endpoints[-1]['private_MiB']-endpoints[-len(stages)]['private_MiB']))<1e-9
        for j,(i,tick) in enumerate(by_key[r,'SEAL_BREAK'],1):
            a,b=event_bounds(i)
            base,_,_=sample(a-5,a-1)
            q0,q1=bisect_left(times,a),bisect_right(times,b+6)
            peak_i=max(range(q0,q1),key=private.__getitem__)
            control.append(dict(round=r,seal=j,tick=tick,qpc_before=a,qpc_after=b,
                baseline_MiB=base,peak_sample_qpc=times[peak_i],max_to_6s_above_baseline=private[peak_i]-base,
                after_15_20s_above_baseline=sample(b+15,b+20)[0]-base))
            if j==3:
                assert tick==seal_tick
                # For each time point, retain before/after source bounds and all individual readings via process.csv.
                for l,h in ((-9,-4),(-5,-1),(0,3),(3,7),(8,13),(15,20),(28,33),(55,60)):
                    offset=a if l<0 else b
                    v,n,p=sample(offset+l,offset+h)
                    seal.append(dict(round=r,tick=tick,qpc_before=a,qpc_after=b,
                        seconds_from=l,seconds_to=h,n=n,phases=p,private_MiB=v,delta_from_pre_MiB=v-base))
    save('九局连续阶段边界.csv',endpoints)
    save('九局连续阶段净差与负载.csv',changes)
    save('封像完成九局分窗.csv',seal)
    save('三座封像各次峰值与回落.csv',control)
    return changes,control


def regions():
    traces=[json.loads(l) for l in (RAW/'performance/camp_regions.jsonl').read_text('utf8').splitlines()]
    rs={r['cycle']:r['private_allocations'] for r in traces if r['status']=='sampled'}
    assert set(rs)==set(range(10))
    output=[]
    def bytes_at(c,base,capacity):
        a=rs[c].get(base)
        return a['committed_B'] if a and sum(a.values())==capacity else 0
    for cap in CAPACITIES:
        bases=sorted(set(k for r in rs.values() for k,v in r.items() if sum(v.values())==cap))
        for base in bases:
            obs=[bytes_at(c,base,cap) for c in range(6,10)]
            if not any(v!=obs[0] for v in obs): continue
            output.append(dict(capacity_B=cap,same_process_region_token=base,
                **{f'camp{n}_committed_B':x for n,x in enumerate(obs,6)},
                net_6_9_B=obs[-1]-obs[0]))
    save('三个容量组的同进程地址区域.csv',output)
    sums={cap:sum(r['net_6_9_B'] for r in output if r['capacity_B']==cap)/MIB for cap in CAPACITIES}
    assert sums=={CAPACITIES[0]:8.15234375,CAPACITIES[1]:3.015625,CAPACITIES[2]:1.99609375}
    return sums


if __name__ == '__main__':
    steps,control=analyze()
    print('第七至九局累计')
    for k in list(dict.fromkeys(r['stage_to'] for r in steps)):
        same=[r for r in steps if r['round']>=7 and r['stage_to']==k]
        print(k, sum(r['delta_MiB'] for r in same), [r['field_filtered_delta_MiB'] for r in same])
    print('三组预约',regions())

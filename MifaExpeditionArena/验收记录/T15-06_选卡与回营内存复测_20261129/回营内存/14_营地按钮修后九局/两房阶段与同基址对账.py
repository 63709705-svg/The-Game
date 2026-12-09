"""Compare phase-matched workload and committed bytes within each run's independently salted address space."""
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
import csv
import json
from pathlib import Path
import re
import runpy
from statistics import median

HERE=Path(__file__).resolve().parent
MEM=HERE.parent
OLD=MEM/'11_西北预放单位修正后十局/第二轮中断_第十局野外'
PHASES=MEM/'13_已有堆栈与分配来源/九局时序/九局连续阶段边界.csv'
STAGES=('上局营地','野外2分','封像完成前','封像完成后15–20秒','野外4分','野外6分','野外8分','结算','本局营地')
MIB=1048576
CATEGORIES=(16580608,32*MIB,MIB)
def load(p):return json.loads(p.read_text(encoding='utf8'))
def read(p):
    with p.open(encoding='utf-8-sig',newline='')as stream:return list(csv.DictReader(stream))
def save(p,rows):
    with p.open('w',encoding='utf-8-sig',newline='')as stream:
        w=csv.DictWriter(stream,list(rows[0]));w.writeheader();w.writerows(rows)

def region_series(label,room,windows):
    target=load(room/'performance/target.json')
    data={}
    for line in (room/'performance/camp_regions.jsonl').read_text(encoding='utf8').splitlines():
        s=json.loads(line);i=s['cycle']
        if i>9:continue
        assert i not in data and all(s[k]==target[k] for k in ('run','pid','creation_filetime'))
        assert s['status']=='sampled' and windows[i]<=s['scan_start_qpc_s']<=s['scan_end_qpc_s']<=windows[i]+2
        data[i]=s['private_allocations']
    assert set(data)==set(range(10))
    totals=[];intervals=[];bases=[]
    for cap in CATEGORIES:
        cohort={i:{k:r['committed_B'] for k,r in tab.items() if sum(r.values())==cap} for i,tab in data.items()}
        for i in range(10):
            pool=cohort[i]
            totals.append(dict(arm=label,pid=target['pid'],capacity_MiB=cap/MIB,camp=i,
                               count=len(pool),committed_B=sum(pool.values())))
        all_bases=sorted(set().union(*(cohort[i] for i in range(6,10))))
        for base in all_bases:
            bases.append(dict(arm=label,pid=target['pid'],capacity_MiB=cap/MIB,reservation_token=base,
                **{f'camp{i}_committed_B':cohort[i].get(base) for i in range(6,10)}))
        for start,stop in [(6,7),(7,8),(8,9),(6,9)]:
            a,b=cohort[start],cohort[stop]
            same=set.intersection(*(set(cohort[i]) for i in range(start,stop+1)))
            added=set(b)-same;gone=set(a)-same
            deltas=[b[k]-a[k] for k in same]
            entered_other=sum(k in data[start] and k not in a for k in added)
            left_other=sum(k in data[stop] and k not in b for k in gone)
            added_B=sum(b[k] for k in added);gone_B=sum(a[k] for k in gone)
            net=sum(b.values())-sum(a.values())
            assert len(a)+len(added)-len(gone)==len(b) and sum(deltas)+added_B-gone_B==net
            intervals.append(dict(arm=label,pid=target['pid'],capacity_MiB=cap/MIB,first=start,last=stop,
                initial_count=len(a),end_count=len(b),continuous_at_snapshots=len(same),
                continuous_net_B=sum(deltas),continuous_gain_B=sum(v for v in deltas if v>0),
                continuous_drop_B=-sum(v for v in deltas if v<0),new_count=len(added),new_committed_B=added_B,
                removed_count=len(gone),removed_committed_B=gone_B,net_B=net,
                same_token_reappeared_after_gap=len(added&gone),entering_from_other_group=entered_other,
                leaving_to_other_group=left_other))
    return totals,intervals,bases

def phase_data(label,room):
    # Both rooms use the archived workload with preplaced attacks disabled. This label selects nine completed rounds.
    windows,_,_,_=runpy.run_path(str(MEM/'12_九局持续提交归因/复算九局与固定营地.py'))['run_data']('再禁预放普攻',room)
    base_windows={(r['round'],r['stage']):(r['qpc_start'],r['qpc_end']) for r in windows}
    raw=read(room/'performance/process.csv')
    stamps=[float(r['qpc_s']) for r in raw];private=[int(r['private_B']) for r in raw]
    seen={};tags=defaultdict(Counter);seen_phase=defaultdict(list);timings={};camp={};seed=load(room/'performance/target.json')
    previous=None;pending=[]
    selected={'CAMP_MEMORY_END','SEAL_END','CHOICE_OFFER','CHOICE_OPEN','SOAK30_CYCLE_BEGIN','SOAK30_CYCLE_END',
              'SOAK30_FIELD_STAGE','TRAINING_PAYLOAD','SOAK30_SAMPLE'}
    for line in next(room.glob('lua_player01_*.log')).open('rb'):
        _,sep,body=line.partition(b'[MIFA] ')
        if not sep:continue
        if b'counter_ns=' not in body and not any(token in body for token in (b'event=SEAL_END ',b'event=CHOICE_OFFER ',b'event=CHOICE_OPEN ',b'event=TRAINING_PAYLOAD ')):continue
        v={k.decode():x.decode() for k,x in [t.split(b'=',1) for t in body.split() if b'=' in t]}
        assert v['run']==seed['run']
        e=v['event'];i=int(v['round'])
        q=int(v['counter_ns'])/1e9 if 'counter_ns' in v else None
        if q is not None:
            for ix in pending:assert seen[ix][1] is None;seen[ix][1]=q
            pending.clear();previous=q
        if e not in selected:continue
        if e=='CAMP_MEMORY_END':
            camp[int(v['cycle'])]=q;continue
        if not 1<=i<=9:continue
        if e=='SEAL_END':
            assert i not in seen and previous is not None
            seen[i]=[previous,q]
            if q is None:pending.append(i)
        elif e=='CHOICE_OPEN':tags[i]['all_open']+=1
        elif e=='CHOICE_OFFER' and re.fullmatch(r'r\d+\.level\d+',v['batch']):
            tags[i]['level_offers']+=1
            if v['options'].count(',')==2:tags[i]['three_card_level_offers']+=1
        elif e=='TRAINING_PAYLOAD':
            tags[i].update({'kills':int(v['kills']),'ticks':int(v['ticks']),'reward':int(v['reward'])})
            tags[i]['outcome']=v['outcome']
        elif e=='SOAK30_FIELD_STAGE':seen_phase[i].append((v['stage'],int(v['tick']),q))
        elif e in ('SOAK30_CYCLE_BEGIN','SOAK30_CYCLE_END'):
            timings[i,e]=q
    output=[];work=[]
    for i in range(1,10):
        start=timings[i,'SOAK30_CYCLE_BEGIN'];end=timings[i,'SOAK30_CYCLE_END']
        extra={'上局营地':(camp[i-1]-4,camp[i-1]),'本局营地':(camp[i]-4,camp[i])}
        if i in seen:
            before,after=seen[i];extra.update({'封像完成前':(before-5,before-1),'封像完成后15–20秒':(after+15,after+20)})
        last=None
        for stage in STAGES:
            interval=extra.get(stage) or base_windows.get((i,stage))
            if interval is None:continue
            lo,hi=interval;a,b=bisect_left(stamps,lo),bisect_right(stamps,hi)
            assert b-a>=2,(label,i,stage,lo,hi)
            v=median(private[a:b])/MIB
            output.append(dict(arm=label,run=seed['run'],round=i,stage=stage,qpc_from=lo,qpc_to=hi,
                seconds_from_departure=hi-start,samples=b-a,private_MiB=v,delta_from_previous_MiB=v-last if last is not None else None))
            last=v
        work.append(dict(arm=label,round=i,outcome=tags[i]['outcome'],kills=tags[i]['kills'],ticks=tags[i]['ticks'],
            reward=tags[i]['reward'],all_choice_open=tags[i]['all_open'],level_offers=tags[i]['level_offers'],
            three_card_level_offers=tags[i]['three_card_level_offers'],departure_to_settlement_s=end-start,
            natural_stages='|'.join(s for s,_,_ in seen_phase[i]),
            stage_ticks='|'.join(str(t) for _,t,_ in seen_phase[i]),
            stage_seconds_from_departure='|'.join(f'{q-start:.3f}' for _,_,q in seen_phase[i])))
    return output,work

def main(new):
    old_start={int(v['cycle']):float(v['start_qpc_s']) for v in read(OLD/'逐营.csv')}
    new_start={v['cycle']:v['window_qpc_start_s'] for v in load(HERE/'九局自然负载与十次营地采样.json')['camp_windows']}
    old_region=region_series('before',OLD,old_start);new_region=region_series('after',new,new_start)
    for filename,a,b in zip(('三组区域逐营提交.csv','六至九营存续新增与撤销.csv','六至九营逐匿名基址.csv'),old_region,new_region):
        save(HERE/filename,a+b)
    old_phase,old_work=phase_data('before',OLD)
    history={(int(r['round']),r['stage']):float(r['private_MiB']) for r in read(PHASES)}
    assert all(history[r['round'],r['stage']]==r['private_MiB'] for r in old_phase)
    assert sum(r['three_card_level_offers'] for r in old_work)==228
    new_phase,new_work=phase_data('after',new)
    save(HERE/'两房逐局阶段取样与相邻差.csv',old_phase+new_phase)
    save(HERE/'两房逐局玩法工作量与阶段时刻.csv',old_work+new_work)

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('new_room',type=Path)
    main(parser.parse_args().new_room)

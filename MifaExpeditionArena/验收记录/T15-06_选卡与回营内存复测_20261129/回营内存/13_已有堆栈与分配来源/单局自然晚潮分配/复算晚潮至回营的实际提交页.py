"""Compare page commitments in one supervised process across the five natural-run scans."""
from collections import defaultdict
import argparse
import csv
import json
from pathlib import Path
import re

capacities=(16580608,33554432,1048576)
stages=('initial_camp','field_start','field_end','result','returned_camp')

def page_map(scan):
    result={c:{} for c in capacities}
    size=scan['page_size_B']
    for token,allocation in scan['private_allocations'].items():
        capacity=sum(allocation[k] for k in ('committed_B','reserved_uncommitted_B'))
        if capacity not in result:
            continue
        mask=0
        for start,length in scan['private_commit_ranges'][token]:
            assert start%size==length%size==0 and 0<=start<start+length<=capacity
            run=((1<<(length//size))-1)<<(start//size)
            assert run&mask==0
            mask|=run
        assert mask.bit_count()*size==allocation['committed_B']
        result[capacity][token]=mask
    return result

def measured_changes(a,b,page_size):
    for token in sorted(a.keys()|b.keys()):
        old,new=a.get(token,0),b.get(token,0)
        if old==new:continue
        yield token,(new&~old).bit_count()*page_size,(old&~new).bit_count()*page_size

def analyze(scans):
    first=scans[stages[0]]
    identity=tuple(first[k] for k in ('run','pid','creation_filetime'))
    size=first['page_size_B']
    assert size==4096
    last=0
    for stage,scan in scans.items():
        assert tuple(scan[k] for k in ('run','pid','creation_filetime'))==identity
        assert scan['status']=='sampled' and scan['page_size_B']==size
        assert scan['stage']==stage and last<scan['scan_start_qpc_s']<=scan['scan_end_qpc_s']
        last=scan['scan_end_qpc_s']
    pages={k:page_map(s) for k,s in scans.items()}
    segments=[]
    changes=[]
    for begin,end in zip(stages,stages[1:]):
        for capacity in capacities:
            a,b=pages[begin][capacity],pages[end][capacity]
            added=removed=0
            for token,gain,loss in measured_changes(a,b,size):
                changes.append(dict(begin=begin,end=end,capacity_B=capacity,token=token,added_B=gain,removed_B=loss,
                                    base_in_begin=int(token in a),base_in_end=int(token in b)))
                added+=gain
                removed+=loss
            before=sum(m.bit_count() for m in a.values())*size
            after=sum(m.bit_count() for m in b.values())*size
            assert after-before==added-removed
            segments.append(dict(begin=begin,end=end,capacity_B=capacity,before_B=before,after_B=after,
                                 added_B=added,removed_B=removed,net_B=added-removed))
    follow=[]
    for capacity in capacities:
        _,start,end,result,camp=[pages[k][capacity] for k in stages]
        totals=defaultdict(int)
        for token,mask in end.items():
            new=mask&~start.get(token,0)
            tot=result.get(token,0)
            ret=camp.get(token,0)
            for name,survive in [('late_added_B',new),('same_at_first_later_scan_B',new&tot),
                    ('same_at_camp_B',new&ret),('same_at_both_later_scans_B',new&tot&ret),
                    ('absent_first_later_scan_present_camp_B',new&~tot&ret)]:
                totals[name]+=survive.bit_count()*size
        follow.append(dict(capacity_B=capacity,**totals))
    return dict(run=identity[0],pid=identity[1],creation_filetime=identity[2],page_size_B=size,
        times={k:{n:s[n] for n in ('native_qpc','scan_start_qpc_s','scan_end_qpc_s','scan_ms')} for k,s in scans.items()},
        segments=segments,late_pages_at_later_scans=follow),changes

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('room',type=Path)
    p.add_argument('out',type=Path)
    args=p.parse_args()
    scans={s:json.loads((args.room/'performance'/f'natural-regions-{s}.json').read_text(encoding='utf-8-sig')) for s in stages}
    summary,rows=analyze(scans)
    assert args.room.name==summary['run']
    states=[]
    with next(args.room.glob('lua_player01_*.log')).open(encoding='utf-8-sig') as log:
        for line in log:
            if ' event=SOAK30_SAMPLE ' not in line or f'run={summary["run"]}' not in line:
                continue
            fields=dict(re.findall(r'(\w+)=([^\s]+)',line))
            states.append((int(fields['counter_ns'])/1e9,fields['phase']))
    for stage,scan in scans.items():
        start,end=scan['scan_start_qpc_s'],scan['scan_end_qpc_s']
        prior=next(((t,phase) for t,phase in reversed(states) if t<=start),None)
        summary['times'][stage].update(prior_native_phase=prior[1] if prior else None,
            prior_native_phase_qpc_s=prior[0] if prior else None,
            phase_markers_during_scan=[phase for t,phase in states if start<t<=end])
    args.out.mkdir(exist_ok=True,parents=True)
    (args.out/'单局五时点实际提交页.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for name,data in [('单局逐预约增撤记录.csv',rows),('单局不同容量分段对账.csv',summary['segments'])]:
        with (args.out/name).open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)
    print(json.dumps(summary['late_pages_at_later_scans']))

if __name__=='__main__':main()

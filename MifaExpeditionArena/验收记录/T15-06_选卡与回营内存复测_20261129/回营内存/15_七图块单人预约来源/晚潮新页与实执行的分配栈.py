"""Attribute exact 0→1 committed pages at field endpoints to recorded target VA operations by allocation base."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
from pathlib import Path
import json
import runpy
here=Path(__file__).resolve().parent
helpers=here.parent/'13_已有堆栈与分配来源/复算新增提交页的触页指令.py'
masks=runpy.run_path(str(helpers))['masks']
CAPS=(1048576,16580608,33554432)
def read(p):return json.loads(p.read_text(encoding='utf8'))
def main(room,output):
    perf=room/'performance';trace=read(perf/'va-target-events.json')
    before,end,camp=[read(perf/('natural-regions-'+s+'.json')) for s in ('field_start','field_end','returned_camp')]
    assert all((r['run'],r['pid'],r['creation_filetime'])==(trace['run'],trace['pid'],trace['creation_filetime']) for r in (before,end,camp))
    assert not trace['error'] and not trace['events_lost'] and not trace['real_time_buffers_lost'] and trace['reader_status']==[0]
    assert trace['session_gone_status']==4201 and not trace['watchdog_fired']
    lo=before['scan_end_qpc_s'];hi=end['scan_start_qpc_s'];hz=trace['qpc_frequency_hz']
    if not trace['opened_qpc_s']<=lo<=hi<=trace['stop_requested_qpc_s']:
        raise ValueError('VA recording does not cover full interior; do not report complete attribution')
    old,finish,returned=map(masks,(before,end,camp))
    # Only track pages that were uncommitted on the initial scan and committed on the final field scan.
    targets=defaultdict(set);at_camp=defaultdict(set)
    for token,(cap,endmask) in finish.items():
        if cap not in CAPS:continue
        prior_cap,startmask=old.get(token,(cap,0))
        if prior_cap!=cap:continue
        diff=endmask&~startmask
        while diff:
            bit=diff&-diff;i=bit.bit_length()-1;diff^=bit
            targets[token].add(i)
            if returned.get(token,(0,0))[0]==cap and returned[token][1]>>i&1:at_camp[token].add(i)
    owners={};seq=Counter();rows=[];windows=Counter()
    for i,e in enumerate(trace['events']):
        if not lo<=e['qpc']/hz<=hi:continue
        token=e['reservation'];flag=e['type_flags'];cap=e['capacity_B']
        windows[(cap,e['opcode'],flag)]+=1
        for p in targets.get(token,()):
            if not e['offset_B']<=p*4096<e['offset_B']+e['region_size_B']:continue
            key=(token,p)
            if e['opcode']==99 and flag&(0x4000|0x8000):
                owners.pop(key,None)
            if e['opcode']==98:
                if flag&0x2000:owners.pop(key,None)
                if flag&0x1000:owners.setdefault(key,i)
    for token,indices in targets.items():
        for i in sorted(indices):
            idx=owners.get((token,i));ev=trace['events'][idx]if idx is not None else None
            status=('no_matching_0_to_1' if ev is None else 'ambiguous' if ev['ambiguous'] else
                    'unique_user_stack' if len(ev['stacks'])==1 else 'other_stack_coverage')
            remains=i in at_camp[token]
            seq[(finish[token][0],status,remains)]+=1
            rows.append(dict(token=token,relative_page=i,capacity_B=finish[token][0],retained_address_at_camp=remains,
                             status=status,event_index=idx,source_qpc=ev['qpc'] if ev else None))
    out=dict(run=trace['run'],pid=trace['pid'],interior_seconds=hi-lo,raw_events_file='performance/va-target-events.json',
        per_capacity=[dict(capacity_B=cap,all_add_pages=sum(n for (c,s,k),n in seq.items() if c==cap),
            returned_address_pages=sum(n for (c,s,k),n in seq.items() if c==cap and k),
            unique_stacks_on_added_pages=sum(n for (c,s,k),n in seq.items() if c==cap and s=='unique_user_stack'),
            unique_stacks_on_returned_addresses=sum(n for (c,s,k),n in seq.items() if c==cap and k and s=='unique_user_stack')) for cap in CAPS],
        va_counts=[dict(capacity_B=c,opcode=op,flags=f,events=n)for(c,op,f),n in windows.items()],pages=rows)
    output.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
    print(out['per_capacity'])
if __name__=='__main__':
    p=ArgumentParser();p.add_argument('room',type=Path);p.add_argument('output',type=Path);a=p.parse_args();main(a.room,a.output)

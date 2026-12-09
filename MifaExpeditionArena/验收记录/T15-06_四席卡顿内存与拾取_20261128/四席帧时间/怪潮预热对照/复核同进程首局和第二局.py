"""Within-room elapsed-clock comparison for the two exposures in each game process."""
import argparse,csv,json
from pathlib import Path
from collections import defaultdict
import importlib.util
import re
def audit(folder):
    report=json.loads((folder/'performance/overlap-performance.json').read_text(encoding='utf8'))
    chains=defaultdict(list)
    with (folder/'performance/present.csv').open() as f:
        for row in csv.DictReader(f):
            ms=float(row['MsBetweenPresents'])
            if ms>0:
                t=int(row['QpcTime'])/report['qpc_frequency_hz']
                chains[int(row['ProcessId']),row['SwapChainAddress']].append((t-ms/1000,t,ms))
    results=[]
    for seat,client in report['seats'].items():
        anchors={}
        actual={}
        for line in (folder/client['log']).open(encoding='utf8',errors='replace'):
            if any(x in line for x in ('event=HORDE_PRIME_BEGIN ','event=HORDE_PRIME_EXPOSURE ','event=OVERLAP_BEGIN phase=horde ','event=OVERLAP_FINISH phase=horde ')):
                v=dict(re.findall(r'(\w+)=([^\s]+)',line.split('[MIFA]',1)[1]))
                anchors[v['event']]=int(v['counter_ns'])/1e9
                if v['event']=='HORDE_PRIME_BEGIN':mode=v['group']
            if 'event=CHOICE_WORLD' in line and 'paused=1' in line:
                v=dict(re.findall(r'(\w+)=([^\s]+)',line.split('[MIFA]',1)[1]))
                actual.setdefault(v['round'],[]).append(int(v['tick']))
        frames=chains[client['pid'],client['stages']['horde']['selected_chain']]
        for label,start,end,number in [('first','HORDE_PRIME_BEGIN','HORDE_PRIME_EXPOSURE','1'),('second','OVERLAP_BEGIN','OVERLAP_FINISH','2')]:
            start,end=anchors[start], anchors[end]
            assert end-start>7
            assert all(t>7340 for t in actual.get(number,[]))
            left,right=start+2,start+7
            sample=[x for x in frames if x[0]>=left and x[1]<=right]
            assert sample
            values=sorted(x[2] for x in sample)
            stat=lambda f: round(values[int((len(values)-1)*f)]*(1-((len(values)-1)*f%1))+values[min(int((len(values)-1)*f)+1,len(values)-1)]*((len(values)-1)*f%1),3)
            results.append(dict(run=folder.name,group=mode,seat=seat,round=label,exposure_s=5,
               frames=len(values),coverage_pct=round(sum(values)/50,3),over50=sum(x>50 for x in values),
               over100=sum(x>100 for x in values),p95=stat(.95),p99=stat(.99),max_ms=max(values),
               first_round_active_or_full_second_segment_s=round(end-start,4)))
    return results
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('rooms',type=Path,nargs='+');p.add_argument('--out',type=Path,required=True)
    args=p.parse_args();rows=[r for room in args.rooms for r in audit(room)]
    with args.out.open('w',encoding='utf-8-sig',newline='') as out:
        writer=csv.DictWriter(out,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)

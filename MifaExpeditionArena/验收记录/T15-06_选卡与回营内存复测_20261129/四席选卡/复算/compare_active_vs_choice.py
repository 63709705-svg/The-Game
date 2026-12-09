"""Within the same combat, classify full Present intervals by overlap with native menu windows."""
import argparse
import csv
import json
import re
from bisect import bisect_right
from collections import Counter,defaultdict
from pathlib import Path
fields=re.compile(r'\b(\w+)=([^\s]+)')

def measure(room,analysis):
    perf=room/'performance'
    stats=json.loads((analysis/'choice_frames.json').read_text(encoding='utf-8'))
    processes=json.loads((perf/'seat_processes.json').read_text(encoding='utf-8'))
    frequency=json.loads((perf/'frame_capture.json').read_text(encoding='utf-8'))['clock_start']['frequency_hz']
    data={}
    with (analysis/'choice_windows.csv').open(encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            seat=r['seat'];data.setdefault(seat,[]).append((float(r['open_qpc']),float(r['close_qpc'])))
    seats={}
    for seat,ss in stats['seats'].items():
        p=processes['seats'][seat]
        assert p['pid']==ss['pid']
        start=end=None
        with (room/p['log']).open(encoding='utf-8-sig',errors='replace') as f:
            for line in f:
                if ' event=NATURAL_MARK ' not in line:continue
                m=dict(fields.findall(line))
                if m['run']!=room.name or m['client']!=seat:raise ValueError('Run or seat mismatch')
                if m['source_event']=='TRAINING_PHASE' and m.get('phase')=='battle':start=int(m['counter_ns'])/1e9
                if m['source_event']=='TRAINING_LOCK':end=int(m['counter_ns'])/1e9
        assert end>start
        menus=data[seat]
        total=sum(b-a for a,b in menus)
        results={k:{'windows_s':t,'values':[],'cover':0.0,'edge':start} for k,t in [('menu',total),('battle',end-start-total),('edge',None)]}
        seats[p['pid'],int(ss['swapchain'],16)]=(seat,start,end,menus,[b for a,b in menus],results)
    with (perf/'present.csv').open(encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            record=seats.get((int(r['ProcessId']),int(r['SwapChainAddress'],16)))
            if not record:continue
            seat,start,end,menus,stops,results=record
            t=int(r['QpcTime'])/frequency
            ms=float(r['MsBetweenPresents'])
            a=t-ms*.001
            if ms<=0 or a<start or t>end:continue
            k=bisect_right(stops,a)
            first=menus[k] if k<len(menus) else None
            if not first or first[0]>=t:zone='battle'
            elif first[0]<=a and t<=first[1]:zone='menu'
            else:zone='edge'
            sel=results[zone]
            sel['cover']+=max(0,t-max(a,sel['edge']))
            sel['edge']=max(t,sel['edge'])
            sel['values'].append(ms)
    output=[]
    for seat,start,end,menus,stops,results in seats.values():
        for zone,record in results.items():
            v=record['values'];w=record['windows_s']
            output.append({'run':room.name,'seat':seat,'zone':zone,'windows_s':round(w,4) if w is not None else None,
            'frames':len(v),'covered_s':round(record['cover'],4),'coverage_pct':round(record['cover']/w*100,4) if w else None,
            'max_ms':max(v) if v else None,'over100':sum(x>100 for x in v),'over250':sum(x>250 for x in v),'over1000':sum(x>1000 for x in v)})
    return output

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('analysis',type=Path);p.add_argument('output',type=Path)
    args=p.parse_args()
    rows=measure(args.source,args.analysis)
    with args.output.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    for zone in ['menu','edge','battle']:
        chunk=[i for i in rows if i['zone']==zone]
        print(zone, {k:round(sum(r[k] for r in chunk),2) for k in ['covered_s','frames','over100','over250','over1000']}, 'max', max(r['max_ms'] for r in chunk))

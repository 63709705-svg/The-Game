"""Compare native DXGI combat frames bounded by actual late population samples, omitting card pauses."""
import csv
import json
import sys
from bisect import bisect_right
from math import ceil
from pathlib import Path

def records(path):
    with path.open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))

def stats(values):
    a=sorted(values)
    if not a:return {'count':0}
    return {'count':len(a),'p95_ms_nearest_rank':a[ceil(len(a)*.95)-1],'max_ms':a[-1],
            'over50':sum(v>50 for v in a),'over100':sum(v>100 for v in a)}

def measure(room):
    seats=json.loads((room/'DXGI/choice_frames.json').read_text(encoding='utf8'))['seats']
    native={ (int(v['pid']),int(v['swapchain'],16)):seat for seat,v in seats.items() }
    population=records(room/'performance/natural_population.csv')
    menus=records(room/'DXGI/choice_windows.csv')
    clocks={}
    for seat in seats:
        pop=sorted((int(r['counter_ns'])/1e9,int(r['tick']),int(r['mobs']),int(r['living'])) for r in population if r['seat']==seat)
        windows=sorted((float(r['open_qpc']),float(r['close_qpc'])) for r in menus if r['seat']==seat)
        clocks[seat]=(pop,[r[0] for r in pop], windows,[r[0] for r in windows])
    groups={seat:{'late':[],'both_ends_at_peak':[]} for seat in seats}
    peak=max(int(r['mobs']) for r in population if 7200<=int(r['tick'])<9600)
    for r in records(room/'DXGI/dxgi_frames.csv'):
        seat=native.get((int(r['ProcessId']),int(r['SwapChainAddress'],16)))
        if seat is None:continue
        ms=float(r['MsBetweenPresents'])
        en=int(r['QpcTime'])/1e7
        start=en-ms/1000
        pop,times,wins,opens=clocks[seat]
        j=bisect_right(times,start)-1
        if j<0 or j+1>=len(pop): continue
        a,b=pop[j:j+2]
        if a[1]<7200 or b[1]>9600 or en>b[0] or not a[3]==b[3]==4: continue
        i=bisect_right(opens,en)-1
        if i>=0 and wins[i][1]>=start: continue
        groups[seat]['late'].append(ms)
        if a[2]==b[2]==peak:groups[seat]['both_ends_at_peak'].append(ms)
    return {'run':room.name,'source':'DXGI; native seat+swapchain mapped; frames wholly contained in two adjacent population observations at ticks 7200..9600 and free from choice open intervals; both population observations must record four alive. Excludes intervals crossing a sample boundary. Peak subset requires both observations show peak.','late_peak_monsters':peak,'seats':{s:{g:stats(x) for g,x in v.items()} for s,v in groups.items()}}

if __name__=='__main__':
    before,after=map(Path,sys.argv[1:])
    data=[measure(before),measure(after)]
    (after/'四人晚潮原生实战帧对照.json').write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    for room in data: print(room['run'],room['late_peak_monsters'],[(s,x['late']['p95_ms_nearest_rank'],x['late']['max_ms'],x['both_ends_at_peak']) for s,x in room['seats'].items()])


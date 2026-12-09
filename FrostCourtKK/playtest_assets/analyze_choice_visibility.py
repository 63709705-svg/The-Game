"""Compare actual displayed and hidden card periods inside the same four natural choices."""
import argparse
from bisect import bisect_left,bisect_right
from collections import defaultdict
import csv
import json
from pathlib import Path

from analyze_choice_frames import FIELDS, exposed_window, stats


def marks(log):
    periods=[]
    switches=[]
    labels=[]
    active=None
    change=None
    for line in log.open(encoding='utf-8-sig',errors='replace'):
        if ' action=actual_labels ' in line: labels.append(line.strip())
        if ' event=CHOICE_VIS_WINDOW ' not in line: continue
        f=dict(FIELDS.findall(line))
        t=int(f['counter_ns'])/1e9
        if f['action']=='end':
            assert active and active[0]==f['token'] and active[1]==int(f['previous'])
            periods.append((*active,t))
            active=None
        elif f['action']=='switch':
            assert change is None
            change=t
        else:
            count=int(f['native_visible'])
            assert (count>0)==(f['shown']=='1') and change is not None
            switches.append((change,t))
            change=None
            if f['action']=='begin':
                active=(f['token'],int(f['stage']),int(f['shown']),count,int(f['total']),t)
    assert active is None and change is None and len(periods)==32
    return periods,switches,labels


def analyze(room,output,source):
    performance=room/'performance'
    meta=json.loads((performance/'seat_processes.json').read_text(encoding='utf-8'))
    clock=json.loads((performance/'frame_capture.json').read_text(encoding='utf-8'))['clock_start']['frequency_hz']
    original=json.loads((output/'choice_frames.json').read_text(encoding='utf-8'))
    file=output/'dxgi_frames.csv' if source=='dxgi' else performance/'present.csv'
    selected={v['pid']:(s,int(v['swapchain'],16)) for s,v in original['seats'].items()}
    frames=defaultdict(list)
    with file.open(encoding='utf-8-sig') as src:
        for r in csv.DictReader(src):
            s,chain=selected[int(r['ProcessId'])]
            if chain==int(r['SwapChainAddress'],16):
                frames[s].append((int(r['QpcTime'])/clock,float(r['MsBetweenPresents'])))
    summary={}
    windows=[]
    actual_labels=[]
    for seat,v in meta['seats'].items():
        periods,switches,labels=marks(room/v['log'])
        actual_labels+=labels
        values=sorted(frames[seat]);times=[t for t,_ in values]
        grouped=defaultdict(list);covered=defaultdict(float)
        edge_hits=set()
        for token,period,shown,count,total,start,end in periods:
            batch=values[bisect_left(times,start):bisect_right(times,end)]
            valid=[ms for t,ms in batch if ms>0 and t-ms/1000>=start]
            w={'begin':start,'end':end,'values':valid}
            measured,peak=exposed_window(values,times,start,end)
            covered[shown]+=measured
            grouped[shown].append(w)
            for boundary in (start,end):
                i=bisect_left(times,boundary)
                if i<len(times) and times[i]-values[i][1]/1000<boundary<times[i]: edge_hits.add(values[i])
            st=stats([w])
            windows.append([seat,token,period,shown,count,total,start,end,round(measured/(end-start)*100,4),
                            st['frames'],st['p95_ms'],st['max_ms'],st['over100'],st['over250'],st['over1000'],peak])
        pair={}
        for shown,items in grouped.items():
            st=stats(items)
            assert len(items)==16
            st['edge_coverage_pct']=round(100*covered[shown]/sum(x['end']-x['begin'] for x in items),3)
            pair['visible' if shown else 'hidden']=st
        pair['switches']={'count':len(switches),'native_call_max_ms':round(max(b-a for a,b in switches)*1000,4),
                          'crossing_presents':len(edge_hits),'crossing_peak_ms':max((v for _,v in edge_hits),default=0),
                          'crossing_over250':sum(v>250 for _,v in edge_hits),'crossing_over1000':sum(v>1000 for _,v in edge_hits)}
        summary[seat]=pair
    with (output/'visibility_windows.csv').open('w',encoding='utf-8-sig',newline='') as f:
        wr=csv.writer(f);wr.writerow('seat token stage shown native_visible total open_qpc close_qpc edge_coverage_pct frames p95 max_ms over100 over250 over1000 peak_including_edges'.split());wr.writerows(windows)
    (output/'visibility_actual_labels.txt').write_text('\n'.join(actual_labels)+'\n',encoding='utf-8')
    (output/'visibility_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    return summary

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room',type=Path);parser.add_argument('output',type=Path)
    parser.add_argument('--source',choices=('frameview','dxgi'),default='frameview')
    args=parser.parse_args()
    analyze(args.room,args.output,args.source)

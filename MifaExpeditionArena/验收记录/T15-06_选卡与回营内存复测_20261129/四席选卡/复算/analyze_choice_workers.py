"""Compare each peak's two highest-CPU threads against that same thread's entire recording."""
import argparse
import csv
import json
from pathlib import Path
import struct


def analyze(source,out):
    meta=json.loads((source/'cpu_join.json').read_text(encoding='utf-8'))
    thread_row=struct.Struct(meta['thread_row_format'])
    workers={}
    for peak in meta['menu_peaks_at_least_250ms']:
        for t in peak['most_cpu_threads'][:2]:
            key=int(peak['pid']),t['tid']
            workers[key]=dict(samples=[],seat=peak['seat'],start=float(peak['begin_qpc_s']),
                              end=float(peak['end_qpc_s']),peak_ms=float(peak['ms']))
    with (source/'threads.bin').open('rb') as f:
        while block:=f.read(thread_row.size*8192):
            for qpc,pid,tid,kernel,user,switches,state,wait_reason in thread_row.iter_unpack(block):
                w=workers.get((pid,tid))
                if w is not None:w['samples'].append((qpc,kernel,user,switches))
    rows=[]
    for (pid,tid),w in workers.items():
        samples=w['samples']
        windows=[(a[0],b[0],(b[1]-a[1])/10000,(b[2]-a[2])/10000,b[3]-a[3])
                 for a,b in zip(samples,samples[1:])]
        busy=[x for x in windows if x[2]+x[3]>=125]
        inside=[x for x in busy if x[1]>=w['start'] and x[0]<=w['end']]
        rows.append([w['seat'],pid,tid,w['peak_ms'],len(samples),round(samples[-1][0]-samples[0][0],4),
                     len(busy),len(inside),len(busy)-len(inside),sum(t[2] for t in inside),
                     sum(t[3] for t in inside),sum(t[4] for t in inside)])
    with out.open('w',encoding='utf-8-sig',newline='') as f:
        wr=csv.writer(f)
        wr.writerow('seat pid tid present_ms samples seconds windows_cpu_at_least125ms busy_overlap_peak busy_elsewhere peak_busy_windows_kernel_ms peak_busy_windows_user_ms peak_busy_context_switches'.split())
        wr.writerows(rows)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args();analyze(args.source,args.output)

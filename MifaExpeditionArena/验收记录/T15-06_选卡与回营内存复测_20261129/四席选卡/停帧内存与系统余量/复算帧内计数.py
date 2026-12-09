"""Align Windows counter brackets with individual frame intervals and sampled card menus."""
import argparse
from bisect import bisect_left, bisect_right
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
MIB = 1024**2
ROOMS = (
    ('172963b3703c4edfa0b3a8ca1522e7c4','DXGI'),
    ('5eeb7433dd6e440190791fbb65ff820d','FrameView'),
    ('ab9b788685574cfdb6076bf16f11a189','DXGI'),
    ('0deeee0f991a40e394c7bac816f7188d','DXGI'),
    ('33d391481e6147c7b47238378c0b6777','DXGI'),
    ('469fba07c06f4d018cb0f68c09404b5a','DXGI'),
    ('daad16d19fd94b8eb743460f3cc72cde','DXGI'),
    ('02d33a65fefc4a03876f098128b1214f','DXGI'),
    ('e362a64a16d24130807770cd61aa4de0','DXGI'),
)


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def save_csv(path, rows):
    with path.open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def process_counters(run, folder):
    host=BASE/'系统计数'/run/'host_choice_counters.csv'
    if not host.is_file():
        host=folder/'performance'/'choice_host_memory.csv'
    if host.is_file():
        rows=read_csv(host)
        return {s:[r for r in rows if r['seat']==s] for s in '1234'}, True, [host]
    files=[folder/'performance'/f'P{s}'/'process.csv' for s in '1234']
    return {s:read_csv(path) for s,path in zip('1234',files)}, False, files


def difference(first,last,key):
    return int(last[key])-int(first[key])


def join_room(result, run, stream, folder):
    menu_path=folder/stream/'choice_windows.csv'
    slow_path=folder/stream/'slow_choice_presents.csv'
    seats, host, sources=process_counters(run,folder)
    for path in [menu_path,slow_path,*sources]:
        result['sources'][str(path.relative_to(BASE))]=hashlib.sha256(path.read_bytes()).hexdigest()
    clocks={s:[float(r['qpc_s']) for r in rows] for s,rows in seats.items()}
    for s,rows in seats.items():
        assert clocks[s]==sorted(set(clocks[s])) and len({r['pid'] for r in rows})==1
    for row in read_csv(slow_path):
        if float(row['ms'])<=250:
            continue
        seat=row['seat']
        rows=seats[seat]; times=clocks[seat]
        a,b=float(row['from_qpc']),float(row['to_qpc'])
        lo=bisect_right(times,a)-1
        hi=bisect_left(times,b)
        if lo<0 or hi>=len(rows): continue
        for i in range(lo,hi):
            left,right=times[i:i+2]
            r,t=rows[i:i+2]
            result['steps'].append(dict(run=run,source=stream,seat=seat,tick=row['tick'],present_ms=float(row['ms']),
                        frame_start_qpc=a,frame_end_qpc=b,sample_from_qpc=left,sample_to_qpc=right,
                        from_ms_relative_to_frame=(left-a)*1000,to_ms_relative_to_frame=(right-a)*1000,
                        fully_inside=int(a<=left and right<=b),private_change_B=difference(r,t,'private_B'),
                        working_set_change_B=difference(r,t,'working_set_B'),
                        page_fault_delta=difference(r,t,'total_process_page_faults') if host else ''))
    if not host: return
    for row in read_csv(menu_path):
        seat=row['seat']; times=clocks[seat]; rows=seats[seat]
        a,b=float(row['open_qpc']),float(row['close_qpc'])
        lo=bisect_right(times,a)-1; hi=bisect_left(times,b)
        pre_start=bisect_left(times,a-2)
        # Keep complete pre-open 2s coverage and both ends of the menu. Emit exclusions.
        covered=times[0]<=a-2 and lo>=0 and hi<len(times) and float(row['frames'] or 0)>0
        samples=rows[lo:hi+1] if covered else []
        pres=rows[pre_start:lo+1] if covered else []
        result['windows'].append(dict(run=run,source=stream,seat=seat,tick=row['tick'],offers=row['offers'],
                    start_qpc=a,end_qpc=b,frame_count=row['frames'],cover_pct=row['coverage_pct'],
                    max_frame_ms=row['max_ms'],counters_complete=int(covered),counter_rows=len(samples),
                    available_pre2_median_MiB=median(int(r['available_B'])/MIB for r in pres) if pres else '',
                    available_bracket_min_MiB=min((int(r['available_B'])/MIB for r in samples),default=''),
                    commit_headroom_min_MiB=min((int(r['commit_headroom_B'])/MIB for r in samples),default=''),
                    system_page_reads_max_per_s=max((float(r['system_page_reads_per_s']) for r in samples if r['system_page_reads_per_s']),default=''),
                    process_page_faults=difference(samples[0],samples[-1],'total_process_page_faults') if samples else '',
                    private_change_B=difference(samples[0],samples[-1],'private_B') if samples else ''))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extra-room',action='append',default=[])
    args=parser.parse_args()
    result={'steps':[],'windows':[],'sources':{}}
    for run,stream in (*ROOMS,*((r,'DXGI') for r in args.extra_room)):
        join_room(result,run,stream,BASE/run)
    save_csv(HERE/'逐长帧分段字节与页错.csv', result['steps'])
    save_csv(HERE/'逐菜单系统余量.csv', result['windows'])
    (HERE/'采集输入SHA256.json').write_text(json.dumps(result['sources'],ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for run in dict.fromkeys(r['run'] for r in result['windows']):
        group=[r for r in result['windows'] if r['run']==run]
        valid=[r for r in group if r['counters_complete']]
        print(run[:4],len(valid),len(group))
        for low,high in ((0,50),(50,250),(250,float('inf'))):
            g=[r for r in valid if low<float(r['max_frame_ms'])<=high]
            if g:
                pre=[r['available_pre2_median_MiB'] for r in g]
                print(low,high,len(g),round(min(pre),3),round(median(pre),3),round(max(pre),3))


if __name__=='__main__':
    main()


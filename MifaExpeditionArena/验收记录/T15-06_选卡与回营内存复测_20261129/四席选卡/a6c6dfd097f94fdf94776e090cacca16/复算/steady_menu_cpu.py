"""Pair steady-menu memory increases with independent thread and process CPU sampling."""
from bisect import bisect_left,bisect_right
from collections import defaultdict
from pathlib import Path
import argparse,csv,json,struct
ROW=struct.Struct('<dIIQQIHH')
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def main():
    args=argparse.ArgumentParser();args.add_argument('room',type=Path);args.add_argument('cpu',type=Path)
    args.add_argument('out',type=Path);a=args.parse_args()
    seats=json.loads((a.room/'performance/seat_processes.json').read_text(encoding='utf-8'))['seats']
    candidates=json.loads((a.room/'实际呈现线程身份.json').read_text(encoding='utf-8'))
    memory=[r for r in read(a.room/'两房选卡与私有内存.csv') if r['run']==a.room.name and float(r['private_MiB'])>=15 and float(r['dxgi_menu_max_ms'])<=50]
    tape={s:[] for s in seats}
    for row in read(a.cpu/'cpu.csv'):tape[row['seat']].append(row)
    ids={(r['seat'],int(r['tid'])):r for r in read(a.cpu/'thread-identities.csv')}
    want=set();pairs=[]
    for m in memory:
        s=m['seat'];pid=int(seats[s]['pid'])
        series=tape[s];times=[float(r['qpc_s']) for r in series]
        for kind,left,right in [('process_observation','process_before_qpc','process_after_qpc'),('menu','menu_open_qpc','menu_close_qpc')]:
            i=bisect_right(times,float(m[left]))-1;j=bisect_left(times,float(m[right]))
            if i<0 or j>=len(series):continue
            before,after=series[i],series[j];lo,hi=times[i],times[j]
            want.update(((pid,round(lo,7)),(pid,round(hi,7))))
            k=(int(after['kernel_100ns'])-int(before['kernel_100ns']))/1e4
            u=(int(after['user_100ns'])-int(before['user_100ns']))/1e4
            pairs.append(dict(seat=s,pid=pid,tick=int(m['tick']),sample_kind=kind,start=lo,end=hi,
                seconds=round(hi-lo,5),private_MiB=float(m['private_MiB']),menu_max_ms=float(m['dxgi_menu_max_ms']),
                proc_kernel_ms=k,proc_user_ms=u,proc_kernel_ms_per_s=round(k/(hi-lo),2),
                proc_hard_fault_delta=int(after['hard_faults_cumulative'])-int(before['hard_faults_cumulative'])))
    endpoints=defaultdict(dict)
    with (a.cpu/'threads.bin').open('rb') as f:
        for chunk in iter(lambda:f.read(ROW.size*8192),b''):
            for t,pid,tid,k,u,sw,state,why in ROW.iter_unpack(chunk):
                key=pid,round(t,7)
                if key in want:endpoints[key][tid]=(k,u)
    for v in pairs:
        s,pid=v['seat'],v['pid']
        before=endpoints[pid,round(v['start'],7)];after=endpoints[pid,round(v['end'],7)]
        threads=[]
        for tid in before.keys()&after.keys():
            k=(after[tid][0]-before[tid][0])/1e4;u=(after[tid][1]-before[tid][1])/1e4
            if k<0 or u<0:continue
            meta=ids.get((s,tid),{})
            threads.append(dict(tid=tid,kernel_ms=k,user_ms=u,total_ms=k+u,entry_module=meta.get('win32_start_module'),
                entry_rva=meta.get('win32_start_rva'),present=(tid==candidates[s]['candidate'])))
        threads.sort(key=lambda t:-t['total_ms'])
        v['top_threads']=threads[:4]
    a.out.write_text(json.dumps(pairs,ensure_ascii=False,indent=2),encoding='utf-8')
    for v in pairs:print(v['seat'],v['tick'],v['sample_kind'],v['proc_kernel_ms_per_s'],v['proc_hard_fault_delta'])
if __name__=='__main__':main()

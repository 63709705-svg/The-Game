import csv,json,struct,sys
from bisect import bisect_left,bisect_right
from pathlib import Path
from collections import defaultdict,Counter

folder=Path(sys.argv[1]); data=defaultdict(list); threads=defaultdict(dict)
with (folder/'cpu.csv').open(encoding='utf-8-sig',newline='') as f:
    for r in csv.DictReader(f): data[r['pid']].append(r)
rows=json.loads((folder/'host_choice_join.json').read_text(encoding='utf8'))['long_frames']
peaks=[x for x in rows if float(x['ms'])>=250]; bands=defaultdict(set)
for r in peaks:
    pid=r['pid']; times=[float(x['qpc_s']) for x in data[pid]]; lo=float(r['begin_qpc_s']);hi=float(r['end_qpc_s']); i=bisect_right(times,lo)-1;j=bisect_left(times,hi)
    if 0<=i<j<len(times):bands[int(pid)].update(times[i:j+1]);r['indices']=i,j
record=struct.Struct('<dIIQQIHH');size=record.size
with (folder/'threads.bin').open('rb') as f:
    for chunk in iter(lambda:f.read(size*8192),b''):
        for t,pid,tid,k,u,sw,state,reason in record.iter_unpack(chunk):
            if pid in bands and round(t,7) in bands[pid]:threads[pid].setdefault(tid,{})[round(t,7)]=(k,u,sw,state,reason)
for r in peaks:
    if 'indices' not in r:continue
    i,j=r.pop('indices');pid=r['pid']; table=data[pid];x,y=table[i],table[j];r['cpu_outer_window_s']=round(float(y['qpc_s'])-float(x['qpc_s']),4)
    r['process_user_cpu_ms']=round((int(y['user_100ns'])-int(x['user_100ns']))/10000,2);r['process_kernel_cpu_ms']=round((int(y['kernel_100ns'])-int(x['kernel_100ns']))/10000,2);r['process_hard_fault_delta']=int(y['hard_faults_cumulative'])-int(x['hard_faults_cumulative']);r['thread_samples_including_bounds']=j-i+1
    low=float(x['qpc_s']); high=float(y['qpc_s']); uses=[]
    for tid,hist in threads[int(pid)].items():
        if low not in hist or high not in hist:continue
        a,b=hist[low],hist[high]; cpu_ms=(b[0]+b[1]-a[0]-a[1])/10000
        if cpu_ms or b[2]-a[2]:uses.append(dict(tid=tid,cpu_ms=round(cpu_ms,3),context_switches=b[2]-a[2],states=[[round(t-low,3),v[3],v[4] if v[3]==5 else None] for t,v in sorted(hist.items()) if low<=t<=high]))
    r['most_cpu_threads']=sorted(uses,key=lambda u:-u['cpu_ms'])[:6]
result={'sample_period_s':.25,'thread_row_format':record.format,'row_fields':['qpc_s','pid','tid','kernel_100ns','user_100ns','context_switches','state','wait_reason'],'cpu_sample_wall_cost_ms':{},'menu_peaks_at_least_250ms':peaks}
for pid,tab in data.items():
    vals=sorted(float(r['sample_cost_ms']) for r in tab);result['cpu_sample_wall_cost_ms'][pid]={'median':vals[len(vals)//2],'max':vals[-1],'samples':len(vals)}
(folder/'cpu_join.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print([(s['seat'],s['ms'],s.get('process_user_cpu_ms'),s.get('process_kernel_cpu_ms'),s.get('process_hard_fault_delta')) for s in peaks])

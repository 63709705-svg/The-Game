"""Compare fixed battle-tick windows across existing rounds to prespecify a 22-second native trace."""
from bisect import bisect_left,bisect_right
import csv
from pathlib import Path
from statistics import median

OUT=Path(__file__).resolve().parent
RAW=OUT.parents[1]/'11_西北预放单位修正后十局'/'第二轮中断_第十局野外'
def main():
    with (RAW/'performance/process.csv').open(encoding='utf-8-sig') as f:
        samples=[(float(r['qpc_s']),int(r['private_B'])/1048576) for r in csv.DictReader(f)]
    times=[t for t,p in samples]
    field={r:[] for r in range(1,10)}
    with next(RAW.glob('lua_player*.log')).open('rb') as f:
        for line in f:
            if b' event=SOAK30_SAMPLE ' not in line or b' phase=field ' not in line:continue
            row=dict(x.split(b'=',1) for x in line.split(b'[MIFA] ',1)[-1].split() if b'=' in x)
            r=int(row[b'round'])
            if r in field:field[r].append((int(row[b'tick']),int(row[b'counter_ns'])/1e9))
    def window(t1,t2):
        chunk=[p for t,p in samples[bisect_left(times,t1):bisect_right(times,t2)]]
        return median(chunk) if chunk else None
    choices=[]
    for tick in range(7200,9301,60):
        row=dict(start_target_tick=tick,approx_start_min=tick/1200)
        for r,marks in field.items():
            a=next(t for k,t in marks if k>=tick)
            p,q=window(a+1,a+5),window(a+16,a+20)
            row[f'r{r}_delta_MiB']=q-p
        vals=[row[f'r{r}_delta_MiB'] for r in range(1,10)]
        row.update(positive_all=sum(v>0 for v in vals),positive_last3=sum(v>0 for v in vals[-3:]),
                   median_all_MiB=median(vals),median_last3_MiB=median(vals[-3:]))
        choices.append(row)
    with (OUT/'九局第六至八分钟预选22秒窗口.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=choices[0]);w.writeheader();w.writerows(choices)
    eligible=[r for r in choices if r['positive_last3']==3 and r['r1_delta_MiB']>0]
    for r in sorted(eligible,key=lambda r:(r['positive_all'],r['median_all_MiB']),reverse=True)[:4]:print(r)
if __name__=='__main__':main()

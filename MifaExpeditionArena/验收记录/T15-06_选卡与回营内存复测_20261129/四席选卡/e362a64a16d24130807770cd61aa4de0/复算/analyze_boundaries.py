"""Resolve measured project callback bodies, spacing, and bookkeeping inside captured long Presents."""
import argparse,csv,json,re
from collections import Counter,defaultdict
from pathlib import Path
BOUND=re.compile(r'event=CHOICE_GAME_BOUNDARY samples=([0-9,;]+) run=([0-9a-f]+)')
GC=re.compile(r'\[MIFA_CHOICE_GC\] run=([0-9a-f]+) begin_ns=(\d+) gc_end_ns=(\d+) end_ns=(\d+)')
PULSE=re.compile(r'game_seq=(\d+) game_active=(\d+) game_start_ns=(\d+) game_end_ns=(\d+) game_return_ns=(\d+)')

def read_csv(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def ns(s):
    from decimal import Decimal
    return int(Decimal(str(s))*10**9)
def take(segs,start,end):
    out=Counter();last=start
    for a,b,tag in segs:
        if b<=start:continue
        if a>=end:break
        lo=max(a,start);hi=min(b,end)
        if hi>lo:
            assert lo>=last,(tag,lo,last,a,b)
            out[tag]+=hi-lo;last=hi
    return out

def unpack(room,seat):
    log=room/f'lua_player0{seat}_test_account{seat}.log'
    rows={};ret={};gcs=[];pulses=[];gc_cover=[]
    for line in log.read_text(encoding='utf-8-sig').splitlines():
        hit=BOUND.search(line)
        if hit:
            assert hit[2]==room.name
            for encoded in hit[1].split(';'):
                seq,p,e,s,f,b,a=map(int,encoded.split(','))
                assert seq not in rows and p<=e<=s<=f and {b,a}<={0,1}
                rows[seq]=(p,e,s,f,b,a)
                if seq>1:
                    assert ret.get(seq-1,p)==p
                    ret[seq-1]=p
        cover=re.search(r'\[MIFA_WAIT_GC_COVER\] run=([0-9a-f]+) seen=(\d+) counter_ns=(\d+) stream_open=(\d+)',line)
        if cover:
            assert cover[1]==room.name
            gc_cover.append((int(cover[2]),int(cover[3]),int(cover[4])))
        hit=GC.search(line)
        if hit:
            assert hit[1]==room.name
            a,b,c=map(int,hit.groups()[1:])
            assert a<=b<=c
            gcs.extend([(a,b,'gc_sweep'),(b,c,'gc_post')])
        hit=PULSE.search(line)
        if hit:
            seq,active,entered,ended,returned=map(int,hit.groups())
            if not active and seq:
                assert ret.get(seq,returned)==returned
                ret[seq]=returned
            pulses.append((seq,active,entered,ended,returned))
    available=[]
    for seq,(p,e,s,f,_,__) in rows.items():
        if p:available.append((p,e,'between'))
        available.extend(((e,s,'pre'),(s,f,'game')))
        if seq in ret:
            assert ret[seq]>=f
            available.append((f,ret[seq],'post'))
    available.sort();gcs.sort()
    for seg,x in zip(available,available[1:]):
        assert seg[1]<=x[0],(seg,x)
    return available, gcs, dict(retained_callbacks=len(rows),unique_pulse_snapshots=len({p[0] for p in pulses}),pulse_rows=len(pulses),completed_slow_gc=len(gcs)//2,gc_coverage_marks=len(gc_cover),gc_seen_lower_bound=gc_cover[-1][0] if gc_cover else None,gc_first_ns=gc_cover[0][1] if gc_cover else None,gc_last_ns=gc_cover[-1][1] if gc_cover else None,all_gc_stream_open=all(x[2] for x in gc_cover) if gc_cover else None)

def write_csv(path,records,fields):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(records)

from bisect import bisect_left,bisect_right
from collections import defaultdict
import hashlib

def summarize_windows(room,out,data):
    freq=json.loads((room/'performance'/'frame_capture.json').read_text(encoding='utf-8-sig'))['clock_start']['frequency_hz']
    assert 10**9%freq==0
    ids=json.loads((room/'performance'/'seat_processes.json').read_text(encoding='utf-8-sig'))['seats']
    by_pid={int(v['pid']):s for s,v in ids.items()}
    all_windows=[];maximums=[];audits={}
    for stream in ('DXGI','FrameView'):
        meta=room/stream/'choice_windows.csv'
        frame=room/'DXGI'/'dxgi_frames.csv' if stream=='DXGI' else room/'performance'/'present.csv'
        if not meta.is_file() or not frame.is_file(): continue
        frames=defaultdict(list);chains=defaultdict(set)
        with frame.open(encoding='utf-8-sig',newline='') as f:
            for record in csv.DictReader(f):
                pid=int(record['ProcessId'])
                if pid not in by_pid or not record['MsBetweenPresents']: continue
                seat=by_pid[pid];end=int(record['QpcTime'])*(10**9//freq)
                fr_ms=float(record['MsBetweenPresents'])
                if fr_ms<=0:continue
                start=end-round(fr_ms*1e6)
                chains[seat].add(record['SwapChainAddress'])
                frames[seat].append((end,start,fr_ms))
        assert all(len(values)==1 for values in chains.values()),chains
        for seat in frames:frames[seat].sort()
        times={s:[f[0] for f in v] for s,v in frames.items()}
        seats_max={}
        for r in read_csv(meta):
            seat=r['seat'];a,b=ns(r['open_qpc']),ns(r['close_qpc'])
            if b<=a:continue
            sets,gcs,info=data[seat]
            pieces=take(sets,a,b);gc=take(gcs,a,b)
            active=[(x,y,name) for x,y,name in sets if x<b and y>a]
            by={}
            for tag in ('game','between','pre','post'):
                by[tag+'_max_ms']=round(max((y-x for x,y,name in active if name==tag),default=0)/1e6,6)
                by[tag+'_sum_ms']=round(pieces[tag]/1e6,6)
            wnd=dict(source=stream,seat=seat,tick=r['tick'],open_ns=a,close_ns=b,measured_callbacks=sum(name=='game' for x,y,name in active),
                coverage_pct=100*sum(pieces.values())/(b-a),unknown_ms=(b-a-sum(pieces.values()))/1e6,
                gc_work_over20_ms=gc['gc_sweep']/1e6,gc_post_over20_ms=gc['gc_post']/1e6,**by)
            all_windows.append(wnd)
            if seat not in frames:continue
            fs=frames[seat][bisect_left(times[seat],a):bisect_right(times[seat],b)]
            complete=[f for f in fs if f[1]>=a]
            if not complete:continue
            e,start,ms=max(complete,key=lambda f:f[2])
            assert abs(ms-float(r['max_ms']))<0.15,(stream,seat,r['tick'],ms,r['max_ms'])
            row=dict(source=stream,seat=seat,tick=r['tick'],frame_ms=ms,start_ns=start,end_ns=e)
            calc=take(sets,start,e);gct=take(gcs,start,e)
            row.update({name+'_ms':calc[name]/1e6 for name in ['game','between','pre','post']})
            row.update(unknown_ms=(e-start-sum(calc.values()))/1e6,gc_sweep_ms=gct['gc_sweep']/1e6,gc_post_ms=gct['gc_post']/1e6)
            if seat not in seats_max or row['frame_ms']>seats_max[seat]['frame_ms']:seats_max[seat]=row
        maximums.extend(seats_max[s] for s in sorted(seats_max))
    if all_windows:write_csv(out/'全部席窗回调与GC覆盖.csv',all_windows,all_windows[0].keys())
    if maximums:write_csv(out/'各席最慢原生帧的回调分解.csv',maximums,maximums[0].keys())
    for stem in ['DXGI','FrameView']:
        for s in '1234':
            segment=[x for x in all_windows if x['source']==stem and x['seat']==s]
            if not segment:continue
            length=sum(x['close_ns']-x['open_ns'] for x in segment)/1e6
            audits[stem+' / '+s]=dict(windows=len(segment),with_callback=sum(x['measured_callbacks']>0 for x in segment),
                min_coverage_pct=min(x['coverage_pct'] for x in segment),total_coverage_pct=100*(1-sum(x['unknown_ms'] for x in segment)/length),
                max_game_ms=max(x['game_max_ms'] for x in segment),max_between_ms=max(x['between_max_ms'] for x in segment),
                overlapping_slow_gc_ms=sum(x['gc_work_over20_ms']+x['gc_post_over20_ms'] for x in segment))
    (out/'逐席菜单覆盖摘要.json').write_text(json.dumps(audits,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('room',type=Path);parser.add_argument('out',type=Path);args=parser.parse_args()
    room=args.room;args.out.mkdir(parents=True,exist_ok=True)
    data={s:unpack(room,s) for s in '1234'}
    summarize_windows(room,args.out,data)
    coverage={s:d[2] for s,d in data.items()}
    chunks=[]
    for stream in ('DXGI','FrameView'):
        p=room/stream/'slow_choice_presents.csv'
        if not p.is_file():continue
        for r in read_csv(p):
            seat=r['seat'];a,b=ns(r['from_qpc']),ns(r['to_qpc'])
            cat=take(data[seat][0],a,b);gc=take(data[seat][1],a,b)
            bounds=dict(run=room.name,source=stream,seat=seat,tick=r['tick'],frame_ms=(b-a)/1e6,start_ns=a,end_ns=b)
            for key in ('game','between','pre','post'):bounds[key+'_ms']=cat[key]/1e6
            bounds.update(unknown_ms=(b-a-sum(cat.values()))/1e6,gc_sweep_ms=gc['gc_sweep']/1e6,gc_post_ms=gc['gc_post']/1e6)
            chunks.append(bounds)
    fields=['run','source','seat','tick','frame_ms','start_ns','end_ns','game_ms','between_ms','pre_ms','post_ms','unknown_ms','gc_sweep_ms','gc_post_ms']
    write_csv(args.out/'帧与顶层回调逐段.csv',chunks,fields)
    (args.out/'回调与SDK覆盖.json').write_text(json.dumps(coverage,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(coverage,len(chunks))
if __name__=='__main__':main()

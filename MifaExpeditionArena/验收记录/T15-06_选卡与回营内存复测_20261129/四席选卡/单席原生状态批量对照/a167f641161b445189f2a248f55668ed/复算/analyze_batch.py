"""Pair repeated single/multi freezes on the same unit IDs and link both state changes to actual presents."""
import bisect,csv,json,re,statistics,sys
from collections import Counter,defaultdict
from pathlib import Path
def load(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def save(f,rows):
    if not rows:return
    with f.open('w',encoding='utf-8-sig',newline='') as h:
        w=csv.DictWriter(h,list(rows[0]));w.writeheader();w.writerows(rows)
def dist(a):
    v=sorted(a)
    return dict(count=len(v),min=v[0],median=statistics.median(v),p95=v[(len(v)*95+99)//100-1],max=v[-1])
def main(room,out):
    out.mkdir(parents=True,exist_ok=True)
    perf=room/'performance';fr=perf/'frames'
    identity=load(perf/'target.json');pid=identity['pid'];meta=load(fr/'seat-present.json');freq=load(fr/'frame_capture.json')['clock_start']['frequency_hz']
    assert meta['run']==room.name and meta['pids']==[pid] and meta['events_lost']==meta['log_buffers_lost']==0
    sys.path.insert(0,str(Path('MifaExpeditionArena/playtest_assets').resolve()))
    if (Path(__file__).resolve().parent/'dxgi_events.py').exists():sys.path.insert(0,str(Path(__file__).resolve().parent))
    from dxgi_events import qpc_events
    native=defaultdict(list);pending={}
    for t,owner,tid,kind,props in qpc_events(fr/'seat-present.etl'):
        assert owner==pid
        key=(tid,kind if kind in (42,55) else kind-1)
        if kind in (42,55):
            pending[key]=(t,int(props['pIDXGISwapChain'],16),props['Flags'])
        elif key in pending:
            start,chain,flags=pending.pop(key)
            if not flags&1 and int(props['Result'],0)==0:native[chain].append((start,tid))
    chain=max(native,key=lambda c:len(native[c]));dx=sorted(set(t*10**9//freq for t,_ in native[chain]))
    sdk=sorted(set(int(r['QpcTime'])*10**9//freq for r in csv.DictReader((fr/'present.csv').open(encoding='utf-8-sig')) if int(r['ProcessId'])==pid and int(r['SwapChainAddress'],16)==chain))
    logs=next(room.glob('lua_player01*.log')).read_text(encoding='utf-8-sig',errors='replace').splitlines()
    pair=[];mask=[];edge=[];units={};stack={}
    for line in logs:
        if room.name not in line or 'event=FREEZE_' not in line:continue
        kv=dict(re.findall(r'\b(\w+)=([^\s]+)',line));kind=kv['event']
        if kind=='FREEZE_NATIVE_UNITS':
            ids=[int(i) for i in kv['ids'].split(',')];assert len(set(ids))==int(kv['subjects']);units[kv['subjects']]=ids
        elif kind=='FREEZE_MASK':mask.append(kv)
        elif kind=='FREEZE_EDGE':edge.append(kv)
        elif kind=='FREEZE_STACK_RESULT':stack=kv
        elif kind=='FREEZE_PAIR':pair.append(kv)
    assert len(pair)==48 and len(mask)==16 and len(edge)==2 and len(units)==3
    operations=[];trials=[];frames=[]
    for k in pair:
        n=int(k['scale']);trial=int(k['trial']);arm=k['arm'];seq=int(k['seq'])
        assert int(k['held'])==int(k['guard'])==int(k['balanced'])==n
        assert arm==('multi' if (trial-1)%4 in (1,2) else 'single')
        timings={key:int(k[key]) for key in ('begin_ns','added_ns','release_ns','finished_ns')}
        add=(timings['added_ns']-timings['begin_ns'])/1e6;release=(timings['finished_ns']-timings['release_ns'])/1e6
        row=dict(seq=seq,subjects=n,trial=trial,arm=arm,add_ms=add,release_ms=release,total_ms=add+release,max_drift=float(k['max_drift']))
        trials.append(row)
        for label,start,end in [('hold',timings['begin_ns'],timings['added_ns']),('release',timings['release_ns'],timings['finished_ns'])]:
            rec=dict(seq=seq,subjects=n,trial=trial,arm=arm,operation=label,start_ns=start,end_ns=end,cpu_wall_ms=(end-start)/1e6)
            for src,stream in [('dxgi',dx),('frameview',sdk)]:
                idx=bisect.bisect_right(stream,start)
                if not 0<idx<len(stream):rec[src+'_has_frame']=0;continue
                before,after=stream[idx-1:idx+1]
                # A sampled SDK chunk can miss arbitrary frames. Never infer a long frame across a hole between chunks.
                if src=='frameview' and after-before>100_000_000:rec[src+'_has_frame']=0;continue
                assert before<=start<after
                rec[src+'_has_frame']=1
                rec[src+'_cross_ms']=(after-before)/1e6
                peak=0
                for index in range(idx,len(stream)):
                    a,b=stream[index-1:index+1]
                    if a>start+100_000_000:break
                    ms=(b-a)/1e6
                    if src=='frameview' and ms>100:continue
                    peak=max(peak,ms)
                    frames.append(dict(source=src,seq=seq,subjects=n,trial=trial,arm=arm,operation=label,from_ns=a,to_ns=b,ms=ms))
                rec[src+'_peak_100ms']=peak
            operations.append(rec)
    assert any(r['dxgi_has_frame']==1 for r in operations)
    keys=list(dict.fromkeys(k for r in operations for k in r))
    save(out/'native_operations.csv',[{key:r.get(key,'') for key in keys} for r in operations]);save(out/'actual_frames.csv',frames);save(out/'trials.csv',trials)
    comparisons=[];aggregates={}
    for n in (22,31,45):
        subset=[r for r in trials if r['subjects']==n]
        for first in range(0,16,2):
            a,b=subset[first:first+2]
            single,multi=(a,b) if a['arm']=='single' else (b,a)
            comparisons.append(dict(subjects=n,pair=first//2+1,single_seq=single['seq'],multi_seq=multi['seq'],
                                    add_saved_ms=single['add_ms']-multi['add_ms'],release_saved_ms=single['release_ms']-multi['release_ms'],
                                    total_saved_ms=single['total_ms']-multi['total_ms']))
        aggregates[n]={}
        for arm in ('single','multi'):
            sub=[r for r in subset if r['arm']==arm];ops=[r for r in operations if r['subjects']==n and r['arm']==arm]
            aggregates[n][arm]={k:dist(r[k] for r in sub) for k in ('add_ms','release_ms','total_ms','max_drift')}
            for src in ('dxgi','frameview'):
                measured=[r for r in ops if r[src+'_has_frame']]
                aggregates[n][arm][src+'_operations_measured']=len(measured)
                if measured:
                    aggregates[n][arm][src+'_cross_ms']=dist(r[src+'_cross_ms'] for r in measured)
                    aggregates[n][arm][src+'_100ms_max']=dist(r[src+'_peak_100ms'] for r in measured)
    save(out/'paired_differences.csv',comparisons)
    result=dict(run=room.name,pid=pid,swapchain=hex(chain),native_frames=len(dx),frameview_frames=len(sdk),completed_trials=len(trials),
                mask_results={arm:sum(int(r['pass']) for r in mask if r['arm']==arm) for arm in ('single','multi')},edge=edge,
                single_stack=stack['single'],multi_stack=stack['multi'],positive_paired_cpu_savings=sum(r['total_saved_ms']>0 for r in comparisons),
                pooled_paired_cpu_savings_ms=dist(r['total_saved_ms'] for r in comparisons),scales=aggregates)
    (out/'batch_summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('trials',len(trials),'paired lower synchronous cost',result['positive_paired_cpu_savings'],'of',len(comparisons),'actual DXGI operations',sum(r['dxgi_has_frame'] for r in operations),'of',len(operations))
if __name__=='__main__':main(*(Path(v) for v in sys.argv[1:]))

"""Read the installed public Tracy exporter's source records and align completed CPU zones to the local QPC."""
import argparse
import bisect
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from capture_p1_public_tracy import FIELD,HASHES,TRACY

def dump(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')

def exporter(trace,options):
    exe=TRACY/'csvexport.exe'
    assert hashlib.sha256(exe.read_bytes()).hexdigest()==HASHES[exe.name]
    with subprocess.Popen([str(exe),'-s',chr(31),*options,str(trace)],stdout=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW,bufsize=1<<20) as proc:
        head=proc.stdout.readline().rstrip(b'\r\n').split(b'\x1f')
        assert head[:3]==[b'name',b'src_file',b'src_line'] and (head[3]==b'ns_since_start' if '-u' in options else head[3]==b'total_ns')
        for line in proc.stdout:
            parts=line.rstrip(b'\r\n').split(b'\x1f')
            assert len(parts)==len(head),(parts,len(head))
            yield parts
        assert proc.wait()==0

def group(name,src):
    if src.startswith(b'mifa_') and src.endswith(b'.lua'):return 'project_lua'
    if src.endswith(b'.lua'):return 'sdk_or_other_lua'
    if src==b'=[C]':return 'lua_c_boundary'
    if src==b'<python>':return 'python'
    if src==b'ECA Trigger':return 'eca'
    if src.startswith(b'return function'):return 'dynamic_lua'
    if name==b'[lua GC]' or src==b'[lua GC]':return 'lua_gc'
    return 'other'

def sources(trace):
    data=[];keys=Counter();counts=Counter()
    for name,src,ln,total,pct,count,mean,mini,maxi,sd in exporter(trace,[]):
        g=group(name,src);keys[g]+=1;counts[g]+=int(count)
        data.append(dict(name=name.decode('utf8','replace'),source=src.decode('utf8','replace'),line=int(ln),
                         group=g,calls=int(count),total_ns=int(total),min_ns=int(mini),max_ns=int(maxi)))
    return dict(rows=data,locations=dict(keys),calls=dict(counts))

def logread(room):
    meta=json.loads((room/'performance/seat_processes.json').read_text('utf8'))
    assert meta['run']==room.name
    for line in (room/meta['seats']['1']['log']).open('rb'):
        if b'[MIFA]' not in line:continue
        r={k.decode():v.decode('utf8','replace') for k,v in FIELD.findall(line)}
        assert r['run']==room.name and r['client']=='1'
        if 'counter_ns' in r:r['counter_ns']=int(r['counter_ns'])
        yield r

def select(trace,name,source):
    return sorted((int(start),int(d)) for n,src,line,start,d in exporter(trace,['-u','-f',name])
                  if n==name.encode() and src==source.encode())

def historical(room,trace):
    rows=list(logread(room))
    gates={r['stage']:r['counter_ns'] for r in rows if r['event']=='CAMP_TRACY'}
    within=[r for r in rows if gates['enable_return']<=r.get('counter_ns',0)<=gates['stop']]
    a=[r for r in within if r['event']=='NATURAL_CARD_TRACE' and r.get('action') in
       ('probe_begin','touch_begin','request_begin','request_end','touch_end')]
    zone=select(trace,'card_trace','mifa_choice_view.lua')
    assert len(a)==len(zone)==5 and [r['action'] for r in a]==['probe_begin','touch_begin','request_begin','request_end','touch_end']
    match=[dict(kind=r['action'],q=r['counter_ns'],z=z,d=d) for r,(z,d) in zip(a,zone)]
    lo=max(v['q']-v['z']-v['d'] for v in match);hi=min(v['q']-v['z'] for v in match)
    assert lo<=hi
    other=[r for r in within if r['event'] in ('NATURAL_POP','NATURAL_CARD_PULSE','NATURAL_MARK') or
           (r['event']=='NATURAL_CARD_TRACE' and r['action'] in ('CHOICE_INPUT_SENT','PACE_CHOICE','CHOICE_INPUT_SYNC','CHOICE_OPEN','CHOICE_CLOSE'))]
    for z,d in select(trace,'stamp','mifa_natural_party_check.lua'):
        hits=[r for r in other if z+lo<=r['counter_ns']<=z+d+hi]
        assert len(hits)==1
        r,=hits
        match.append(dict(kind=r.get('action',r['event']),q=r['counter_ns'],z=z,d=d))
    assert len(match)==32 and len({m['q'] for m in match})==32
    return sorted(match,key=lambda r:r['z'])

def early(room,trace):
    listed=[r for r in logread(room) if r['event']=='EARLY_TRACY_ANCHOR']
    observed=select(trace,'early_tracy_anchor','mifa_early_tracy_check.lua')
    assert len(observed)>90 and len(observed)<=len(listed)
    assert listed[0]['kind']=='start' and listed[-1]['kind']=='end'
    match=[]
    for item,(z,d) in zip(listed,observed):
        q=item['counter_ns']
        assert int(item['before_ns'])<=q<=int(item['after_ns'])
        match.append(dict(kind=item['kind'],seq=int(item['seq']),q=q,z=z,d=d,
                          before=int(item['before_ns']),after=int(item['after_ns'])))
    assert any(r['kind']=='CHOICE_OPEN' for r in match)
    return match

def saved_client_clock(room,trace):
    # Older embedded Tracy kept the client-timer lane across the entire capture.
    # Every 128th real SDK collector callback logs its third clock return as MIFA_WAIT_GC_COVER.
    logged=[m for m in logread(room) if m['event']=='EARLY_TRACY_ANCHOR']
    kept=select(trace,'early_tracy_anchor','mifa_early_tracy_check.lua')
    assert len(kept)==1 and logged[0]['kind']=='start'
    z,d=kept[0];r=logged[0]
    first=dict(z=z,d=d,q=r['counter_ns'],before=int(r['before_ns']),after=int(r['after_ns']),kind='start')
    coarse=first['q']-z
    collect=select(trace,'step_collector',r'y3\tools\collector.lua')
    clocks=select(trace,'debug_ns_timestamp','=[C]')
    perf=json.loads((room/'performance/seat_processes.json').read_text('utf8'))
    hits=[]
    for line in (room/perf['seats']['1']['log']).open('rb'):
        if b'[MIFA_WAIT_GC_COVER]' not in line:continue
        row=dict(FIELD.findall(line));assert row[b'run'].decode()==room.name
        q=int(row[b'counter_ns'])
        options=[(i,a,n) for i,(a,n) in enumerate(collect) if a+coarse-20000000<=q<=a+n+coarse+20000000]
        if not options:continue
        assert len(options)==1
        i,a,n=options[0]
        called=[(c,t) for c,t in clocks if a<=c and c+t<=a+n]
        assert len(called)>=3
        # c3 is the last timestamp in this ordinary callback. If collector state switches it may log extra inner calls.
        c,t=called[-1]
        hits.append(dict(kind='GC_COVER',seen=int(row[b'seen']),exported_collector_index=i,q=q,z=c,d=t,
                         collector_start=a,collector_duration=n,nested_clock_reads=len(called)))
    assert len(hits)>=4 and all(b['seen']-a['seen']==b['exported_collector_index']-a['exported_collector_index']==128 for a,b in zip(hits,hits[1:]))
    return [first,*hits]

def clockfit(anchors):
    ref=anchors[0]['z']
    # Each source contains the logged QPC. Full-call before/after clocks tighten both bounds.
    def bounds(r):
        lo=r['q']-r['z']-r['d'];hi=r['q']-r['z']
        if 'before' in r:
            lo=max(lo,r['before']-r['z']);hi=min(hi,r['after']-r['z']-r['d'])
        assert lo<=hi
        return lo,hi
    coords=[(v['z']-ref,*bounds(v)) for v in anchors]
    low=max(lo for x,lo,hi in coords);high=min(hi for x,lo,hi in coords)
    sl=-1e-4;sh=1e-4
    for i,(x,a,b) in enumerate(coords):
        for y,c,d in coords[i+1:]:
            sl=max(sl,(c-b)/(y-x));sh=min(sh,(d-a)/(y-x))
    assert sl<=sh,'No single affine clock can include the observed anchors'
    slope=0. if sl<=0<=sh else (sl+sh)/2
    l=max(lo-slope*x for x,lo,hi in coords);h=min(hi-slope*x for x,lo,hi in coords)
    assert l<=h+.1
    return dict(ref_z=ref,offset_ns=(l+h)/2,offset_range_ns=[l,h],slope_delta=slope,
                slope_delta_interval=[sl,sh],unit_slope_bounds=[low,high] if low<=high else None,
                conservative_width_ns=max(hi-lo for x,lo,hi in coords)+(sh-sl)*(coords[-1][0]-coords[0][0]),
                sample_count=len(coords),span_s=(coords[-1][0]-coords[0][0])/1e9,anchors=anchors)

def names(parts):
    return [v.decode('utf8','replace') for v in parts]

def add_early_frames(room,analysis,csv,fit):
    from analyze_party_soak_stalls import present_streams
    def read(path):return json.loads(path.read_text('utf8'))
    own=read(room/'performance/seat_processes.json');assert own['run']==analysis['run']
    trace=read(csv.with_name('dxgi_capture_quality.json'))['capture']
    assert trace==analysis['trace'] and not trace['events_lost'] and not trace['log_buffers_lost']
    streams,_,chains=present_streams(csv,{v['pid']:s for s,v in own['seats'].items()},analysis['frequency_hz'])
    assert chains==analysis['chains']
    records=analysis['unique_frames'].copy()
    spans=[m for m in analysis['all_menus'] if m['seat']=='1']
    battle=next(r['counter_ns']/1e9 for r in logread(room) if r['event']=='NATURAL_MARK' and
                r.get('source_event')=='TRAINING_PHASE' and r.get('phase')=='battle')
    begin=fit['anchors'][0]['q']/1e9;end=fit['anchors'][-1]['q']/1e9
    for a,b,ms,tida,tidb,pc in streams['1']:
        if ms<150 or a<begin or b>end:continue
        fid=f'1/{a:.7f}/{b:.7f}'
        rec=records.setdefault(fid,dict(seat='1',start=a,end=b,ms=ms,tid_start=tida,tid_end=tidb,
                                       confirmed_samples=[],related_windows=[]))
        own_ms=[w for w in spans if all(w['own_range']) and w['own_range'][0]<=a<=b<=w['own_range'][1]]
        contact=[w for w in spans if w['whole_menu'][0]<b and a<w['whole_menu'][1]]
        rec['included_early_phase']=('selectable' if own_ms else 'menu_boundary_or_wait' if contact else
                                     'camp' if b<=battle else 'camp_to_battle' if a<battle else 'combat')
    return records

def zone_frame_report(trace,fit,frames):
    # The official -u output groups by source. Keep only zones intersecting real, measured windows.
    offset=fit['offset_ns'];delta=fit['slope_delta'];ref=fit['ref_z']
    def z(q):return round((q-offset+delta*ref)/(1+delta))
    def q(t):return round(t+offset+delta*(t-ref))
    selected=sorted((z(round(f['start']*1e9)),z(round(f['end']*1e9)),ident,f) for ident,f in frames.items()
                    if f['seat']=='1' and (f.get('included_early_phase') or any(w['full_in_own_visible'] for w in f['related_windows'])))
    starts=[x[0] for x in selected];ends=[x[1] for x in selected]
    assert all(b<=c for (_,b,_,_),(c,_,_,_) in zip(selected,selected[1:]))
    sets=[dict(pieces=[],last_project=None,top=[],source_counts=Counter(),included=0) for _ in selected]
    if not sets:return {}
    first_lo=fit['anchors'][0]['z'];last_hi=fit['anchors'][-1]['z']+fit['anchors'][-1]['d']
    for name,src,line,begin,duration in exporter(trace,['-u']):
        a=int(begin);b=a+int(duration)
        first=bisect.bisect_right(ends,a);last=bisect.bisect_left(starts,b)
        if src.startswith(b'mifa_') and src.endswith(b'.lua'):
            next_frame=bisect.bisect_left(starts,b)
            if next_frame<len(sets):
                m=sets[next_frame]
                if m['last_project'] is None or m['last_project'][0]<b:m['last_project']=(b,a,*names([name,src,line]))
        for i in range(first,last):
            s,e,_,_=selected[i];m=sets[i];left=max(s,a);right=min(e,b)
            if right<=left:continue
            g=group(name,src);m['source_counts'][g]+=1;m['included']+=1
            m['pieces'].append((left,right,g,name,src,line,a,b))
            delta_here=right-left
            if len(m['top'])<16 or m['top'][0][0]<delta_here:
                import heapq
                row=(delta_here,b-a,a,b,*names([name,src,line]))
                if len(m['top'])<16:heapq.heappush(m['top'],row)
                else:heapq.heapreplace(m['top'],row)
    out={}
    for (a,b,fid,f),m in zip(selected,sets):
        pieces=sorted(m.pop('pieces'))
        def union(by=None):
            segments=[]
            for s,e,g,*_ in pieces:
                if by is not None and g!=by:continue
                if segments and s<=segments[-1][1]:segments[-1][1]=max(segments[-1][1],e)
                else:segments.append([s,e])
            return segments
        segments=union()
        gaps=[];prev=a
        for s,e in segments:
            if prev<s:gaps.append((prev,s))
            prev=e
        if prev<b:gaps.append((prev,b))
        def zr(v):
            n,d,s,e,name,src,line=v
            return dict(name=name,source=src,line=int(line),qpc_start_ns=q(s),qpc_end_ns=q(e),inclusive_ms=d/1e6,in_frame_ms=n/1e6)
        def nearest(gap_start,gap_end):
            near={}
            for name,end,label in [('preceding',gap_start,'end'),('following',gap_end,'start')]:
                candidates=[v for v in pieces if (v[1] if label=='end' else v[0])==end]
                for scope in ('project_lua','all'):
                    opts=[v for v in candidates if scope=='all' or v[2]==scope]
                    if opts:
                        s,e,_,n,src,line,x,y=min(opts,key=lambda v:v[7]-v[6])
                        near[name+'_'+scope]=zr((e-s,y-x,x,y,*names([n,src,line])))
            project=[v for v in pieces if v[2]=='project_lua' and v[1]<=gap_start]
            if project:
                s,e,_,n,src,line,x,y=max(project,key=lambda v:(v[1],v[0]))
                near['last_project_before_gap']=zr((e-s,y-x,x,y,*names([n,src,line])))
            return near
        prev=m.pop('last_project')
        if prev:
            e,s,name,src,line=prev
            prev=zr((0,e-s,s,e,name,src,line))
        def biggest(scope):
            ranked=sorted((v for v in pieces if v[2]==scope),key=lambda v:v[1]-v[0],reverse=True)
            seen=set();peak=[]
            for s,e,_,n,src,line,x,y in ranked:
                signature=(n,src,line)
                if signature in seen:continue
                seen.add(signature);peak.append(zr((e-s,y-x,x,y,*names([n,src,line]))))
                if len(peak)==10:break
            return peak
        out[fid]=dict(native_frame_qpc=[f['start'],f['end']],native_ms=f['ms'],frame_inside_calibration=first_lo<=a<=b<=last_hi,
            phase=f.get('included_early_phase','selectable'),native_present_tids=[f['tid_start'],f['tid_end']],
            project_call_ending_before_frame=prev,union_completed_zones_ms=sum(e-s for s,e in segments)/1e6,
            union_ms_by_source={g:sum(e-s for s,e in union(g))/1e6 for g in m['source_counts']},
            uncovered_ms=sum(e-s for s,e in gaps)/1e6,
            longest_uncovered=[dict(qpc_range_ns=[q(s),q(e)],ms=(e-s)/1e6,**nearest(s,e)) for s,e in sorted(gaps,key=lambda v:v[1]-v[0],reverse=True)[:4]],
            top_inclusive_zones=[zr(v) for v in sorted(m['top'],reverse=True)],source_counts=m['source_counts'],
            largest_distinct_project_calls=biggest('project_lua'),largest_distinct_lua_c_boundaries=biggest('lua_c_boundary'),
            native_related_windows=f['related_windows'],confirmed_native_samples=f['confirmed_samples'])
    return out

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('room',type=Path);ap.add_argument('trace',type=Path)
    ap.add_argument('--native',type=Path);ap.add_argument('--historical',action='store_true');args=ap.parse_args()
    room=args.room.resolve();trace=args.trace.resolve()
    catalog=sources(trace);dump(trace.parent/'官方调用源码清单.json',catalog)
    points=historical(room,trace) if args.historical else early(room,trace)
    fit=clockfit(points);dump(trace.parent/'官方相对时钟至原生QPC.json',fit)
    if args.native:
        raw=json.loads(args.native.read_text('utf8'));assert raw['run']==room.name
        frames=raw['unique_frames'] if args.historical else add_early_frames(room,raw,args.native.parent/'DXGI/dxgi_frames.csv',fit)
        dump(trace.parent/'慢帧内同步调用与未覆盖区间.json',zone_frame_report(trace,fit,frames))
    print('zones',sum(catalog['calls'].values()),catalog['locations'],'anchors',len(points),'clock bounds',fit['unit_slope_bounds'],flush=True)

import bisect
from collections import Counter
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from tracy_calls import FIELD,group,exporter,names

def logread(room):
    meta=json.loads((room/'performance/seat_processes.json').read_text('utf8'))
    assert meta['run']==room.name
    for line in (room/meta['seats']['3']['log']).open('rb'):
        if b'[MIFA]' not in line:continue
        r={k.decode():v.decode('utf8','replace') for k,v in FIELD.findall(line)}
        assert r['run']==room.name and r['client']=='3'
        if 'counter_ns' in r:r['counter_ns']=int(r['counter_ns'])
        yield r

def add_early_frames(room,analysis,csv,fit):
    from analyze_party_soak_stalls import present_streams
    def read(path):return json.loads(path.read_text('utf8'))
    own=read(room/'performance/seat_processes.json');assert own['run']==analysis['run']
    trace=read(csv.with_name('dxgi_capture_quality.json'))['capture']
    assert trace==analysis['trace'] and not trace['events_lost'] and not trace['log_buffers_lost']
    streams,_,chains=present_streams(csv,{v['pid']:s for s,v in own['seats'].items()},analysis['frequency_hz'])
    assert chains==analysis['chains']
    records=analysis['unique_frames'].copy()
    spans=[m for m in analysis['all_menus'] if m['seat']=='3']
    battle=next(r['counter_ns']/1e9 for r in logread(room) if r['event']=='NATURAL_MARK' and
                r.get('source_event')=='TRAINING_PHASE' and r.get('phase')=='battle')
    begin=fit['anchors'][0]['q']/1e9;end=fit['anchors'][-1]['q']/1e9
    for a,b,ms,tida,tidb,pc in streams['3']:
        if ms<150 or a<begin or b>end:continue
        fid=f'3/{a:.7f}/{b:.7f}'
        rec=records.setdefault(fid,dict(seat='3',start=a,end=b,ms=ms,tid_start=tida,tid_end=tidb,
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
                    if f['seat']=='3' and (f.get('included_early_phase') or any(w['full_in_own_visible'] for w in f['related_windows'])))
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

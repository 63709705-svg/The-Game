"""Join own-seat native card visibility markers to original DXGI/FrameView present intervals."""
from pathlib import Path
from bisect import bisect_right
from collections import Counter,defaultdict
from decimal import Decimal
import argparse,csv,json,math,re,statistics
FIELDS=re.compile(r'\b(\w+)=([^\s]+)')
def require(ok,why):
    if not ok:raise ValueError(why)
def read_json(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def read_csv(p):
    with p.open(encoding='utf-8-sig',newline='') as f:yield from csv.DictReader(f)
def write_csv(p,rows):
    if not rows:return
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def one(values,why):
    require(len(values)==1,why+' count='+str(len(values)));return values[0]
def mark_time(f):return int(f['counter_ns'])
def parse_seat(path,run,seat):
    worlds=[];opened=None;display=defaultdict(list);traces=defaultdict(list);audio=defaultdict(list)
    with path.open(encoding='utf-8-sig',errors='replace') as f:
        for line_no,line in enumerate(f,1):
            is_audio=' event=FEEDBACK_AUDIO ' in line and ' kind=choice_open ' in line
            if not is_audio and not any(t in line for t in (' event=NATURAL_MARK ',' event=NATURAL_CARD_TRACE ',' event=NATURAL_CHOICE_DISPLAY ')):continue
            r=dict(FIELDS.findall(line));require((r['run'],r['client'])==(run,str(seat)),'foreign run or client')
            r['_line']=line_no
            if is_audio:
                if r['viewer']==str(seat) and r['source']==str(seat):audio[r['token']].append(r)
                continue
            q=mark_time(r);battle=(int(r['round']),int(r['tick']))
            if r['event']=='NATURAL_MARK' and r.get('source_event')=='CHOICE_WORLD':
                if r['paused']=='1':
                    require(opened is None,'nested menu');opened=(battle,q)
                else:
                    require(opened is not None and opened[0]==battle and opened[1]<q,'unpaired real menu')
                    worlds.append((battle,opened[1],q));opened=None
            elif r['event']=='NATURAL_CARD_TRACE' and r.get('action') in ('layout_end','request_begin','rebuild_begin'):
                traces[battle].append(r)
            elif r['event']=='NATURAL_CHOICE_DISPLAY':
                require(int(r['seat'])==seat and r['arm'] in ('immediate','delayed'),'unexpected display seat/arm')
                display[battle,r['token'],int(r['sequence'])].append(r)
    require(opened is None,'incomplete final real menu')
    records=[];unmatched=[];seen=set()
    for (battle,token,sequence),rows in sorted(display.items(),key=lambda kv:kv[0][2]):
        stages=defaultdict(list)
        for r in rows:stages[r['stage']].append(r)
        incomplete=[k for k in ('intent','visible','request') if len(stages[k])!=1]
        if incomplete:
            unmatched.append(dict(seat=seat,round=battle[0],tick=battle[1],token=token,sequence=sequence,reason='incomplete:'+','.join(incomplete)))
            continue
        intent=one(stages['intent'],'intent');shown=one(stages['visible'],'visible');click=one(stages['request'],'request')
        arm=intent['arm'];require(all(q['arm']==arm for q in rows),'arm changed')
        pause_sequence=int(intent.get('pause_sequence',sequence));reward_in_pause=int(intent.get('reward_in_pause',1))
        require(arm==('delayed' if (seat+pause_sequence+reward_in_pause-1)%2==0 else 'immediate'),'counterbalance differs from study')
        require(all(int(row.get('pause_sequence',sequence))==pause_sequence and int(row.get('reward_in_pause',1))==reward_in_pause for row in rows),'display marker changed pause identity')
        require(all(r['due_ns']==intent['due_ns'] and r['click_after_ns']==intent['click_after_ns'] for r in rows),'deadlines changed')
        qi,qv,qr=map(mark_time,(intent,shown,click));require(qi<=qv<=qr,'impossible display order')
        (key,qo,qc)=one([w for w in worlds if w[0]==battle and w[1]<=qv<=qr<=w[2]],'matching world/round/tick')
        seen.add((key,qo))
        real=one([r for r in traces[battle] if r['action']=='request_begin' and r.get('token')==token and qo<=mark_time(r)<=qc],'token-matched original input')
        layouts=[mark_time(r) for r in traces[battle] if r['action']=='layout_end' and qo<=mark_time(r)<=qc]
        require(layouts,'missing original layout completion')
        hidden=[mark_time(r) for r in stages['hidden']]
        hidden_count=[int(r['visible_controls']) for r in stages['hidden']]
        require(all(qi<=t<=qv for t in hidden) and all(n==0 for n in hidden_count),'hidden control was visible')
        require(int(shown['inspected_controls'])==int(shown['visible_controls'])>=2,'native controls not all visible')
        require(len(hidden)==1 and int(stages['hidden'][0]['inspected_controls'])>0,'missing native hidden inspection')
        orig=mark_time(real)
        build=one([r for r in traces[battle] if r['action']=='rebuild_begin' and r.get('token')==token and qi<=mark_time(r)<=qv],'same-token rebuild begin')
        first_possible=mark_time(build)
        cue=None;cue_native=None
        if stages['cue_return']:
            boundary=one(stages['cue_return'],'cue_return');cue=mark_time(boundary)
            actual=one([sound for sound in audio[token] if intent['_line']<sound['_line']<boundary['_line']],'same-seat native open sound in call')
            require(actual['native']=='1' and actual['path']=='2d' and actual['sound']=='134299899' and actual['bus']=='ui','unexpected audio path')
            require(qi<=cue<=hidden[0]<=qv,'open sound did not return before hidden/visible')
            cue_native=int(actual['sound'])
        records.append(dict(seat=seat,round=battle[0],tick=battle[1],token=token,sequence=sequence,arm=arm,
            pause_sequence=pause_sequence,reward_in_pause=reward_in_pause,world_open=qo,world_close=qc,open=qo,closed=qc,intent=qi,cue_return=cue,native_sound=cue_native,first_possible_visible=first_possible,visible=qv,request=qr,native_request=orig,
            last_prior_layout=max((t for t in layouts if t<=qv),default=None),layout_count=len(layouts),
            due=int(shown['due_ns']),click_after=int(click['click_after_ns']),hidden_count=len(hidden),
            visible_controls=int(shown['visible_controls']),inspected_controls=int(shown['inspected_controls'])))
    by_world=defaultdict(list)
    for r in records:by_world[r['world_open'],r['world_close']].append(r)
    for group in by_world.values():
        group.sort(key=lambda r:r['intent'])
        require(len({r['pause_sequence'] for r in group})==1 and len({r['reward_in_pause'] for r in group})==len(group),'native pause/reward sequence mismatch')
        for pos,r in enumerate(group):
            r['part_index']=pos+1;r['tokens_in_world']=len(group)
            if pos:r['open']=r['intent']
            r['next_token']=group[pos+1]['token'] if pos+1<len(group) else ''
            r['next_visible']=group[pos+1]['visible'] if r['next_token'] else None
            if pos+1<len(group):r['closed']=group[pos+1]['intent']
            require(r['open']<=r['visible']<=r['native_request']<=r['closed'],'joined queued token crosses its next request')
            layout=[mark_time(t) for t in traces[(r['round'],r['tick'])] if t['action']=='layout_end' and r['open']<=mark_time(t)<=r['closed']]
            r['last_prior_layout']=max((t for t in layout if t<=r['visible']),default=None);r['layout_count']=len(layout)
    for battle,qo,qc in worlds:
        if (battle,qo) not in seen:unmatched.append(dict(seat=seat,round=battle[0],tick=battle[1],open=qo,closed=qc))
    return records,unmatched
def load_frames(path,hz,pids):
    groups=defaultdict(list);counts=Counter()
    for r in read_csv(path):
        pid=int(r['ProcessId'])
        if pid not in pids:continue
        chain=int(r['SwapChainAddress'],16);end=int(r['QpcTime'])*1000000000//hz
        duration=int(Decimal(r['MsBetweenPresents'])*1000000)
        if duration<=0:continue
        groups[pid,chain].append((end-duration,end));counts[pid,chain]+=1
    out={}
    for pid in pids:
        choices=[(c,g) for (p,c),g in groups.items() if p==pid]
        require(choices,'missing present source for bound seat')
        streams=[]
        for chain,g in choices:
            g=sorted(set(g),key=lambda p:p[1])
            streams.append((chain,[v[1] for v in g],g))
        out[pid]=streams
    return out,counts
def select_frames(streams,a,b):
    found=[]
    for chain,ends,frames in streams:
        idx=bisect_right(ends,a);local=[]
        for j in range(idx,len(frames)):
            v=frames[j]
            if v[0]>=b:break
            if v[1]>a:local.append(v)
        if local:found.append((chain,local))
    if len(found)>1:raise ValueError('multiple active swapchains in one menu; resolve before interpretation')
    return found[0] if found else (None,[])
def frame_bin(a,b,frames):
    length=b-a
    if length<=0:return dict(duration_ms=0,covered_ms=0,coverage_pct=None,contained=0,cross=0,max_contained_ms=None,max_intersect_ms=None,over250=0,over500=0,over1000=0)
    intervals=sorted((max(a,l),min(b,r)) for l,r in frames if r>a and l<b)
    covered=0;last=a
    for l,r in intervals:
        covered+=max(0,r-max(l,last));last=max(last,r)
    full=[(r-l)/1e6 for l,r in frames if a<=l<r<=b]
    touches=[(r-l)/1e6 for l,r in frames if r>a and l<b]
    return dict(duration_ms=length/1e6,covered_ms=covered/1e6,coverage_pct=100*covered/length,contained=len(full),
        cross=len(touches)-len(full),max_contained_ms=max(full,default=None),max_intersect_ms=max(touches,default=None),
        over250=sum(x>250 for x in full),over500=sum(x>500 for x in full),over1000=sum(x>1000 for x in full))
def analyze(room,out):
    manifest=read_json(room/'performance/seat_processes.json');run=manifest['run']
    require(manifest['players']==4 and set(manifest['seats'])=={'1','2','3','4'},'invalid seats')
    pids={int(v['pid']):int(k) for k,v in manifest['seats'].items()}
    require(len(pids)==4 and all(v['image'].lower()=='game_x64h.exe' and v['process_start_filetime']>0 for v in manifest['seats'].values()),'invalid seat identity')
    hz=int(read_json(room/'performance/frame_capture.json')['clock_start']['frequency_hz'])
    dx=read_json(room/'performance/seat-present.json')
    require(dx['run']==run and set(dx['pids'])==set(pids) and dx['events_lost']==dx['log_buffers_lost']==0,'DXGI identity or event loss')
    menus=[];missing=[]
    for k,v in manifest['seats'].items():
        items,unmatched=parse_seat(room/v['log'],run,int(k));menus+=items;missing+=unmatched
    require(menus,'no actual display markers in these logs')
    dx_windows=list(read_csv(room/'DXGI/choice_windows.csv'))
    for m in menus:
        match=one([w for w in dx_windows if int(w['seat'])==m['seat'] and int(w['tick'])==m['tick'] and abs(round(float(w['open_qpc'])*1e9)-m['world_open'])<2000],'DXGI real menu')
        require(abs(round(float(match['close_qpc'])*1e9)-m['world_close'])<2000,'native close differs from prior analysis')
    details=[];bins=[];summary=[];chains={};seen_intervals=set()
    for source,path in [('dxgi',room/'DXGI/dxgi_frames.csv'),('frameview',room/'performance/present.csv')]:
        frames,counts=load_frames(path,hz,pids);chains[source]={f'{p}/{hex(c)}':n for (p,c),n in counts.items()}
        for m in menus:
            pid=next(p for p,s in pids.items() if s==m['seat'])
            chain,observed=select_frames(frames[pid],m['open'],m['closed'])
            identity={k:m[k] for k in ('seat','round','tick','sequence','token','arm')}
            card=m['visible'];build=m['first_possible_visible'];click=m['native_request']
            stream=next((ends for c,ends,_ in frames[pid] if c==chain),[])
            next_index=bisect_right(stream,card-1)
            next_present=stream[next_index] if next_index<len(stream) else None
            m[source+'_first_present_after_visible_ns']=next_present
            m[source+'_first_present_delay_ms']=(next_present-card)/1e6 if next_present is not None else None
            m[source+'_first_present_before_click']=next_present<=click if next_present is not None else None
            phases=[('open_to_visible_receipt',m['open'],card),('verified_before_build',m['open'],build),('native_visibility_transition',build,card),('visible_to_click',card,click),('open_to_click',m['open'],click),('request_to_close',click,m['closed'])]
            for phase,a,b in phases:
                bins.append(dict(source=source,**identity,phase=phase,begin_ns=a,end_ns=b,**frame_bin(a,b,observed)))
            for start,end in observed:
                # Coverage is clipped at each token boundary. Persist a crossing frame just once,
                # owned by the token containing its start; pre-world frames belong to its first token.
                ident=(source,pid,chain,start,end)
                if start<m['open'] and m['part_index']>1:continue
                if ident in seen_intervals:continue
                seen_intervals.add(ident)
                receipt='fully_before' if end<=card else 'fully_after' if start>=card else 'crosses_visible'
                relation=('fully_before_rebuild' if end<=build else 'fully_after_visible' if start>=card else
                    'inside_transition' if build<=start and end<=card else 'crosses_transition')
                start_side='before_rebuild' if start<build else 'after_visible' if start>=card else 'native_visibility_transition'
                details.append(dict(source=source,**identity,swapchain=hex(chain),start_ns=start,end_ns=end,duration_ms=(end-start)/1e6,
                    start_relative_visible_ms=(start-card)/1e6,end_relative_visible_ms=(end-card)/1e6,
                    start_side=start_side,visibility_relation=relation,start_side_vs_receipt='before' if start<card else 'after',receipt_relation=receipt,
                    first_possible_visible_ns=build,visible_receipt_ns=card,start_relative_rebuild_ms=(start-build)/1e6,starts_before_click=start<click,
                    crosses_world_open=start<m['world_open']<end,crosses_click=start<click<end,crosses_world_close=start<m['world_close']<end,
                    crosses_next_token=bool(m['next_token'] and start<m['closed']<end),next_token=m['next_token'] if start<m['closed']<end else '',
                    crosses_next_visible=bool(m['next_visible'] is not None and start<m['next_visible']<end),
                    next_visible_ns=m['next_visible'] if m['next_token'] and start<m['closed']<end else None))
    for m in menus:
        cue=m['cue_return']
        m.update(world_to_cue_return_ms=(cue-m['world_open'])/1e6 if cue is not None else None,
            native_transition_ms=(m['visible']-m['first_possible_visible'])/1e6,card_open_to_cue_return_ms=(cue-m['open'])/1e6 if cue is not None else None,
            cue_call_ms=(cue-m['intent'])/1e6 if cue is not None else None,
            cue_return_to_visible_ms=(m['visible']-cue)/1e6 if cue is not None else None,
            world_to_visible_ms=(m['visible']-m['world_open'])/1e6,open_to_visible_ms=(m['visible']-m['open'])/1e6,visible_to_native_click_ms=(m['native_request']-m['visible'])/1e6,
            intent_to_visible_ms=(m['visible']-m['intent'])/1e6,visible_minus_due_ms=(m['visible']-m['due'])/1e6,request_clock_gap_ms=(m['native_request']-m['request'])/1e6)
    by=defaultdict(list)
    for b in bins:by[b['source'],b['seat'],b['arm'],b['phase']].append(b)
    for (source,seat,arm,phase),g in sorted(by.items()):
        n=sum(t['duration_ms'] for t in g)
        summary.append(dict(source=source,seat=seat,arm=arm,phase=phase,menus=len(g),min_coverage_pct=min((t['coverage_pct'] for t in g if t['coverage_pct'] is not None),default=None),
            union_coverage_pct=100*sum(t['covered_ms'] for t in g)/n if n else None,fully_contained=sum(t['contained'] for t in g),
            largest_fully_contained_ms=max((t['max_contained_ms'] for t in g if t['max_contained_ms'] is not None),default=None),
            largest_intersecting_ms=max((t['max_intersect_ms'] for t in g if t['max_intersect_ms'] is not None),default=None),
            fully_contained_over250=sum(t['over250'] for t in g),fully_contained_over500=sum(t['over500'] for t in g),
            fully_contained_over1000=sum(t['over1000'] for t in g),
            tokens_with_native_open_sound=sum(m['native_sound']==134299899 for m in menus if m['seat']==seat and m['arm']==arm),
            median_open_to_visible_ms=statistics.median(m['open_to_visible_ms'] for m in menus if m['seat']==seat and m['arm']==arm)))
    out.mkdir(parents=True,exist_ok=True)
    write_csv(out/'display_menus.csv',menus);write_csv(out/'display_interval_boundaries.csv',details)
    write_csv(out/'display_coverage.csv',bins);write_csv(out/'display_by_seat_arm.csv',summary)
    (out/'display_join.json').write_text(json.dumps({'run':run,'menus':len(menus),'unmatched_world_or_display_records':missing,'source_counts':chains,
        'distinct_outer_seat_windows':len({(r['seat'],r['world_open'],r['world_close']) for r in menus}), 'queued_additional_tokens':sum(r['part_index']>1 for r in menus),'present_interpretation':'First game submission after native control readback, not physical display exposure. Pre-display attribution requires the interval to end by the same token rebuild_begin.', 'emitted_intervals':len(details),'rows_by_seat_arm':summary},ensure_ascii=False,indent=2),encoding='utf-8')
    return len(menus),len(details)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('room',type=Path);p.add_argument('output',type=Path);v=p.parse_args()
    print(*analyze(v.room,v.output))

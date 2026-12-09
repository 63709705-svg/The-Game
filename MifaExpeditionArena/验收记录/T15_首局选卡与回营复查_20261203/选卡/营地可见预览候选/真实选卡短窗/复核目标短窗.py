"""Join target short capture to QPC across independent local and synchronized source markers."""
from pathlib import Path
import argparse
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
sys.path.insert(0,str(HERE.parents[1]))
from tracy_calls import select,clockfit,logread,sources,zone_frame_report,add_early_frames
from 复核坐标版四席 import decode,study,read,save

def actual_target(room):
    opts=read(room/'supervised_gameplay_launch.json')['gameplay_options']
    level,=[v.split('@')[-1] for v in opts if v.startswith('lua_mifa_target_tracy@')]
    seats={}
    from party_soak_performance import FIELD
    for s,v in read(room/'performance/seat_processes.json')['seats'].items():
        sent=[];accepted=[];flow=[];saved=[]
        for line in (room/v['log']).open('rb'):
            if b'[MIFA]' not in line or not any(k in line for k in (b' event=CHOICE_INPUT_',b' event=TARGET_TRACY_END ',b' event=TARGET_TRACY_SAVED_END ')):continue
            d={k.decode():w.decode('utf8','replace') for k,w in FIELD.findall(line)}
            assert d['client']==s and d['run']==room.name
            if d['event']=='TARGET_TRACY_END':flow.append(d)
            elif d['event']=='TARGET_TRACY_SAVED_END':saved.append(d)
            elif d['event'] in ('CHOICE_INPUT_SENT','CHOICE_INPUT_SYNC') and d.get('source')==s and d.get('batch')=='r1.level'+level and d.get('origin')=='ui':
                if d['event']=='CHOICE_INPUT_SENT':sent.append(d['option'])
                elif d['event']=='CHOICE_INPUT_SYNC' and d['accepted']=='1':accepted.append(d['option'])
        assert len(sent)==1 and sent==accepted and len(flow)==1 and flow[0]['failures']=='0'
        seats[s]=dict(pick=sent[0],ordinary_scenario=flow,saved_end=saved)
    return dict(target=level,seats=seats)

def points(room,trace):
    native=[r for r in logread(room) if r['event']=='TARGET_TRACY_ANCHOR']
    def point(r,t):
        return dict(z=t[0],d=t[1],q=r['counter_ns'],before=int(r['before_ns']),after=int(r['after_ns']),
                    kind=r['kind'],lane=r['lane'],seq=int(r['seq']))
    def valid(pairs):
        try:return clockfit(sorted(pairs,key=lambda v:v['z']))
        except AssertionError:return None
    def search(anchors,lane):
        n=[r for r in native if r['lane']==lane]
        zs=select(trace,'target_'+lane+'_anchor','mifa_target_tracy_check.lua')
        if not zs:return anchors,dict(native=len(n),exported=0,matched=0)
        possible=[]
        for shift in range(len(n)-len(zs)+1):
            paired=[point(row,zone) for row,zone in zip(n[shift:],zs)]
            if valid(anchors+paired):possible.append(paired)
        if len(possible)==1:
            return anchors+possible[0],dict(native=len(n),exported=len(zs),matched=len(possible[0]))
        assert anchors,'no uniquely matched local QPC source'
        # A subset of the logic callback lane can remain unexported. Recover individual unambiguous zones against the client-timer fit.
        paired=[]
        fit=clockfit(sorted(anchors,key=lambda v:v['z']))
        for zone in zs:
            approx=zone[0]+fit['offset_ns']+fit['slope_delta']*(zone[0]-fit['ref_z'])
            opts=[point(row,zone) for row in n if approx-2000000<=row['counter_ns']<=approx+zone[1]+2000000]
            opts=[pt for pt in opts if valid(anchors+paired+[pt])]
            if len(opts)==1:paired.extend(opts)
        return anchors+paired,dict(native=len(n),exported=len(zs),matched=len(paired))
    a,c=search([],'local');assert len(a)>=2
    a,s=search(a,'logic')
    return sorted(a,key=lambda v:v['z']),dict(client=c,sync=s)

def card_source_coverage(room,trace,fit,menu):
    """Map saved calls of the real card_trace function to the independently timed display and input."""
    actions={'prepare_begin','prepare_end','mode_begin','mode_end','image_begin','image_end',
             'rebuild_begin','rebuild_end','layout_begin','layout_end','layout_reused','cards_visible',
             'actual_labels','native_dimensions','probe_begin','touch_begin','request_begin','request_end','touch_end'}
    rows=[r for r in logread(room) if r['event']=='NATURAL_CARD_TRACE' and r['action'] in actions]
    visible,touch=(round(q*1e9) for q in menu['own_range'])
    show=next(r for r in rows if r['action']=='cards_visible' and abs(r['counter_ns']-visible)<200)
    tap=next(r for r in rows if r['action']=='touch_begin' and abs(r['counter_ns']-touch)<200)
    first=next(r for r in reversed(rows[:rows.index(show)]) if r['action']=='rebuild_begin' and
               '/'+menu['batch']+'/' in r.get('token',''))
    last=next(r for r in rows[rows.index(tap):] if r['action']=='touch_end')
    span=rows[rows.index(first):rows.index(last)+1]
    ref=fit['ref_z'];offset=fit['offset_ns'];delta=fit['slope_delta']
    def q(z):return round(z+offset+delta*(z-ref))
    intervals=[(q(z),q(z+d),z,d) for z,d in select(trace,'card_trace','mifa_choice_view.lua')]
    uncertainty=fit['conservative_width_ns']
    candidates={}
    for a,b,z,d in intervals:
        candidates[(a,b,z,d)]={r['counter_ns'] for r in rows if a-uncertainty<=r['counter_ns']<=b+uncertainty}
    # One completed card_trace emits exactly one timestamp. Adjacent calls sometimes share a timing bound.
    # Resolve only forced assignments; ambiguous zones remain explicitly unassigned.
    marked={}
    while True:
        options={zone:values-marked.keys() for zone,values in candidates.items()}
        singles=[(zone,next(iter(values))) for zone,values in options.items() if len(values)==1]
        unique=[(zone,stamp) for zone,stamp in singles if sum(v==stamp for _,v in singles)==1]
        if not unique:break
        for (a,b,z,d),native in unique:
            marked[native]=dict(qpc_start_ns=a,qpc_end_ns=b,export_start_ns=z,export_duration_ns=d)
            del candidates[(a,b,z,d)]
    recorded=[]
    for row in span:
        native=row['counter_ns']
        recorded.append(dict(action=row['action'],native_qpc_ns=native,
                             official_zone=marked.get(native)))
    matched={v['action'] for v in recorded if v['official_zone'] is not None}
    return dict(target_batch=menu['batch'],seat='1',clock_uncertainty_ns=uncertainty,
                exported_card_trace_calls=len(intervals),calibration_native_qpc_ns=[fit['anchors'][0]['q'],fit['anchors'][-1]['q']],
                exact_display_marker='cards_visible' in matched,exact_touch_marker='touch_begin' in matched,
                exact_build_begin='rebuild_begin' in matched,exact_request_bounds={'request_begin','request_end'}<=matched,
                native_build_to_visible_ms=(show['counter_ns']-first['counter_ns'])/1e6,
                native_visible_to_touch_ms=(tap['counter_ns']-show['counter_ns'])/1e6,
                records=recorded)

def process(rid):
    room=HERE.parents[4]/'maps/EntryMap/script/.log'/rid;out=HERE.parents[2]/rid
    t=out/'P1真实目标短窗';trace=t/'p1.tracy'
    receipt=read(t/'采集回执.json')
    assert receipt['room']==rid and receipt['success'] and trace.stat().st_size==receipt['trace_bytes']
    ex=read(room/'performance/seat_exits.json')
    clean=all(s['code_after_job_cleanup']==0 for s in ex['seats'].values())
    frames=decode(room,out/'DXGI',early_exit=not clean);native=out/'实卡与原生帧.json'
    if not native.exists():save(native,study(room,frames,out/'DXGI'))
    n=read(native);cat=sources(trace);save(t/'官方调用源码清单.json',cat)
    pts,coverage=points(room,trace);fit=clockfit(pts);fit['retained_marker_lanes']=coverage
    save(t/'官方相对时钟至原生QPC.json',fit)
    selected=add_early_frames(room,n,frames,fit)
    result=zone_frame_report(trace,fit,selected);save(t/'慢帧内同步调用与未覆盖区间.json',result)
    card=actual_target(room)
    report=dict(room=rid,coverage=coverage,catalog_locations=len(cat['rows']),completed_calls=sum(cat['calls'].values()),
                target=card['target'],actual_choices={},calibration_span_s=fit['span_s'],clock_band_ns=fit['conservative_width_ns'],
                p1_retained_frame_results=result,all_native_exit_codes_zero=clean,
                supervisor_verified_normal_tail=(room/'target_tracy_checks.json').is_file(),native_target_records=card['seats'])
    for s,v in card['seats'].items():
        m=next(v for v in n['all_menus'] if v['seat']==s and v['batch']=='r1.level'+card['target'])
        report['actual_choices'][s]=dict(batch=m['batch'],options=m['cards'],picked=m['selected'],own_range=m['own_range'],
            max_selectable_ms=m['own_max_ms'],inside_frames=m['frames_inside_own'])
        if s=='1':
            report['saved_native_card_markers']=card_source_coverage(room,trace,fit,m)
    save(out/'目标选卡与官方回读.json',report)
    print(report['coverage'],len(cat['rows']),report['completed_calls'],{s:v['max_selectable_ms'] for s,v in report['actual_choices'].items()})
    print([(k,v['frame_inside_calibration'],v['uncovered_ms']) for k,v in result.items()])

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('room');process(a.parse_args().room)

from p3_frame_helpers import logread
from tracy_calls import select,clockfit
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from 复核坐标版四席 import read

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
    return dict(target_batch=menu['batch'],seat='3',clock_uncertainty_ns=uncertainty,
                exported_card_trace_calls=len(intervals),calibration_native_qpc_ns=[fit['anchors'][0]['q'],fit['anchors'][-1]['q']],
                exact_display_marker='cards_visible' in matched,exact_touch_marker='touch_begin' in matched,
                exact_build_begin='rebuild_begin' in matched,exact_request_bounds={'request_begin','request_end'}<=matched,
                native_build_to_visible_ms=(show['counter_ns']-first['counter_ns'])/1e6,
                native_visible_to_touch_ms=(tap['counter_ns']-show['counter_ns'])/1e6,
                records=recorded)

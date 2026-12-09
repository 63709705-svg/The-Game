"""Measure real same-seat windows, exported scopes and paired visibility writes from one P3 trace."""
from pathlib import Path
import argparse
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
from p3_frame_helpers import add_early_frames, zone_frame_report
from p3_target_helpers import actual_target, card_source_coverage, points
from tracy_calls import clockfit, select, sources
from 复核坐标版四席 import decode, read, save, study
from analyze_party_soak_stalls import present_streams


def physical_samples(native,start,end,present_tid):
    combined={}
    for window in native['windows']:
        if str(window['seat'])!='3':
            continue
        for raw in window['samples']:
            sample=raw['capture']
            if not start<=sample['start']<=sample['end']<=end:
                continue
            threads=sample.get('threads',[])
            presenting=[t for t in threads if t['tid']==present_tid]
            clears=[{'tid':t['tid'],'reads':t['texture_clear']} for t in threads if t.get('texture_clear')]
            combined[raw['requested']]={'requested':raw['requested'],'capture_qpc':[sample['start'],sample['end']],
                'clear_workers':clears,'presentation':[{k:p.get(k) for k in
                    ('tid','first_leaf','second_leaf','cpu_between_contexts_ms')} for p in presenting]}
    return list(combined.values())


def inspect(rid):
    room = HERE.parents[4]/'maps/EntryMap/script/.log'/rid
    out = HERE.parents[2]/rid
    trace_dir = out/'P3真实目标短窗'
    trace = trace_dir/'p3.tracy'
    capture = read(trace_dir/'采集回执.json')
    owner = read(room/'performance/seat_processes.json')
    exits = read(room/'performance/seat_exits.json')
    seat = owner['seats']['3']
    assert capture['room'] == owner['run'] == exits['run'] == rid and capture['seat'] == 3
    assert capture['pid'] == seat['pid'] and capture['creation_filetime'] == seat['process_start_filetime']
    assert all(p['pid'] != capture['pid'] for s,p in owner['seats'].items() if s != '3')
    assert capture['success'] and trace.stat().st_size == capture['trace_bytes']
    assert capture['capture_exit'] == 0 and capture['sources_before'] == capture['sources_after']
    assert capture['sources_before']['maps/EntryMap/script/mifa_choice_view.lua'] == '6dd2871046a21c41d7866a249ecc23783c6ec01917ecc16e19a32d31b422d858'
    address,port = capture['requested_endpoint']
    assert address in ('127.0.0.1','::1') and [port,address] in capture['listeners_after_enable']
    assert [port,address] not in capture['prior_listeners']
    for row in capture['marks']:
        assert row['client'] == row['seat'] == '3' and row['run'] == rid and row['target'] == '5'
    trigger, = [r for r in capture['marks'] if r['stage']=='trigger']
    real_xp = trigger.get('source') in ('XP_TEAM','XP_ATTRACT')
    if real_xp:
        assert 0 <= int(trigger['remaining']) == int(trigger['required'])-int(trigger['xp']) <= 16
    else:
        assert trigger['source'] == 'earned_open'
    assert 'lua_mifa_target_tracy_seat@3' in read(room/'supervised_gameplay_launch.json')['gameplay_options']
    clean = all(s['code_after_job_cleanup']==s['code_before_job_cleanup']==0 for s in exits['seats'].values())
    frames = decode(room, out/'DXGI', early_exit=not clean)
    path = out/'实卡与原生帧.json'
    if not path.exists():
        save(path, study(room,frames,out/'DXGI'))
    native = read(path)
    assert native['run']==rid
    anchors, coverage = points(room,trace)
    fit = clockfit(anchors)
    fit['retained_marker_lanes'] = coverage
    save(trace_dir/'官方相对时钟至原生QPC.json',fit)
    catalogue = sources(trace)
    save(trace_dir/'官方调用源码清单.json',catalogue)
    saved = actual_target(room)
    m = next(w for w in native['all_menus'] if w['seat']=='3' and w['batch']=='r1.level5')
    assert saved['seats']['3']['pick'] == m['selected']
    mapped = card_source_coverage(room,trace,fit,m)
    markers = {r['action']:r['official_zone'] for r in mapped['records'] if r['official_zone']}
    functions={}
    for name,first,last in [('request','request_begin','request_end'),('build','mode_begin','mode_end')]:
        if first in markers and last in markers:
            left=markers[first]['export_start_ns']
            right=markers[last]['export_start_ns']+markers[last]['export_duration_ns']
            matching=[(a,d) for a,d in select(trace,name,'mifa_choice_view.lua') if a<=left and right<=a+d]
            if len(matching)==1:
                a,d=matching[0]
                functions[name]={'export_start_ns':a,'inclusive_ms':d/1e6}
    writes = None
    if 'mode_begin' in markers and 'mode_end' in markers:
        left,right = (markers[k]['export_start_ns'] for k in ('mode_begin','mode_end'))
        areas = {}
        for name,source in [('set_visible',r'y3\object\scene_object\ui.lua'),('set_ui_comp_visible','=[C]')]:
            areas[name] = [(a,d) for a,d in select(trace,name,source) if left<=a<=a+d<=right]
        lua,native_api = areas.values()
        assert len(lua)==len(native_api) and all(a<=b<=b+db<=a+da for (a,da),(b,db) in zip(lua,native_api))
        writes = dict(layers=areas,count=len(native_api),c_total_ms=sum(d for _,d in native_api)/1e6)
    selected = add_early_frames(room,native,frames,fit)
    p3_frames={key:row for key,row in selected.items() if row['seat']=='3'}
    lower,upper=fit['anchors'][0]['q']/1e9,fit['anchors'][-1]['q']/1e9
    calibrated={key:row for key,row in p3_frames.items() if lower<=row['start'] and row['end']<=upper}
    outside={key:{k:row[k] for k in ('seat','start','end','ms')} for key,row in p3_frames.items() if key not in calibrated}
    pids={v['pid']:s for s,v in owner['seats'].items()}
    streams,_,chains=present_streams(frames,pids,native['frequency_hz'])
    assert chains==native['chains']
    begin,end=m['own_range']
    inside=[r for r in streams['3'] if begin<=r[0]<=r[1]<=end]
    assert len(inside)==m['frames_inside_own']
    peak_id=None
    if inside:
        a,b,ms,tid_a,tid_b,_=max(inside,key=lambda r:r[2])
        assert abs(ms-m['own_max_ms'])<0.0001
        if lower<=a<=b<=upper:
            peak_id=f'3/{a:.7f}/{b:.7f}'
            calibrated.setdefault(peak_id,dict(seat='3',start=a,end=b,ms=ms,tid_start=tid_a,tid_end=tid_b,
                                               related_windows=[],confirmed_samples=[],included_early_phase='selectable'))
    overlap = zone_frame_report(trace,fit,calibrated)
    for key,result in overlap.items():
        assert key.startswith('3/')
        a,b=result['native_frame_qpc']
        result['native_same_seat_samples']=physical_samples(native,a,b,result['native_present_tids'][0])
        result['peer_presents']={s:sum(a<=p[1]<=b for p in stream) for s,stream in streams.items() if s!='3'}
    peak=overlap.get(peak_id)
    if peak and peak['native_ms']<150:
        del overlap[peak_id]
    save(trace_dir/'慢帧内同步调用与未覆盖区间.json',overlap)
    actual = {}
    for s,record in saved['seats'].items():
        claim=next(w for w in native['all_menus'] if w['seat']==s and w['batch']=='r1.level5')
        assert claim['selected']==record['pick']
        actual[s] = {k:claim[k] for k in ('cards','selected','own_range','own_max_ms','frames_inside_own')}
    report = dict(room=rid,measured_seat=3,actual_choices=actual,coverage=coverage,
                  process=dict(pid=seat['pid'],creation_filetime=seat['process_start_filetime'],address=address,port=port),
                  real_xp_trigger=real_xp,trigger=trigger,
                  trigger_before_visible_ms=(m['own_range'][0]-int(trigger['counter_ns'])/1e9)*1e3,
                  exact_markers=sum(bool(r['official_zone']) for r in mapped['records']),observed_markers=len(mapped['records']),
                  calibration_span_s=fit['span_s'],clock_band_ns=fit['conservative_width_ns'],
                  catalogue_locations=len(catalogue['rows']),call_count=sum(catalogue['calls'].values()),
                  handshake_before_visible_ms=(m['own_range'][0]-capture['protocol_confirmed_qpc'])*1e3,
                  saved_markers=mapped,measured_functions=functions,visibility_writes=writes,frames=overlap,peak_level5_frame=peak,
                  p3_slow_frames_outside_profile_clock=outside,clean_exits=clean)
    save(out/'P3真实五级及同席调用.json',report)
    print('P3',m['own_max_ms'],'ms; visibility writes',writes and writes['count'],
          'slow frames',[(k,v['uncovered_ms']) for k,v in overlap.items()],
          'all native exits zero',clean)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room')
    inspect(parser.parse_args().room)

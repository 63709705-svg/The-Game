"""Recompute four native menus and adjacent combat controls using seat-bound renderers."""
import argparse
import bisect
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'playtest_assets'))
from analyze_choice_frames import FIELDS, dxgi_frames, load_seat
from party_present_source import inputs
from summarize_present import percentile


SEATS = ('1', '2', '3', '4')
THRESHOLDS = (33.333333, 50, 100, 200, 250, 500)


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def table(path, headings, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(headings.split())
        writer.writerows(rows)


def read_game(path, run, seat, partial=False, stop_tick=None):
    menus, streams, _ = load_seat(path, run, seat)
    offers, applied, build = {}, {}, []
    contacts, attacks = Counter(), Counter()
    stages, outcome, other = {}, {}, defaultdict(list)
    pops=[]
    flags = {'movement': False, 'account': False, 'end': False}
    for line in path.open(encoding='utf-8-sig', errors='replace'):
        if ' event=' not in line or f'run={run}' not in line:
            continue
        event = line.partition(' event=')[2].split(' ', 1)[0]
        is_cast = event in ('CAST_COMMITTED','AREA_CAST','BEAM_LOCK') or event.endswith('_START') and ' spell=SP_' in line
        if event not in {'CHOICE_OFFER','CHOICE_APPLIED','NATURAL_MARK','NATURAL_POP','DAMAGE_APPLIED','NATURAL_INPUT','NATURAL_END','NATURAL_ACCOUNT','NATURAL_RESULT','NATURAL_BUILD'} and not is_cast:
            continue
        f = dict(FIELDS.findall(line))
        if f['client'] != seat:
            raise ValueError('wrong logfile')
        if stop_tick is not None and (int(f['round'])>1 or int(f['tick'])>stop_tick):
            continue
        if event in ('CHOICE_OFFER', 'CHOICE_APPLIED') and f['player'] == seat:
            target = offers if event == 'CHOICE_OFFER' else applied
            target[f['reward']] = f
            if event == 'CHOICE_APPLIED':
                build.append([int(f['tick']), f['option'], f.get('rank'), f.get('origin')])
        elif event == 'DAMAGE_APPLIED' and f.get('source') == seat and f.get('spell','').startswith('SP_'):
            contacts[f['spell']] += 1
        elif is_cast and f.get('source') == seat and f.get('spell','').startswith('SP_'):
            attacks[f['spell']+' '+event] += 1
        elif event == 'NATURAL_MARK':
            kind = f['source_event']
            if kind == 'TRAINING_PHASE' and f.get('phase') in ('battle','boss') and f['round'] == '1':
                stages[f['phase']] = int(f['counter_ns']) / 1e9
            if kind == 'TRAINING_LOCK':
                stages['end'] = int(f['counter_ns']) / 1e9
                outcome = {k: f[k] for k in ('ticks','kills','level','outcome','reason')}
            if kind == 'EXPEDITION_STAGE':
                stages['stage_'+f['stage']]=int(f['counter_ns'])/1e9
        elif event == 'NATURAL_POP':
            pops.append((int(f['counter_ns'])/1e9,{k:int(f[k]) for k in ('tick','mobs','living','level','shots','areas') if k in f}))
        elif event == 'NATURAL_INPUT' and f.get('movement') == 'independent':
            flags['movement'] = True
        elif event == 'NATURAL_ACCOUNT' and f.get('seat') == seat:
            flags['account'] = True
        elif event == 'NATURAL_END':
            flags['end'] = f['failures'] == '0' and f['owners'] == '4'
        elif event == 'NATURAL_INPUT' and 'pool' in f or event == 'NATURAL_RESULT' or event == 'NATURAL_BUILD' and f.get('seat') == seat:
            other[event].append({k:v for k,v in f.items() if k not in ('event','run','mode','counter_ns','client')})
    if 'battle' not in stages or not flags['movement'] or not partial and (not all(flags.values()) or 'end' not in stages):
        raise ValueError(f'incomplete game markers {seat}: {flags}, {stages}')
    choices = {}
    for tick, begin, end in menus:
        if stop_tick is not None and tick>stop_tick:
            continue
        token = None
        touches, visible = {}, {}
        for t, action, f in streams[tick]:
            if not begin <= t <= end:
                continue
            if action == 'rebuild_begin':
                token = f.get('token','').split('/')[-1]
            elif action == 'cards_visible' and token in offers:
                shown = [item.split(':')[0] for item in f['options'].split(',')]
                if shown != offers[token]['options'].split(','):
                    raise ValueError(f'visible option mismatch {seat} {token}')
                visible.setdefault(token, t)
            elif action == 'touch_begin' and token in visible:
                touches.setdefault(token, t)
            elif action == 'CHOICE_INPUT_SENT' and f.get('source') == seat:
                rid, batch = f['reward'], f['batch']
                picked = applied.get(rid, {})
                if rid not in visible or rid not in touches or picked.get('option') != f['option'] or picked.get('origin') != 'ui':
                    raise ValueError(f'unconfirmed native selection {seat} {rid}')
                # A chained reward may share a pause. Compare the first personal offer in each batch on every screen.
                choices.setdefault((tick,batch), {'visible': visible[rid], 'touch': touches[rid], 'sent':t,
                    'pause':(begin,end), 'option':f['option'], 'reward':rid, 'kind':offers[rid]['kind']})
    return {'pauses':menus, 'choices':choices, 'stages':stages, 'outcome':outcome, 'build':build, 'pops':pops,
            'contacts':contacts, 'cast_events':attacks, 'markers':other, 'flags':flags,
            'offered_spells':sorted({x for f in offers.values() for x in f['options'].split(',') if x.startswith('SP_')})}


def merged(ranges):
    result = []
    for a,b in sorted(ranges):
        if result and a <= result[-1][1]:
            result[-1] = (result[-1][0], max(b,result[-1][1]))
        elif b > a:
            result.append((a,b))
    return result


def complement(ranges, a, b):
    result = []
    for l,r in merged(ranges):
        if r <= a or l >= b:
            continue
        if l > a:
            result.append((a,l))
        a = max(a,r)
    if b > a:
        result.append((a,b))
    return result


class FrameStream:
    def __init__(self, frames):
        self.frames = sorted(frames)
        self.times = [t for t,_ in self.frames]

    def window(self, start, end, include_edges=False):
        left = bisect.bisect_right(self.times,start)
        right = bisect.bisect_right(self.times,end) + int(include_edges)
        for t,ms in self.frames[left:right]:
            a = t - ms/1000
            if ms > 0 and (a < end if include_edges else a >= start - 1e-8 and t <= end):
                yield t,ms


def population(stream, windows):
    windows = merged(windows)
    frames = [r for a,b in windows for r in stream.window(a,b)]
    values = sorted(ms for _,ms in frames)
    exposure = sum(b-a for a,b in windows)
    by_edge = {t:ms for a,b in windows for t,ms in stream.window(a,b,True)}
    cuts=(1000/60,1000/30,50,100,200,500)
    hist={}
    previous=0
    for cutoff in cuts:
        count=bisect.bisect_right(values,cutoff)
        hist[f'le_{cutoff:.3f}_ms']=count-previous
        previous=count
    hist['gt_500_ms']=len(values)-previous
    return dict(windows=len(windows), seconds=round(exposure,5), n=len(values), histogram=hist,
                coverage_pct=round(sum(values)/(10*exposure),4) if exposure else None,
                p50=percentile(values,.5) if values else None, p95=percentile(values,.95) if values else None,
                p99=percentile(values,.99) if values else None, max_ms=max(values,default=None),
                edge_max_ms=max(by_edge.values(), default=None),
                over={str(limit):sum(v>limit for v in values) for limit in THRESHOLDS},
                slow_frames_per_min=round(sum(v>50 for v in values)*60/exposure,3) if exposure else None)


def compare_sdk(source, hz, pids, primary, streams, windows):
    raw=defaultdict(list)
    path=source/'present.csv'
    if path.is_file():
        with path.open(encoding='utf-8-sig',newline='') as file:
            for row in csv.DictReader(file):
                seat=pids.get(int(row['ProcessId']))
                if seat and hex(int(row['SwapChainAddress'],16))==primary[seat]['swapchain']:
                    raw[seat].append((int(row['QpcTime'])/hz,float(row['MsBetweenPresents'])))
    result={}
    for seat in SEATS:
        sdk=FrameStream(raw[seat])
        native=streams[seat]
        by_period={}
        for tag in ('battle','common_visible','adjacent_control'):
            matched=agreement=total=0
            for a,b in windows[tag]:
                for t,ms in native.window(a,b):
                    total+=1
                    j=bisect.bisect_left(sdk.times,t)
                    peer=min(sdk.frames[max(0,j-1):j+1],default=None,key=lambda f:abs(f[0]-t))
                    if peer is not None and abs(peer[0]-t)<=.00001001:
                        matched+=1
                        agreement+=abs(peer[1]-ms)<=.01001
            by_period[tag]={'sdk':population(sdk,windows[tag]),'dxgi_intervals':total,
                            'sdk_qpc_matches_to_10us':matched,'also_same_interval_to_10us':agreement}
        result[seat]=by_period
    return result


def check_recovered_trace(room,hz,pids,primary,sdk,windows):
    from dxgi_events import qpc_events
    source=room/'performance'
    armed=read(source/'seat-present-armed.json')
    if armed['run'] != room.name or set(armed['pids']) != set(pids):
        raise ValueError('recovered trace has no four-seat arming receipt')
    pending={}
    calls=defaultdict(list)
    for qpc,pid,thread,kind,f in qpc_events(source/'seat-present.etl'):
        if pid not in pids:
            raise ValueError('unexpected recovered renderer')
        key=(pid,thread,kind if kind in (42,55) else kind-1)
        if kind in (42,55):
            if key in pending:
                raise ValueError('unpaired entries in recovered trace')
            pending[key]=(qpc,f['pIDXGISwapChain'],f['Flags'])
        elif key in pending:
            enter,chain,flags=pending.pop(key)
            seat=pids[pid]
            if chain==primary[seat]['swapchain'] and not (flags & 1) and int(f['Result'],0)==0:
                calls[seat].append(enter)
    results={}
    for s in SEATS:
        ordered=sorted(calls[s]); native=FrameStream([(t/hz,(t-p)*1000/hz) for p,t in zip(ordered,ordered[1:])])
        result={}
        for tag in ('battle','common_visible'):
            data=population(native,windows[tag]); matches=agree=0
            for a,b in windows[tag]:
                for t,ms in native.window(a,b):
                    j=bisect.bisect_left(sdk[s].times,t)
                    peer=min(sdk[s].frames[max(0,j-1):j+1],default=None,key=lambda f:abs(f[0]-t))
                    if peer is not None and abs(peer[0]-t)<=.00001001:
                        matches+=1
                        agree+=abs(peer[1]-ms)<=.01001
            result[tag]={'recovered_native':data,'sdk_qpc_matches_to_10us':matches,'also_same_interval_to_10us':agree}
        results[s]=result
    return {'room':room.name,'original_final_etw_receipt':False,'armed':armed,'unclosed_calls_at_end':len(pending),'seats':results}


def main(room, output, partial=False):
    output.mkdir(parents=True,exist_ok=True)
    source = room/'performance'
    proc = read(source/'seat_processes.json')
    if proc['run'] != room.name or set(proc['seats']) != set(SEATS):
        raise ValueError('four unique seats required')
    end_tick=None
    if partial:
        by_tick={}
        for s,e in proc['seats'].items():
            with (room/e['log']).open(encoding='utf-8-sig',errors='replace') as handle:
                samples=(dict(FIELDS.findall(line)) for line in handle if ' event=NATURAL_POP ' in line)
                by_tick[s]={int(f['tick']):int(f['counter_ns'])/1e9 for f in samples if f['run']==room.name and f['client']==s}
        end_tick=max(set.intersection(*(set(row) for row in by_tick.values())))
        end=min(row[end_tick] for row in by_tick.values())
        games={s:read_game(room/e['log'],room.name,s,True,end_tick) for s,e in proc['seats'].items()}
        for game in games.values():
            game['choices']={k:v for k,v in game['choices'].items() if v['pause'][1]<=end}
            game['pauses']=[p for p in game['pauses'] if p[2]<=end]
    else:
        games={s:read_game(room/e['log'],room.name,s) for s,e in proc['seats'].items()}
        end=min(g['stages']['end'] for g in games.values())
    bounds = (max(g['stages']['battle'] for g in games.values()),end)
    pids = {e['pid']:s for s,e in proc['seats'].items()}
    capture, official_path = inputs(source)
    hz = capture['clock_start']['frequency_hz']
    source_info={'method':'Microsoft-Windows-DXGI ETW successful non-TEST application entry intervals','selected_capture':capture['source']}
    sdk_prefix=partial and not (source/'seat-present.json').exists()
    if sdk_prefix:
        if set(capture.get('sampled_pids',[])) != set(pids):
            raise ValueError('interrupted room lacks valid four-seat SDK data')
        path=official_path
        source_info.update(method=capture['source'],frames_in_room=path.relative_to(room).as_posix(),
                           note='Interrupted room has no collector stop receipt; native ETL is preserved, SDK frames are used for the four-seat prefix.')
    elif (source/'present_source.json').exists():
        with tempfile.TemporaryDirectory(prefix='mifa_four_dxgi_recompute_') as tmp:
            temp=Path(tmp)
            calculated=dxgi_frames(room,temp,hz,pids)
            with calculated.open('rb') as local, official_path.open('rb') as canonical:
                actual=hashlib.file_digest(local,'sha256').hexdigest()
                if actual != hashlib.file_digest(canonical,'sha256').hexdigest():
                    raise ValueError('independent DXGI decode does not match archived frame input')
            dump(output/'dxgi_capture_quality.json',read(temp/'dxgi_capture_quality.json'))
        path=official_path
        source_info.update(independent_csv_sha256=actual,frames_in_room=official_path.relative_to(room).as_posix())
    else:
        path=dxgi_frames(room,output,hz,pids)
        source_info['frames_in_output']=path.name
    chains = defaultdict(lambda:defaultdict(list))
    with path.open(encoding='utf-8-sig') as file:
        for row in csv.DictReader(file):
            chains[pids[int(row['ProcessId'])]][hex(int(row['SwapChainAddress'],16))].append((int(row['QpcTime'])/hz, float(row['MsBetweenPresents'])))
    streams, primary = {}, {}
    for seat, by_chain in chains.items():
        counts = {c:sum(bounds[0]<=t<=bounds[1] for t,_ in rows) for c,rows in by_chain.items()}
        chain = max(counts,key=counts.get)
        streams[seat] = FrameStream(by_chain[chain])
        primary[seat] = {'pid':proc['seats'][seat]['pid'],'swapchain':chain,'counts_by_chain':counts}
    keys = sorted(set.union(*(set(g['choices']) for g in games.values())))
    pauses = [window[1:] for game in games.values() for window in game['pauses']]
    any_pauses = merged(pauses)
    pause_sets = {s:{tick:(a,b) for tick,a,b in games[s]['pauses']} for s in SEATS}
    ticks = set.intersection(*(set(p) for p in pause_sets.values()))
    common_pause = [(max(p[tick][0] for p in pause_sets.values()), min(p[tick][1] for p in pause_sets.values())) for tick in ticks]
    windows = {'battle':[bounds],'any_menu':any_pauses,'common_pause':common_pause,'common_visible':[],
               'adjacent_control':[],'non_menu':complement(any_pauses,*bounds)}
    by_batch, excluded, per_window = [], [], []
    controls_used = []
    for tick,batch in keys:
        selected = {s:g['choices'][(tick,batch)] for s,g in games.items() if (tick,batch) in g['choices']}
        if len(selected) != 4:
            excluded.append([tick,batch,'different participants',sorted(selected)])
            continue
        a,b = max(x['visible'] for x in selected.values()), min(x['touch'] for x in selected.values())
        if a >= b:
            excluded.append([tick,batch,'no overlap',sorted(selected)])
            continue
        windows['common_visible'].append((a,b))
        u,v = min(x['pause'][0] for x in selected.values()),max(x['pause'][1] for x in selected.values())
        span = b-a
        controls=[]
        for tag,l,r in [('before',u-.25-span,u-.25),('after',v+.25,v+.25+span)]:
            if l >= bounds[0] and r <= bounds[1] and not any(i<r and j>l for i,j in any_pauses+controls_used):
                controls.append((tag,l,r))
                controls_used.append((l,r))
        windows['adjacent_control'].extend((l,r) for _,l,r in controls)
        visible_span=max(x['visible'] for x in selected.values())-min(x['visible'] for x in selected.values())
        click_span=max(x['touch'] for x in selected.values())-min(x['touch'] for x in selected.values())
        by_batch.append({'tick':tick,'batch':batch,'common':[a,b],'duration_ms':round(span*1000,3),
                         'four_visible_spread_ms':round(visible_span*1000,3),'four_touch_spread_ms':round(click_span*1000,3),
                         'control':controls,'seats':selected})
        for label,l,r in [('common_visible',a,b)]+controls:
            for s in SEATS:
                stat = population(streams[s],[(l,r)])
                per_window.append([batch,tick,label,s,l,r,stat['seconds'],stat['n'],stat['coverage_pct'],stat['p95'],stat['max_ms'],stat['edge_max_ms'],stat['over']['50'],stat['over']['100']])
    if not by_batch:
        raise ValueError('no four interactive native menus overlap')
    windows = {tag:merged(values) for tag,values in windows.items()}
    windows['menu_outside_common_visible'] = merged(
        part for a,b in any_pauses for part in complement(windows['common_visible'],a,b))
    summary = {s:{tag:population(streams[s],values) for tag,values in windows.items()} for s in SEATS}
    all_long, worst = [], {}
    for s in SEATS:
        periods = {}
        for tag in ('battle','common_visible','common_pause','any_menu','non_menu','adjacent_control'):
            candidates = {t:ms for a,b in windows[tag] for t,ms in streams[s].window(a,b,tag not in ('battle','non_menu','adjacent_control'))}
            if not candidates:
                continue
            end,ms=max(candidates.items(),key=lambda pair:pair[1]); start=end-ms/1000
            peers={}
            for p in SEATS:
                if p == s: continue
                overlap=list(streams[p].window(start,end,True))
                count=bisect.bisect_right(streams[p].times,end)-bisect.bisect_right(streams[p].times,start)
                peers[p]={'submissions':count,'overlap_peak_ms':max((m for _,m in overlap),default=None)}
            prior=max((row for row in games[s]['pops'] if row[0]<=start),default=None)
            phase=max(((when,phase) for phase,when in games[s]['stages'].items() if when<=start),default=(None,None))[1]
            periods[tag]={'ms':ms,'qpc':[start,end],'relative_to_battle_s':round(end-bounds[0],4),'phase_at_start':phase,
                          'previous_population':dict(**prior[1],age_s=round(start-prior[0],4)) if prior else None,
                          'batches':[z['batch'] for z in by_batch if z['common'][0]<end and z['common'][1]>start],
                          'during_any_local_menu':any(a<end and b>start for a,b in any_pauses),'peers':peers}
        worst[s]=periods
        for t,ms in streams[s].window(*bounds):
            if ms<=50: continue
            a=t-ms/1000
            tags=[tag for tag,vals in windows.items() if tag!='battle' and any(l<t and r>a for l,r in vals)]
            all_long.append([s,a,t,round(t-bounds[0],5),ms,'|'.join(tags)])
    table(output/'批次与等长对照.csv','batch tick period seat start_qpc end_qpc seconds frames coverage_pct p95_ms max_ms edge_max_ms over50 over100',per_window)
    table(output/'全局超过50ms.csv','seat start_qpc end_qpc seconds_since_battle duration_ms overlapping_periods',all_long)
    frameview={} if sdk_prefix else compare_sdk(source,hz,pids,primary,streams,windows)
    if sdk_prefix and (source/'seat-present.etl').is_file() and (source/'seat-present-armed.json').is_file():
        dump(output/'原生刷盘交叉核对.json',check_recovered_trace(room,hz,pids,primary,streams,windows))
    result={'room':room.name,'scope':'four_seat_prefix_to_last_common_population' if partial else 'complete_natural_expedition',
            'last_common_population_tick_if_partial':end_tick,'hz':hz,'source':source_info,'frameview_comparison':frameview,'battle_qpc':bounds,'processes':primary,'batches':by_batch,'excluded':excluded,
            'pause_counts':{s:len(g['pauses']) for s,g in games.items()},'common_pause_ticks':len(ticks),
            'windows':windows,'seats':summary,'worst':worst,'game':{s:{k:v for k,v in g.items() if k not in ('choices','pauses','pops')} for s,g in games.items()}}
    dump(output/'四席复算.json',result)
    print(json.dumps({'run':room.name,'eligible_batches':len(by_batch),'excluded':len(excluded),'max_ms':{s:summary[s]['battle']['max_ms'] for s in SEATS}},ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--four-seat-prefix',action='store_true',help='Explicitly limit an interrupted room to the last population tick independently observed on all four seats.')
    args = parser.parse_args()
    main(args.room, args.output, args.four_seat_prefix)

"""Reconstruct 20 Hz living monsters, then join per-seat Present intervals to the game's QPC windows."""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import csv
import json
import math
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'playtest_assets'))
from party_present_source import inputs as frame_inputs


def quantile(ordered, q):
    pos = (len(ordered) - 1) * q
    i = int(pos)
    return round(ordered[i] + (ordered[math.ceil(pos)] - ordered[i]) * (pos-i), 3)


def describe(rows):
    values = sorted(row[2] for row in rows)
    result = dict(frames=len(values))
    if values:
        result.update(p95_ms=quantile(values, .95), p99_ms=quantile(values, .99), max_ms=values[-1],
                      over_33_333=sum(v > 33.333 for v in values), over_50=sum(v > 50 for v in values),
                      over_100=sum(v > 100 for v in values), measured_s=round(sum(values) / 1000, 5))
    return result


def read_seat(path, run, seat, common_ticks=None, incomplete=False):
    living_mobs, population, stages, objects, menus = set(), [], {}, [], []
    tick_end, tick_minimum, tick_maximum, death_events, card_open = {}, {}, {}, [], None
    mark_types = {'ENEMY_CREATED', 'UNIT_DIED', 'ACTOR_REMOVED', 'NATURAL_MARK', 'NATURAL_POP',
                  'PERF_OBJECTS', 'CHOICE_APPLIED'}
    spell_cards=[]
    end_verified = False
    with path.open(encoding='utf-8-sig', errors='replace') as stream:
        for line in stream:
            if ' event=NATURAL_END ' in line and f'run={run}' in line and 'failures=0' in line:
                end_verified = True
            m = re.search(r'\btick=(\d+) event=(\w+)', line)
            if not m or m[2] not in mark_types:
                continue
            e = dict(re.findall(r'\b(\w+)=([^\s]+)', line))
            if e['round'] != '1' or int(e['client']) != seat:
                continue
            assert e['run'] == run
            t, event = int(m[1]), m[2]
            if event == 'ENEMY_CREATED' and t < 9600:
                assert e['target'] not in living_mobs
                living_mobs.add(e['target'])
            elif event in ('UNIT_DIED','ACTOR_REMOVED') and e.get('team')=='enemy' and t < 9600:
                living_mobs.discard(e['target'])
            elif event == 'NATURAL_POP':
                assert int(e['mobs']) == len(living_mobs) or t >= 9600, (seat,t,e['mobs'],len(living_mobs))
                population.append(dict(tick=t, ns=int(e['counter_ns']), mobs=int(e['mobs']), online=int(e['online']),
                    living=int(e['living']), **{k:int(e[k]) for k in ('shots','hero_shots','enemy_shots','areas') if k in e}))
            elif event == 'PERF_OBJECTS':
                objects.append({k:int(e[k]) for k in ('first_tick','last_tick','samples','enemies','projectiles','particles',
                                'hero_shots','spit_shots','boss_shots','areas')} | dict(phase=e['phase']))
            elif event=='CHOICE_APPLIED' and int(e['player'])==seat and e['option'].startswith('SP_') and t<9600:
                spell_cards.append(dict(tick=t,batch=e['batch'],spell=e['option'],rank=e.get('rank')))
            elif event == 'NATURAL_MARK':
                source, ns=e['source_event'], int(e['counter_ns'])
                if source=='EXPEDITION_STAGE' and e['stage']=='4': stages['from']=ns
                if source=='BOSS_SPAWN': stages['to']=ns;stages['to_tick']=t
                if source=='TRAINING_LOCK' and 'to' not in stages:stages['to']=ns;stages['to_tick']=t
                if source=='CHOICE_WORLD':
                    if e['paused']=='1':
                        assert card_open is None
                        card_open=(ns,t)
                    else:
                        assert card_open is not None and t==card_open[1]
                        menus.append((card_open[0],ns,t))
                        card_open=None
                if source in ('GHOST_ENTER','RESCUE_COMPLETE','RESCUE_START'):
                    death_events.append((t,source))
            if 0 <= t < 9600:
                tick_end[t]=len(living_mobs)
                tick_minimum[t]=min(tick_minimum.get(t,len(living_mobs)),len(living_mobs))
                tick_maximum[t]=max(tick_maximum.get(t,len(living_mobs)),len(living_mobs))
    start_tick=7200
    if common_ticks:
        start_tick,end_tick=common_ticks
        timestamps={p['tick']:p['ns'] for p in population}
        stages={'from':timestamps[start_tick],'to':timestamps[end_tick],'to_tick':end_tick}
        if card_open and card_open[0]<stages['to']:
            menus.append((card_open[0],stages['to'],card_open[1]))
    elif not incomplete:
        assert end_verified and 'to' in stages and card_open is None
    elif 'to' not in stages:
        stages['to']=population[-1]['ns']
        stages['to_tick']=population[-1]['tick']
        if card_open and card_open[0]<stages['to']:
            menus.append((card_open[0],stages['to'],card_open[1]))
    if 'from' not in stages:
        return dict(reached=False,to_tick=stages['to_tick'])
    end_tick=stages['to_tick']
    assert start_tick<end_tick<=9600
    value=0
    for t in range(9600):
        value=tick_end.setdefault(t,value)
        tick_minimum.setdefault(t,value)
        tick_maximum.setdefault(t,value)
    pop = [p for p in population if start_tick <= p['tick'] < end_tick]
    assert [r['tick'] for r in pop]==list(range(start_tick,end_tick,20)), (len(pop),seat)
    return dict(reached=True,to_tick=end_tick,pop=pop,counts=[tick_end[t] for t in range(start_tick,end_tick)],
                minimum=[tick_minimum[t] for t in range(start_tick,end_tick)],
                maximum=[tick_maximum[t] for t in range(start_tick,end_tick)], objects=objects,
                start=stages['from'],end=stages['to'],menus=menus,life=death_events,spell_cards=spell_cards)


def overlaps(left,right,other):
    return [(a,b,t) for a,b,t in other if a<right and left<b]


def bounds(rows, names):
    return {name:max(r[name] for r in rows) for name in names if rows and name in rows[0]}


def analyze(room, destination, legacy=False, common_only=False, selected=None, dxgi_file=None, stats_only=False):
    perf=room/'performance'
    seatmap=json.loads((perf/'seat_processes.json').read_text('utf8'))
    cap,frame_path=frame_inputs(perf)
    assert seatmap['run']==room.name and set(seatmap['seats'])==set('1234')
    frequency=cap['clock_start']['frequency_hz']
    raw=defaultdict(lambda: defaultdict(list))
    source=cap.get('source','FrameView SDK')
    if dxgi_file:
        trace=json.loads((perf/'seat-present.json').read_text('utf8'))
        assert trace['run']==room.name and set(trace['pids'])=={s['pid'] for s in seatmap['seats'].values()}
        assert not trace['events_lost'] and not trace['log_buffers_lost']
        source='Microsoft-Windows-DXGI ETW successful non-TEST Present entry intervals'
        frame_path=dxgi_file
    with frame_path.open(encoding='utf-8-sig',newline='') as src:
        reader=csv.DictReader(src)
        if dxgi_file:assert 'PreviousPresentCallMs' in reader.fieldnames
        for f in reader:
            end=round(int(f['QpcTime']) * 1_000_000_000/frequency)
            ms=float(f['MsBetweenPresents'])
            if ms>0:raw[int(f['ProcessId'])][f['SwapChainAddress']].append((end-round(ms*1_000_000),end,ms))
    details, ticks, windows, long_frames, populations=[],[],[],[],[]
    synchronized_population={}
    result=dict(run=room.name,source=source,interval_file=Path(os.path.relpath(frame_path,perf)).as_posix(),
                clock='per-seat game QPC and main swap chain',
                quantiles='linear rank (n-1)*q', tick_interval=[7200,9600], seats={})
    common_ticks=None
    first=7200
    if common_only:
        observed=[]
        for owner in seatmap['seats'].values():
            with (room/owner['log']).open(encoding='utf-8-sig',errors='replace') as src:
                observed.append({int(m[1]) for line in src if (m:=re.search(r'round=1 .*?tick=(\d+) event=NATURAL_POP ',line))})
        shared=set.intersection(*observed)
        first,last=min(shared),max(shared)
        assert set(range(first,last+1,20))<=shared
        common_ticks=first,last
    result['selection']='shared population bounds of an incomplete room' if common_only else 'natural 6–8 minute field stage'
    seats=sorted(selected or range(1,5))
    result['included_renderer_seats']=seats
    for seat in seats:
        owner=seatmap['seats'][str(seat)]
        d=read_seat(room/owner['log'],room.name,seat,common_ticks,incomplete=bool(selected))
        if not d['reached']:
            result['tick_interval']=[];result['seats'][str(seat)]=dict(pid=owner['pid'],final_tick=d['to_tick'],late_reached=False)
            continue
        result['tick_interval']=[first,d['to_tick']]
        pop,counts=d['pop'],d['counts']
        peak=max(counts);high_threshold=math.ceil(peak*.9)
        if not legacy: assert 'shots' in pop[0] and d['objects']
        # Track the whole pause even if its open or close spans a population sample.
        late_menus=overlaps(d['start'],d['end'],d['menus'])
        pauses_s=sum((min(d['end'],b)-max(d['start'],a))/1e9 for a,b,_ in late_menus)
        by_phase=defaultdict(list)
        chain_rows=raw[owner['pid']]
        chain=max(chain_rows,key=lambda k:sum(d['start']<=b<=d['end'] for _,b,_ in chain_rows[k]))
        frames=sorted((f for f in chain_rows[chain] if d['start']<=f[0] and f[1]<=d['end']),key=lambda f:f[1])
        assert frames
        stamp=[p['ns'] for p in pop]
        w=[]
        for a,b in zip(pop,pop[1:]):
            t0,t1=a['tick'],b['tick']
            # Include the first endpoint and all intra-tick births/deaths of the *following* 20 ticks.
            minimum=min(a['mobs'],b['mobs'],*d['minimum'][t0-first+1:t1-first+1])
            both_alive=a['living']==4 and b['living']==4 and not any(t0<=t<=t1 and tag=='GHOST_ENTER' for t,tag in d['life'])
            item=dict(seat=seat,from_tick=t0,to_tick=t1,from_ns=a['ns'],to_ns=b['ns'],
                      from_mobs=a['mobs'],to_mobs=b['mobs'],minimum_mobs=minimum,four_alive=both_alive)
            w.append(item);windows.append(item)
        for left,right,ms in frames:
            intersect=overlaps(left,right,late_menus)
            relation='active'
            if intersect:
                relation='inside_choice' if any(a<=left and right<=b for a,b,_ in intersect) else 'crosses_choice_boundary'
            row=(left,right,ms)
            by_phase['all'].append(row);by_phase[relation].append(row)
            idx=bisect_right(stamp,left)-1
            window=w[idx] if 0<=idx<len(w) and right<=w[idx]['to_ns'] else None
            if relation=='active' and window and window['four_alive']:
                if window['from_mobs']==window['to_mobs']==peak: by_phase['peak_at_both_samples'].append(row)
                if window['minimum_mobs']>=high_threshold:by_phase['continuous_high'].append(row)
                if window['minimum_mobs']==peak:by_phase['continuous_peak'].append(row)
            if ms>50:
                long_frames.append(dict(seat=seat,from_ns=left,to_ns=right,ms=ms,choice_relation=relation,
                    choice_ticks='/'.join(str(t) for _,_,t in intersect),population_from_tick=window['from_tick'] if window else '',
                    population_to_tick=window['to_tick'] if window else '',four_alive=window['four_alive'] if window else '',
                    minimum_mobs=window['minimum_mobs'] if window else ''))
        late_objects=[o for o in d['objects'] if first<=o['first_tick']<=o['last_tick']<d['to_tick']
                      and o['phase'] in ('field','seal','choice')]
        if not legacy: assert late_objects
        fields=('enemies','projectiles','particles','hero_shots','spit_shots','boss_shots','areas')
        high_objects=[]
        for o in late_objects:
            tick0,tick1=o['first_tick'],o['last_tick']
            left=(tick0-first)//20
            right=math.ceil((tick1-first)/20)
            if (o['phase']!='choice' and right<len(pop) and
                pop[left]['living']==4 and pop[right]['living']==4 and
                not any(pop[left]['tick']<=t<=pop[right]['tick'] and tag=='GHOST_ENTER' for t,tag in d['life']) and
                min(d['minimum'][max(0,tick0-first-1):tick1-first+1])>=high_threshold):
                high_objects.append(o)
        load={}
        for name,group in [('active',[o for o in late_objects if o['phase']!='choice']),
                           ('choice',[o for o in late_objects if o['phase']=='choice']),('four_alive_high',high_objects)]:
            load[name]=dict(windows=len(group),samples=sum(o['samples'] for o in group),maxima=bounds(group,fields))
        high_keys={id(o) for o in high_objects}
        for o in late_objects: details.append(dict(seat=seat,four_alive_high=id(o) in high_keys,**o))
        for p in pop: populations.append(dict(seat=seat,**p))
        with (perf/f'P{seat}'/'process.csv').open(encoding='utf-8-sig',newline='') as src:
            proc=[f for f in csv.DictReader(src) if d['start']<=float(f['qpc_s'])*1e9<=d['end']]
        assert proc and all(int(p['pid'])==owner['pid'] for p in proc)
        observed=[p for p in proc if p.get('window_observed')=='1']
        process=dict(samples=len(proc),window_observations=len(observed),
            foreground=sum(p['foreground']=='1' for p in observed),minimized=sum(p['minimized']=='1' for p in observed),
            client_sizes=sorted({p['client_w']+'×'+p['client_h'] for p in observed}),
            working_set_peak_MiB=round(max(int(p['working_set_B']) for p in proc)/1048576,2),
            private_peak_MiB=round(max(int(p['private_B']) for p in proc)/1048576,2))
        if not ticks:
            ticks=[dict(tick=first+i,end_mobs=n,intra_tick_min=d['minimum'][i],
                        intra_tick_max=d['maximum'][i]) for i,n in enumerate(counts)]
        else:
            assert counts==[r['end_mobs'] for r in ticks] and d['minimum']==[r['intra_tick_min'] for r in ticks]
            assert d['maximum']==[r['intra_tick_max'] for r in ticks]
        synchronized_population[seat]=[{k:v for k,v in item.items() if k!='ns'} for item in pop]
        result['seats'][str(seat)]=dict(pid=owner['pid'],chain=chain,wall_s=round((d['end']-d['start'])/1e9,5),
            pause_s=round(pauses_s,5),menus=len(late_menus),menu_ticks=[t for _,_,t in late_menus],
            active_coverage_pct=round(100*sum(r[2] for r in by_phase['active'])/1000/
            ((d['end']-d['start'])/1e9-pauses_s),3),living_samples=dict(Counter(p['living'] for p in pop)),
            online_samples=dict(Counter(p['online'] for p in pop)),life_events=[e for e in d['life'] if first<=e[0]<d['to_tick']],
            mob_tick_mean=round(sum(counts)/len(counts),4),mob_tick_peak=peak,mob_tick_peak_count=counts.count(peak),
            mob_intra_tick_peak=max(d['maximum']),
            high_threshold=high_threshold,object_load=load,process_samples=process,field_spell_choices=d['spell_cards'],
            population_sample_peaks=bounds(pop,('mobs','shots','hero_shots','enemy_shots','areas')),
            frame_intervals={n:describe(by_phase[n]) for n in ('all','active','inside_choice','crosses_choice_boundary',
               'peak_at_both_samples','continuous_high','continuous_peak')})
    result['synchronous_population']=bool(synchronized_population) and all(
        rows==next(iter(synchronized_population.values())) for rows in synchronized_population.values())
    destination.mkdir(parents=True,exist_ok=True)
    for name,rows in [('逐拍存活普通怪.csv',ticks),('逐秒人口与弹体.csv',populations),('四活高怪量窗口.csv',windows),
                      ('长帧与开卡.csv',long_frames),('对象采样窗.csv',details)]:
        if stats_only or not rows: continue
        with (destination/name).open('w',encoding='utf-8-sig',newline='') as out:
            w=csv.DictWriter(out,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
    (destination/('四席共同在场复算.json' if common_only else '晚潮逐席复算.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n','utf8')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room',type=Path);parser.add_argument('out',type=Path)
    parser.add_argument('--legacy',action='store_true',help='Accept older logs without object instrumentation.')
    parser.add_argument('--common-field-only',action='store_true',help='Analyze incomplete room between first/last population samples shared by all four logs.')
    parser.add_argument('--remaining-seats',type=int,nargs='+',choices=range(1,5),
                        help='Analyze only the listed surviving renderers when the room failed before the four-seat receipt.')
    parser.add_argument('--dxgi-csv',type=Path,help='Independently decoded per-swapchain native DXGI intervals for this ETL trace.')
    parser.add_argument('--stats-only',action='store_true',help='Omit duplicate derived CSVs for a second frame source.')
    args=parser.parse_args()
    for seat,data in analyze(args.room,args.out,args.legacy,args.common_field_only,args.remaining_seats,args.dxgi_csv,args.stats_only)['seats'].items():
        if 'frame_intervals' in data:print(seat,data['frame_intervals']['active'],data['object_load']['active'])
        else:print(seat,data)

"""Join 13 slow P2 Present intervals to QPC markers, enclosed Lua records and same-load controls."""
import bisect
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re

BASE=Path(__file__).resolve().parents[1]
RUN='70ee6c7740a6492b9aaedf6b1500a98a'
ROOM=BASE/'四人原始房'/RUN
LATE=BASE/'四人晚潮'/RUN
DXGI=BASE/'四人选卡'/RUN/'复算/dxgi_frames.csv'
OUT=Path(__file__).resolve().parent/'P2晚潮逐峰'
STAMP=re.compile(r'^\[\d+-\d+ (\d+):(\d+):(\d+)\.(\d+)\]')
HEADER=re.compile(r'\btick=(\d+) event=(\w+)')
FIELDS=re.compile(r'\b(\w+)=([^\s]+)')
FEATURES={'ENEMY_CREATED','UNIT_DIED','ACTOR_REMOVED','ENEMY_TARGET','CAST_COMMITTED','CARDINAL_VOLLEY',
          'AREA_CAST','AREA_PULSE','AREA_END','BEAM_LOCK','BEAM_PULSE','ORBIT_START','VINE_START','VINE_ATTACK',
          'SPIT_FIRE','DAMAGE_APPLIED','XP_ORB_DROP','FEEDBACK_AUDIO','FEEDBACK_STOP','CHOICE_OPEN','CHOICE_CLOSE',
          'CHOICE_OFFER','CHOICE_APPLIED','EXPEDITION_CLOCK_VIEW','UNIT_ACTION'}
GAMEPLAY=FEATURES-{'FEEDBACK_AUDIO','FEEDBACK_STOP','EXPEDITION_CLOCK_VIEW'}


def read_json(path):
    return json.loads(path.read_text('utf-8-sig'))


def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as src:
        return list(csv.DictReader(src))


def quantile(values,q):
    values=sorted(values);pos=(len(values)-1)*q
    left=int(pos);fraction=pos-left
    return round(values[left]+fraction*(values[min(left+1,len(values)-1)]-values[left]),4)


def load_events(seat):
    events=[]
    for rownum,line in enumerate(next(ROOM.glob(f'lua_player0{seat}_*.log')).open(encoding='utf8'),1):
        m=HEADER.search(line)
        if not m or not 7150<=int(m[1])<=9620 or 'round=1 ' not in line:continue
        dt=STAMP.match(line)
        if not dt:continue
        fields=dict(FIELDS.findall(line));kind=m[2]
        stamp=((int(dt[1])*60+int(dt[2]))*60+int(dt[3]))*1000+int(dt[4])
        ns=int(fields['counter_ns']) if 'counter_ns' in fields else None
        events.append(dict(line=rownum,tick=int(m[1]),kind=kind,stamp=stamp,ns=ns,fields=fields))
    return events


class Timeline:
    def __init__(self,seat):
        self.events=events=load_events(seat)
        self.anchors=[(e['ns'],i) for i,e in enumerate(events) if e['ns'] is not None]
        self.times=[t for t,_ in self.anchors]
        assert all(a<=b for a,b in zip(self.times,self.times[1:]))
        self.nominal=[]
        for (a,i),(b,j) in zip(self.anchors,self.anchors[1:]):
            if i==self.anchors[0][1]:self.nominal.extend([a]*i)
            sa,sb=events[i]['stamp'],events[j]['stamp']
            assert sb>=sa
            for k in range(i,j):
                fraction=(events[k]['stamp']-sa)/(sb-sa) if sa!=sb else (k-i)/(j-i)
                self.nominal.append(round(a+(b-a)*min(1,max(0,fraction))))
        self.nominal.extend([self.times[-1]]*(len(events)-len(self.nominal)))
        assert self.nominal==sorted(self.nominal)
        self.object_rows=[(e['ns'],e) for e in events if e['kind']=='PERF_OBJECTS']
        self.object_end=[ns for ns,e in self.object_rows]
        self.pop=[(e['ns'],e) for e in events if e['kind']=='NATURAL_POP']
        self.pop_ns=[ns for ns,e in self.pop]
        self.ticks=[e['tick'] for e in events]
        assert self.ticks==sorted(self.ticks)

    def tick_rows(self,lo,hi):
        return self.events[bisect.bisect_left(self.ticks,lo):bisect.bisect_right(self.ticks,hi)]

    def nominal_counts(self,a,b):
        return Counter(e['kind'] for e in self.events[bisect.bisect_left(self.nominal,a):bisect.bisect_left(self.nominal,b)])

    def calibration(self):
        groups={}
        for ns,i in self.anchors:
            e=self.events[i]
            if 7200<=e['tick']<9600 and e['kind'] in ('NATURAL_POP','PERF_OBJECTS') and e['fields'].get('phase')!='choice':
                groups.setdefault(e['stamp'],[]).append(ns)
        ordered=sorted(groups)
        mid=[sum(groups[s])/len(groups[s]) for s in ordered]
        errors=[]
        for i in range(1,len(ordered)-1):
            a,s,b=ordered[i-1:i+2]
            if b-a>1500:continue
            estimate=mid[i-1]+(mid[i+1]-mid[i-1])*(s-a)/(b-a)
            errors.extend(abs(ns-estimate)/1e6 for ns in groups[s])
        return dict(held_out=len(errors),method='hold out a full printed timestamp group; distinct adjacent timestamps and up to 1500 ms between neighbors',
                    absolute_error_ms_p50=quantile(errors,.5),p95=quantile(errors,.95),p99=quantile(errors,.99),max=round(max(errors),4))

    def join(self,a,b):
        l=bisect.bisect_left(self.times,a);r=bisect.bisect_right(self.times,b)
        assert 0<l and r<len(self.times)
        left,li=self.anchors[l-1];right,ri=self.anchors[r]
        env=self.events[li+1:ri]
        local=self.events[bisect.bisect_left(self.nominal,a):bisect.bisect_left(self.nominal,b)]
        def counts(events):
            tally=Counter(e['kind'] for e in events if e['kind'] in FEATURES)
            for e in events:
                if e['kind'] in ('AREA_CAST','AREA_PULSE','CAST_COMMITTED','FEEDBACK_AUDIO'):
                    suffix=e['fields'].get('spell') if e['kind']!='FEEDBACK_AUDIO' else e['fields'].get('kind')
                    if suffix:tally[e['kind']+'/'+suffix]+=1
            return dict(sorted(tally.items()))
        previous=self.pop[bisect.bisect_right(self.pop_ns,a)-1][1]
        following=self.pop[bisect.bisect_left(self.pop_ns,b)][1]
        def snap(p):return {k:int(p['fields'][k]) for k in ('tick','mobs','shots','living','online','areas')}
        return dict(native_bracket_ticks=[self.events[li]['tick'],self.events[ri]['tick']],
            native_bracket_ns=[left,right],native_bracket_lines=[self.events[li]['line'],self.events[ri]['line']],
            native_bracket_ms=round((right-left)/1e6,4),before_pop=snap(previous),after_pop=snap(following),
            exact_qpc_events=[dict(event=self.events[i]['kind'],tick=self.events[i]['tick'],ns=t,
                **({k:int(self.events[i]['fields'][k]) for k in ('mobs','shots','hero_shots','enemy_shots','areas','living')}
                if self.events[i]['kind']=='NATURAL_POP' else {})) for t,i in self.anchors[l:r]],
            enclosing_counts=counts(env),nominal_counts=counts(local))


def intersections(a,b,intervals):
    return [i for i in intervals if i[0]<b and a<i[1]]


def main():
    timings={seat:Timeline(seat) for seat in range(1,5)}
    t=timings[2]
    cap=read_json(ROOM/'performance/frame_capture.json');hz=cap['clock_start']['frequency_hz']
    mapping=read_json(ROOM/'performance/seat_processes.json')['seats']
    verdict=read_json(LATE/'晚潮逐席复算.json');assert verdict['run']==RUN
    chains={(m['pid'],int(verdict['seats'][s]['chain'],16)):int(s) for s,m in mapping.items()}
    frames={s:[] for s in range(1,5)}
    for f in read_csv(DXGI):
        seat=chains.get((int(f['ProcessId']),int(f['SwapChainAddress'],16)))
        if not seat:continue
        ns=round(int(f['QpcTime'])*1e9/hz);dur=round(float(f['MsBetweenPresents'])*1e6)
        if t.times[0]-2e9<ns<t.times[-1]+2e9:frames[seat].append((ns-dur,ns,dur/1e6))
    targets=[(int(f['from_ns']),int(f['to_ns']),float(f['ms'])) for f in read_csv(LATE/'长帧与开卡.csv')
             if f['seat']=='2' and f['choice_relation']=='active']
    assert len(targets)==13 and all(p in frames[2] for p in targets)
    pauses=[]
    for event in t.events:
        fields=event['fields']
        if event['kind']=='NATURAL_MARK' and fields.get('source_event')=='CHOICE_WORLD':
            if fields['paused']=='1':opened=event['ns']
            else:pauses.append((opened,event['ns']))
    base=[r for r in frames[2] if t.events[t.anchors[0][1]]['ns']<=r[0]]
    assert all(not intersections(a,b,pauses) for a,b,_ in targets)
    ticks={int(f['tick']):f for f in read_csv(LATE/'逐拍存活普通怪.csv')}
    peaks=[]; selected=[]; comparison=[]; object_bins={}
    for pid,(a,b,ms) in enumerate(targets,1):
        join=t.join(a,b)
        j=bisect.bisect_left(t.object_end,b)
        left,right=t.object_end[j-1:j+1]
        assert left<=a and b<=right
        fields=t.object_rows[j][1]['fields']
        peak_counts={k:int(fields[k]) for k in ('first_tick','last_tick','samples','enemies','projectiles','particles','hero_shots','spit_shots','areas')}
        clients={}
        for s,timeline in timings.items():
            matching=[e for _,e in timeline.object_rows if (e['fields']['first_tick'],e['fields']['last_tick'],e['fields']['phase'])==
                      (fields['first_tick'],fields['last_tick'],fields['phase'])]
            assert len(matching)==1
            shared_rows=timeline.tick_rows(*join['native_bracket_ticks'])
            clients[s]=dict(particles=int(matching[0]['fields']['particles']),projectiles=int(matching[0]['fields']['projectiles']),
                enemies=int(matching[0]['fields']['enemies']),areas=int(matching[0]['fields']['areas']),
                audio=sum(e['kind']=='FEEDBACK_AUDIO' for e in shared_rows),audio_stops=sum(e['kind']=='FEEDBACK_STOP' for e in shared_rows))
        coarse=[int(v['intra_tick_min']) for n,v in ticks.items() if join['native_bracket_ticks'][0]<=n<=join['native_bracket_ticks'][1]]
        coarse_max=[int(v['intra_tick_max']) for n,v in ticks.items() if join['native_bracket_ticks'][0]<=n<=join['native_bracket_ticks'][1]]
        peers={}
        for s,rows in frames.items():
            over=intersections(a,b,rows);ends=[e for e in over if a<e[1]<=b]
            peers[s]=dict(presents=len(ends),max_overlapping_interval_ms=max(e[2] for e in over),end_qpc_ns=[e[1] for e in ends])
        full=[e for e in base if left<=e[0] and e[1]<=right and not intersections(e[0],e[1],pauses)]
        object_bins[str(right)]=dict(bounds_ns=[left,right],peaks=peak_counts,frame_count=len(full),under_or_equal_33_333=sum(e[2]<=33.333 for e in full),
                                    over_50=sum(e[2]>50 for e in full),median_ms=quantile([v[2] for v in full],.5))
        row=dict(n=pid,left_ns=a,right_ns=b,ms=ms,object_bin_end_ns=right,object_window=peak_counts,
                 possible_monster_range=[min(coarse),max(coarse_max)],p2=join,peers=peers,shared_tick_envelope_by_seat=clients,
                 local_audio={s:timings[s].join(a,b)['nominal_counts'].get('FEEDBACK_AUDIO',0) for s in (1,2,3,4)})
        peaks.append(row)
        for sign in [-1,1]:
            for distance in range(150,1501,25):
                left_sample=a+sign*distance*1_000_000;right_sample=b+sign*distance*1_000_000
                if (left_sample<left or right_sample>right or intersections(left_sample,right_sample,targets)
                    or intersections(left_sample,right_sample,pauses) or intersections(left_sample,right_sample,selected)):continue
                selected.append((left_sample,right_sample))
                c=t.join(left_sample,right_sample)
                comparison.append(dict(peak=pid,left_ns=left_sample,right_ns=right_sample,matched_duration_ms=ms,
                    signed_offset_ms=sign*distance,object_bin_end_ns=right,join=c))
                break
    assert not any(intersections(a,b,selected[:i]+selected[i+1:]) for i,(a,b) in enumerate(selected))
    def canonical(s):
        # Ignore per-renderer native handles and local receipt timestamps.
        fields=('key','group','id','target','actor','source','spell','kind','amount','batch','option')
        return [(e['tick'],e['kind'],tuple(e['fields'].get(k) for k in fields))
                for e in timings[s].tick_rows(7200,9599) if e['kind'] in GAMEPLAY]
    canonical_p2=canonical(2)
    start=next(e['ns'] for e in t.events if e['kind']=='NATURAL_MARK' and e['fields'].get('stage')=='4')
    end=next(e['ns'] for e in t.events if e['kind']=='NATURAL_MARK' and e['fields'].get('source_event')=='BOSS_SPAWN')
    active=[(a,b,ms) for a,b,ms in frames[2] if start<=a and b<=end and not intersections(a,b,pauses)]
    assert len(active)==verdict['seats']['2']['frame_intervals']['active']['frames']
    active_ends=[b for _,b,_ in active]
    exposures={}
    for tag in ('NATURAL_POP','PERF_OBJECTS'):
        refs=[]
        for ns,i in t.anchors:
            if not start<=ns<end or t.events[i]['kind']!=tag:continue
            idx=bisect.bisect_left(active_ends,ns)
            if idx<len(active) and active[idx][0]<ns<=active[idx][1]:refs.append((i,idx))
        frame_ids={idx for _,idx in refs}
        exposures[tag]=dict(receipts_in_complete_active_intervals=len(refs),unique_intervals=len(frame_ids),
            over50=sum(active[idx][2]>50 for idx in frame_ids),at_most33_333=sum(active[idx][2]<=33.333 for idx in frame_ids))
    all_objects=[e for _,e in t.object_rows if e['fields']['phase'] in ('field','seal') and
                 7200<=int(e['fields']['first_tick'])<=int(e['fields']['last_tick'])<9600 and int(e['fields']['samples'])>=10]
    vector=('enemies','projectiles','particles','areas')
    for key,bin_ in object_bins.items():
        bin_['other_windows_matching_or_exceeding_every_reported_max']=[int(e['fields']['first_tick']) for e in all_objects if
            str(e['ns']) not in object_bins and all(int(e['fields'][k])>=bin_['peaks'][k] for k in vector)]
    sensitivity={}
    for delta in (-45,-28,0,28,45):
        shift=int(delta*1e6);counts={}
        for label,windows in [('slow',[(a,b) for a,b,_ in targets]),('control',selected)]:
            observations=[t.nominal_counts(a+shift,b+shift) for a,b in windows]
            counts[label]={k:sum(x[k]>0 for x in observations) for k in sorted(FEATURES)}
        sensitivity[str(delta)]=counts
    result=dict(run=RUN,dxgi=DXGI.relative_to(BASE).as_posix(),controls_policy='One before/after when available; same duration, same P2 PERF_OBJECTS QPC bin, no menu, no overlap with any long frame or another control; nearest 150/175/... ms offset.',
                gameplay_projection=dict(used_categories=sorted(GAMEPLAY),count=len(canonical_p2),matches_p2={s:canonical(s)==canonical_p2 for s in timings}),
                receipt_exposures=exposures,nominal_clock_shift_sensitivity=sensitivity,
                calibrations={s:tbl.calibration() for s,tbl in timings.items()},peaks=peaks,controls=comparison,object_bins=object_bins)
    result['source_sha256']={p.relative_to(BASE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in
       [DXGI,LATE/'晚潮逐席复算.json',LATE/'逐拍存活普通怪.csv',LATE/'长帧与开卡.csv',ROOM/'performance/frame_capture.json',
        ROOM/'performance/seat_processes.json',*sorted(ROOM.glob('lua_player*.log'))]}
    OUT.mkdir(exist_ok=True)
    (OUT/'逐峰与对照.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n','utf8')
    with (OUT/'十三个长帧.csv').open('w',encoding='utf-8-sig',newline='') as file:
        w=csv.writer(file);w.writerow(['peak','start_qpc_ns','end_qpc_ns','ms','earliest_possible_tick','latest_possible_tick',
         'exact_native_qpc','mob_range','sample_window_max_mobs','sample_window_max_shots','sample_window_max_particles',
         'p1_present_count','p3_present_count','p4_present_count','p1_overlapping_max_ms','p3_overlapping_max_ms','p4_overlapping_max_ms'])
        for p in peaks:
            k=p['object_window'];peers=p['peers']
            w.writerow([p['n'],p['left_ns'],p['right_ns'],p['ms'],*p['p2']['native_bracket_ticks'],
                '/'.join(e['event']+'@'+str(e['tick']) for e in p['p2']['exact_qpc_events']),'-'.join(map(str,p['possible_monster_range'])),
                k['enemies'],k['projectiles'],k['particles'],*[peers[s]['presents'] for s in (1,3,4)],*[peers[s]['max_overlapping_interval_ms'] for s in (1,3,4)]])
    print(len(peaks),'long frames;',len(comparison),'equal-duration controls;',len(object_bins),'distinct load bins')


if __name__=='__main__':
    main()

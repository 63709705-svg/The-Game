"""List actual native sound-to-input presentation coverage for the midgame crossover."""
import argparse
import csv
import json
import math
import re
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path

FIELD = re.compile(r'\b(\w+)=([^\s]+)')

def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))

def marks(path, run, seat):
    requests, touches = {}, {}
    touch = None
    for line in path.open(encoding='utf-8-sig', errors='replace'):
        if ' event=NATURAL_CHOICE_AUDIO ' in line:
            row = dict(FIELD.findall(line))
            assert row['run']==run and row['seat']==row['client']==seat and row['sound']=='134299899'
            token = row['token']
            r=requests.setdefault(token, dict(seat=seat, seq=int(row['sequence']), tick=int(row['tick']),
                                              arm=row['arm'], token=token))
            stage = row['stage']
            assert stage not in r and r['arm']==row['arm']
            r[stage]=int(row['counter_ns'])/1e9
            if stage=='eligible':
                for key in ('online','living','mobs'):
                    r[key]=int(row[key]) if key in row else None
                r['click_deadline']=int(row['click_after_ns'])/1e9 if 'click_after_ns' in row else None
            elif stage=='native_end':
                r['native_success']=row['native']=='1' and row['path']=='2d'
        elif ' event=NATURAL_CARD_TRACE ' in line:
            row = dict(FIELD.findall(line))
            assert row['run']==run and row['client']==seat
            if row['action']=='touch_begin':
                touch=int(row['counter_ns'])/1e9
            elif row['action']=='request_begin' and touch is not None:
                touches[row['token']]=touch
            elif row['action']=='touch_end':
                touch=None
    for token,req in requests.items():
        assert 'eligible' in req
        req['click']=touches.get(token)
    return sorted(requests.values(),key=lambda r:r['seq'])

def summarize(room, source_dir, out):
    summary=json.loads((source_dir/'choice_frames.json').read_text(encoding='utf-8'))
    assert room.name==summary['run']
    perf=room/'performance'
    mapping=json.loads((perf/'seat_processes.json').read_text(encoding='utf-8'))
    assert mapping['run']==room.name and mapping['players']==4
    freq=json.loads((perf/'frame_capture.json').read_text(encoding='utf-8'))['clock_start']['frequency_hz']
    seat_id={(v['pid'],int(v['swapchain'],16)):k for k,v in summary['seats'].items()}
    frames=defaultdict(list)
    raw=source_dir/'dxgi_frames.csv' if summary['source']=='dxgi' else perf/'present.csv'
    for r in read_csv(raw):
        seat=seat_id.get((int(r['ProcessId']),int(r['SwapChainAddress'],16)))
        ms=float(r['MsBetweenPresents'])
        if seat is not None and ms>0:
            end=int(r['QpcTime'])/freq
            frames[seat].append((end-ms/1000,end,ms))
    menus=defaultdict(list)
    for w in read_csv(source_dir/'choice_windows.csv'):
        menus[w['seat']].append(w)
    out.mkdir(exist_ok=True,parents=True)
    rows=[]; per_arm={}; long=[]
    for seat,owner in mapping['seats'].items():
        req=marks(room/owner['log'],room.name,seat)
        intervals=sorted(frames[seat])
        starts=[a for a,_,_ in intervals]
        for arm in ('normal','delayed'):
            selected=[r for r in req if r['arm']==arm]
            ms_all=[]; covered=wall=0.; eligible_input=0;exposure={t:0 for t in (130,250,500,750)}
            for r in selected:
                start=r['eligible']
                w=next(w for w in menus[seat] if int(w['tick'])==r['tick'] and float(w['open_qpc'])<=start<=float(w['close_qpc']))
                close=float(w['close_qpc'])
                # A missing click censors actual post-sound exposure, even if the world later resumed.
                click=r['click']
                stop=min(close,click) if click is not None else close
                native=r.get('native_begin')
                ms=(1000*(stop-native) if native is not None and click is not None else None)
                r['actual_post_native_ms']=round(ms,3) if ms is not None else None
                r['open_to_input_ms']=round((click-float(w['open_qpc']))*1000,3) if click is not None else None
                r['intent_to_native_ms']=round((native-start)*1000,3) if native is not None else None
                r['initial_wait_met']=click is not None and r['click_deadline'] is not None and click>=r['click_deadline']
                eligible_input+=bool(r['initial_wait_met'])
                for t in exposure:exposure[t]+=bool(r.get('native_success') and ms is not None and ms>=t)
                if stop<=start:raise ValueError('open/close reversed')
                first=max(0,bisect_left(starts,start)-1)
                last=bisect_left(starts,stop)
                prior_stop=start;observed=0.;within=[]
                for a,b,duration in intervals[first:last]:
                    if b<=start:continue
                    observed+=max(0.,min(b,stop)-max(prior_stop,start,a))
                    prior_stop=max(prior_stop,min(b,stop))
                    if a<start:continue
                    within.append(duration)
                    if duration>250:
                        long.append(dict(seat=seat,token=r['token'],arm=arm,tick=r['tick'],ms=duration,
                            frame_start_qpc=a,frame_end_qpc=b,from_world_open_ms=round((a-float(w['open_qpc']))*1000,3),
                            from_intent_ms=round((a-start)*1000,3),from_native_play_ms=round((a-native)*1000,3) if native else None,
                            ends_after_click=click is not None and b>click))
                ms_all.extend(within)
                wall+=stop-start;covered+=observed
                r['edge_coverage_pct']=round(100*observed/(stop-start),3)
                r['frames_by_onset']=len(within)
                r['max_ms_by_onset']=max(within,default=None)
                rows.append(r)
            ms_all.sort()
            per_arm[seat+'_'+arm]=dict(offers=len(selected), actual_native_success=sum(bool(r.get('native_success')) for r in selected),
                native_inputs=sum(r['click'] is not None for r in selected), click_deadlines_met=eligible_input,
                actual_post_native_windows=exposure, wall_s=round(wall,5), edge_coverage_pct=round(100*covered/wall,4) if wall else None,
                frame_onsets=len(ms_all), p95_ms=ms_all[math.ceil(.95*len(ms_all))-1] if ms_all else None,
                max_ms=max(ms_all,default=None), over_ms={k:sum(v>k for v in ms_all) for k in (50,100,250,1000)})
    result=dict(run=room.name,source=summary['source'],seats_and_arms=per_arm,over250_by_onset=long,
        measurement='From audio intent to first native button press or world close; frames counted by onset. Missing input censors actual post-sound exposure.')
    (out/'light_audio_results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    keys=['seat','arm','seq','tick','token','online','living','mobs','eligible','click_deadline','native_begin','native_end','native_success',
          'canceled_before_native','click','initial_wait_met','open_to_input_ms','actual_post_native_ms','intent_to_native_ms','edge_coverage_pct',
          'frames_by_onset','max_ms_by_onset']
    with (out/'light_audio_offers.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=keys);writer.writeheader();writer.writerows(rows)
    print(f'{room.name} / {summary["source"]} / {len(rows)} observations / {len(long)} starts >250ms')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('room','source_dir','out'):parser.add_argument(key,type=Path)
    args=parser.parse_args()
    summarize(args.room,args.source_dir,args.out)

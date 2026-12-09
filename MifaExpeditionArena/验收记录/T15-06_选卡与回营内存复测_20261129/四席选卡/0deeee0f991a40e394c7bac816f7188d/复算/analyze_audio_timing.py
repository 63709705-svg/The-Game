"""Describe actual cue-onset, audio-window exposure and frame onset for the native crossover."""
import argparse
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
import csv
import json
from pathlib import Path
import re
import statistics
fields=re.compile(r'\b(\w+)=([^\s]+)')
def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def read_log(path,run,seat):
    requests={}
    touches={}
    pending_touch=None
    for line in path.open(encoding='utf-8-sig',errors='replace'):
        if ' event=NATURAL_CHOICE_AUDIO ' in line:
            r=dict(fields.findall(line))
            assert r['run']==run and r['seat']==seat and r['client']==seat and r['sound']=='134299899'
            token=r['token'];stage=r['stage'];t=int(r['counter_ns'])/1e9
            obj=requests.setdefault(token,{'tick':r['tick'],'sequence':int(r['sequence']),'seat':seat,'arm':r['arm'],'token':token})
            assert stage not in obj and obj['arm']==r['arm']
            obj[stage]=t
            if stage=='native_end':obj['success']=r['native']=='1' and r['path']=='2d'
        elif ' event=NATURAL_CARD_TRACE ' in line:
            r=dict(fields.findall(line))
            if r['run']!=run or r['client']!=seat:raise ValueError('foreign input marker')
            t=int(r['counter_ns'])/1e9
            if r['action']=='touch_begin':pending_touch=t
            elif r['action']=='request_begin':
                if pending_touch is not None:touches[r['token']]=pending_touch
            elif r['action']=='touch_end':pending_touch=None
    for obj in requests.values():
        obj['native_click']=touches.get(obj['token'])
        assert ('native_end' in obj)==('native_begin' in obj)
        assert 'eligible' in obj
    return sorted(requests.values(),key=lambda r:r['sequence'])
def frame_offset(a,r):
    n=r.get('native_begin')
    if n is None:return 'before_any_native_call',None
    if a<n:return 'starts_before_native_call',round(1000*(a-n),3)
    return 'starts_after_native_call',round(1000*(a-n),3)
def compare(room,analysis,out):
    perf=room/'performance'
    m=json.loads((perf/'seat_processes.json').read_text(encoding='utf-8'))
    s=json.loads((analysis/'choice_frames.json').read_text(encoding='utf-8'))
    hz=json.loads((perf/'frame_capture.json').read_text(encoding='utf-8'))['clock_start']['frequency_hz']
    assert m['run']==s['run']==room.name and s['source'] in ('frameview','dxgi') and m['players']==4
    menus={seat:[] for seat in m['seats']}
    for w in read(analysis/'choice_windows.csv'):menus[w['seat']].append(w)
    lookup={(v['pid'],int(v['swapchain'],16)):seat for seat,v in s['seats'].items()}
    frames=defaultdict(list)
    for r in read(analysis/'dxgi_frames.csv' if s['source']=='dxgi' else perf/'present.csv'):
        seat=lookup.get((int(r['ProcessId']),int(r['SwapChainAddress'],16)))
        ms=float(r['MsBetweenPresents'])
        if seat and ms>0:
            end=int(r['QpcTime'])/hz
            frames[seat].append((end-ms/1000,end,ms))
    out.mkdir(exist_ok=True,parents=True)
    all_requests=[];longs=[];fixed=[]
    for seat,owner in m['seats'].items():
        req=read_log(room/owner['log'],room.name,seat)
        if not req:raise ValueError('No audio-timing protocol markers for seat '+seat)
        for i,r in enumerate(req):
            eligible=r['eligible'];n=r.get('native_begin')
            window=next((w for w in menus[seat] if w['tick']==r['tick'] and float(w['open_qpc'])<=eligible<=float(w['close_qpc'])),None)
            if not window:raise ValueError('Cue did not belong to an open natural choice')
            close=float(window['close_qpc'])
            left=float(window['open_qpc'])
            observation_end=min(close,r.get('native_click') or close,req[i+1]['eligible'] if i+1<len(req) else close)
            r['open_qpc']=left;r['close_qpc']=close
            r['native_delay_ms']=round(1000*(n-eligible),3) if n is not None else None
            r['available_post_native_ms']=round(1000*max(0,observation_end-n),3) if n is not None else None
            r['has_130ms_before_click']=n is not None and observation_end-n>=.130
            r['edge_frame_coverage_pct']=float(window['edge_coverage_pct'])
            r['options']=window['offers']
            # Attribute by starting QPC. Include a straddling end explicitly instead of losing the onset.
            candidates=[(a,b,ms) for a,b,ms in frames[seat] if eligible<=a<observation_end]
            r['observed_starts_before_input']=len(candidates)
            r['max_frame_with_onset_before_input_ms']=max((ms for a,b,ms in candidates),default=None)
            for a,b,ms in candidates:
                if ms<=250:continue
                group,dt=frame_offset(a,r)
                longs.append(dict(seat=seat,sequence=r['sequence'],tick=r['tick'],token=r['token'],arm=r['arm'],
                    frame_start_qpc=a,frame_end_qpc=b,ms=ms,from_world_open_ms=round((a-left)*1000,3),
                    from_eligible_ms=round((a-eligible)*1000,3),from_native_play_ms=dt,relation=group,
                    ends_after_click=bool(r['native_click'] and b>r['native_click']),ends_after_world_close=b>close))
            for reference,ref in [('open_intent',eligible),('actual_native',n)]:
                if ref is None:continue
                upper=min(ref+.130,observation_end)
                if upper<=ref:continue
                seconds=upper-ref
                envelope=[(a,b,ms) for a,b,ms in frames[seat] if a<upper and b>ref]
                envelope.sort()
                stop=ref;covered=0.
                for a,b,ms in envelope:
                    covered+=max(0.,min(b,upper)-max(stop,a,ref))
                    stop=max(stop,min(b,upper))
                onset=[ms for a,b,ms in envelope if ref<=a<upper]
                fixed.append(dict(seat=seat,arm=r['arm'],sequence=r['sequence'],tick=r['tick'],reference=reference,
                                  from_qpc=ref,to_qpc=upper,exposure_s=seconds,full_130ms=seconds>=.129999,
                                  covered_s=covered,edge_coverage_pct=round(100*covered/seconds,4),
                                  frame_onsets=len(onset),max_ms_by_onset=max(onset,default=None),
                                  over50_by_onset=sum(ms>50 for ms in onset),over100_by_onset=sum(ms>100 for ms in onset),
                                  over250_by_onset=sum(ms>250 for ms in onset),over1000_by_onset=sum(ms>1000 for ms in onset)))
            all_requests.append(r)
    assigned={(r['seat'],r['frame_end_qpc']) for r in longs}
    other=[]
    for seat, windows in menus.items():
        for a,b,ms in frames[seat]:
            if ms<=250 or (seat,b) in assigned:continue
            w=next((m for m in windows if a<float(m['close_qpc']) and b>float(m['open_qpc'])),None)
            if w:
                other.append(dict(seat=seat,tick=w['tick'],frame_start_qpc=a,frame_end_qpc=b,ms=ms,
                                  starts_before_pause=a<float(w['open_qpc']),ends_after_pause=b>float(w['close_qpc'])))
    filename=out/'audio_timing_by_reward.csv'
    with filename.open('w',encoding='utf-8-sig',newline='') as f:
        keys=['seat','sequence','tick','token','arm','eligible','native_begin','native_end','success','canceled_before_native',
              'native_click','open_qpc','close_qpc','native_delay_ms','available_post_native_ms','has_130ms_before_click',
              'edge_frame_coverage_pct','options','observed_starts_before_input','max_frame_with_onset_before_input_ms']
        w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(all_requests)
    with (out/'audio_130ms_exposure.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(fixed[0]));w.writeheader();w.writerows(fixed)
    summary={}
    for seat in m['seats']:
        summary[seat]={}
        for arm in ('normal','delayed'):
            sample=[r for r in all_requests if r['seat']==seat and r['arm']==arm]
            delays=[r['native_delay_ms'] for r in sample if r['native_delay_ms'] is not None]
            summary[seat][arm]=dict(offers=len(sample),native_success=sum(bool(r.get('success')) for r in sample),
                windows_with_130ms_after_play=sum(bool(r['has_130ms_before_click']) for r in sample),
                actual_delay_ms_range=[min(delays),max(delays)] if delays else None,
                over250=sum(r['seat']==seat and r['arm']==arm for r in longs))
            for ref in ('open_intent','actual_native'):
                rows=[r for r in fixed if r['arm']==arm and r['seat']==seat and r['reference']==ref]
                total=sum(r['exposure_s'] for r in rows)
                summary[seat][arm][ref+'_130ms']=dict(windows=len(rows),fully_before_input=sum(r['full_130ms'] for r in rows),
                    seconds=round(total,5),edge_coverage_pct=round(100*sum(r['covered_s'] for r in rows)/total,3) if total else None,
                    max_ms_by_onset=max((r['max_ms_by_onset'] for r in rows if r['max_ms_by_onset'] is not None),default=None),
                    over250_by_onset=sum(r['over250_by_onset'] for r in rows),over1000_by_onset=sum(r['over1000_by_onset'] for r in rows))
    (out/'audio_timing_results.json').write_text(json.dumps({'run':room.name,'source':s['source'],'seats':summary,'long_frames':longs,'other_menu_long_frames':other},indent=2,ensure_ascii=False),encoding='utf-8')
    print(room.name,'rewards',len(all_requests),'observed long frame onsets',len(longs))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('room','analysis','out'):p.add_argument(key,type=Path)
    a=p.parse_args();compare(a.room,a.analysis,a.out)

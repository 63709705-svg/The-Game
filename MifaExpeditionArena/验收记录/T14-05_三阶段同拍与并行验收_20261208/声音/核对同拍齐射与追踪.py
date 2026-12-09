"""Separate two simultaneously expected source identities in their original four-player process mixes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import wave
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from 同拍四席回录 import STAGE2
sys.path.insert(0,str(STAGE2))
from 核对二阶段追踪 import archive,check,reference_windows,decode_stereo,stereo_refs,scores,FFMPEG,PRIORITY,match

KINDS=('barrage','tracking')
KEYS={'barrage':'134299890','tracking':'134299891'}


def events(folder):
    by_seat={str(i):[] for i in range(1,5)}
    for line in (folder/'录音事件.jsonl').read_text(encoding='utf8').splitlines():
        r=json.loads(line)
        by_seat[str(r['seat'])].append(dict(re.findall(r'(\w+)=([^\s]+)',r['line'])))
    out={}
    for seat,rows in by_seat.items():
        warnings=[e for e in rows if e['event']=='BOSS_WARN' and e['stage']=='3']
        tracking=next(e for e in warnings if e['kind']=='tracking' and any(
            v['round']==e['round'] and v['group']==e['group'] and v['kind']=='barrage' and v['tick']==e['tick']
            for v in warnings))
        group=tracking['group']
        rd=tracking['round']
        token='r'+rd+'.boss.'+group
        value={'group':group,'round':rd,'tick':tracking['tick'],'target':tracking['target'],'token':token,'kinds':{}}
        for endpoint in KINDS:
            selected=[e for e in warnings if e['round']==rd and e['group']==group and e['kind']==endpoint]
            assert len(selected)==(5 if endpoint=='barrage' else 1)
            assert all(e['tick']==tracking['tick'] and e['target']==tracking['target'] for e in selected)
            keys={e['key'] for e in selected}
            fires=[e for e in rows if e['event']=='BOSS_FIRE' and e.get('key') in keys]
            cq=[e for e in rows if e.get('source_event')=='FEEDBACK_AUDIO' and e.get('kind')==endpoint and e.get('token')==token]
            cue=[e for e in rows if e['event']=='BOSS_ATTACK_CUE' and e['kind']==endpoint and e['round']==rd and e['group']==group]
            stops=[e for e in rows if e.get('source_event')=='FEEDBACK_STOP' and e.get('kind')==endpoint and e.get('token')==token]
            assert len(cq)==len(cue)==1 and cq[0]['sound']==cue[0]['sound']==KEYS[endpoint]
            assert cq[0]['viewer']==cue[0]['viewer']==seat and cq[0]['tick']==tracking['tick']
            clocks={}
            for event in ('BOSS_WARN','BOSS_FIRE'):
                samples=[e for e in rows if e.get('source_event')==event and e.get('key') in keys and
                         ('time_ns' in e or 'qpc_ns' in e or 'audio_qpc_ns' in e)]
                clocks[event]=samples
            assert len(fires)==len(selected) and {e['key'] for e in fires}==keys
            assert all(int(e['fired'])-int(tracking['at'])==(28 if endpoint=='barrage' else 36) for e in fires)
            value['kinds'][endpoint]=dict(warnings=selected,fires=fires,cue=cue[0],audio=cq[0],stops=stops,clocks=clocks)
        out[seat]=value
    signatures={(v['round'],v['group'],v['tick'],tuple(e['key'] for e in v['kinds']['barrage']['warnings']),
                v['kinds']['tracking']['warnings'][0]['key'],v['target']) for v in out.values()}
    assert len(signatures)==1
    return out


def payloads():
    originals=match.templates()
    data={}
    for key,(name,path,longs) in originals.items():
        if name in PRIORITY:
            data[name]=dict(path=path,short=reference_windows(match.pcm(path)),long=longs)
    return data


def controls():
    data=payloads()
    sources={k:decode_stereo(data[k]['path']) for k in KINDS}
    end=max(len(x) for x in sources.values())
    known={}
    long_controls={}
    for names in [('barrage',),('tracking',),KINDS]:
        signal=np.zeros((match.RATE*3+end,2))
        for name in names:
            x=sources[name]
            offset=round(1.7*match.RATE)
            signal[offset:offset+len(x)]+=.5*x
        rows={k:check(signal,1.5,v['short']) for k,v in data.items()}
        assert {k for k,v in rows.items() if v['confirmed']}==set(names)
        known['+'.join(names)]=rows
        longs={}
        for k,ref in data.items():
            r,lag,runner=match.best_peak(signal.mean(axis=1),1.5,ref['long'])
            longs[k]=dict(r=round(r,4),runner=round(runner,4),lag_ms=round(lag*1000,2))
        long_controls['+'.join(names)]=longs
    out={'sources':{k:dict(sha256=hashlib.sha256(data[k]['path'].read_bytes()).hexdigest(),
        short_ms=[round(1000*i/match.RATE) for i,_ in data[k]['short']]) for k in KINDS},
         'synthetic_controls':known,'synthetic_long_controls':long_controls}
    (HERE/'双原件预检.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
    print({label:{k:v['coherent'] for k,v in rows.items()} for label,rows in known.items()})


def clip(folder,seat,start,end,meta):
    data=subprocess.run([FFMPEG,'-v','error','-i',str(folder/f'P{seat}.flac'),'-f','s16le','pipe:1'],
                        capture_output=True,check=True).stdout
    lo,hi=[round(x*meta['rate']) for x in (start,end)]
    assert 0<=lo<hi<=len(data)//4
    out=folder/'原声节选';out.mkdir(exist_ok=True)
    target=out/f'P{seat}_同拍原混音.wav'
    with wave.open(str(target),'wb') as w:
        w.setparams((2,2,meta['rate'],0,'NONE','not compressed'));w.writeframes(data[lo*4:hi*4])
    return dict(file=target.relative_to(folder).as_posix(),start=start,end=end)


def stamp(row):
    return int(next(row[k] for k in ('time_ns','audio_qpc_ns','qpc_ns') if k in row))


def partner_residual(track,output,data):
    """Check each candidate after subtracting only the independently detected partner's fitted waveform."""
    controls={}
    for name in KINDS:
        partner=next(k for k in KINDS if k!=name)
        other=output[partner]
        if not other['present']:
            continue
        pos=round((other['t']+other['timing']['after_request_ms']/1000)*match.RATE)
        source=decode_stereo(data[partner]['path'])
        # Analyze the window containing all five source-selected passages with the original sampling clock.
        n=min(len(source),round(.7*match.RATE))
        ref=source[:n].astype(float)
        ref-=ref.mean(axis=0)
        y=track[pos:pos+n].astype(float)
        y-=y.mean(axis=0)
        coef=np.linalg.lstsq(ref,y,rcond=1e-6)[0]
        predicted=ref@coef
        copy=track.copy()
        copy[pos:pos+n]-=predicted.astype(copy.dtype)
        own=check(copy,output[name]['t'],data[name]['short'])
        remaining=check(copy,other['t'],data[partner]['short'])
        controls[name]=dict(subtracted=partner,source_fit_rms=round(float(np.sqrt(np.mean(predicted**2))),6),
            total_rms=round(float(np.sqrt(np.mean(y**2))),6),target=own,remaining_partner=remaining)
    return controls


def analyze(folder):
    shared=events(folder)
    data=payloads()
    stereo=stereo_refs()
    results={}
    for seat,group in shared.items():
        meta=json.loads((folder/f'P{seat}.json').read_text(encoding='utf8'))
        mono=match.pcm(folder/f'P{seat}.flac')
        both=decode_stereo(folder/f'P{seat}.flac')
        def coverage(a,b):
            lo,hi=[round(t*meta['rate']) for t in (a,b)]
            lost=sum(max(0,min(hi,p['frames_before']+p['delta'])-max(lo,p['frames_before']))
                     for p in meta['packet_anomalies'] if p['delta']>meta['rate']//100)
            return round(100*(1-lost/(hi-lo)),2)
        output={}
        for name,e in group['kinds'].items():
            when=int(e['audio']['audio_qpc_ns'])
            t=when/1e9-meta['first_qpc']
            def long(at,k):
                r,lag,runner=match.best_peak(mono,at,data[k]['long'])
                return dict(r=round(r,4),lag_ms=round(lag*1000,2),runner=round(runner,4))
            target=check(both,t,data[name]['short'])
            wrong={k:check(both,t,v['short']) for k,v in data.items() if k not in KINDS}
            off=check(both,t-1.4,data[name]['short'])
            good=target['confirmed'] and all(v['coherent']<2 for v in [*wrong.values(),off])
            lt=long(t,name)
            ln={k:long(t,k) for k in wrong};ln['early']=long(t-1.4,name)
            lpass=lt['r']>=.46 and lt['r']-max(lt['runner'],*(v['r'] for v in ln.values()))>.075
            ears=scores(both,t,stereo[name])
            stereo_controls={k:scores(both,t,stereo[k]) for k in wrong}
            stereo_controls['early']=scores(both,t-1.4,stereo[name])
            ear_good=max(v['coherent'] for v in ears)>=2 and max(v['coherent'] for rows in stereo_controls.values() for v in rows)<2
            timing=None
            if good or lpass:
                lag=float(np.median([v['lag_ms'] for v in target['group']])) if good else lt['lag_ms']
                arrival=round(when+lag*1e6)
                ws=[stamp(p) for p in e['clocks']['BOSS_WARN']]
                fs=[stamp(p) for p in e['clocks']['BOSS_FIRE']]
                timing=dict(first_source_qpc_ns=arrival,after_request_ms=lag,
                    after_earliest_warn_ms=round((arrival-min(ws))/1e6,3) if ws else None,
                    before_earliest_fire_ms=round((min(fs)-arrival)/1e6,3) if fs else None,
                    before_latest_fire_ms=round((max(fs)-arrival)/1e6,3) if fs else None,
                    head_device_pct=coverage(t+lag/1000,t+lag/1000+.2),
                    matched_pct=[coverage(t+(v['lag_ms']+v['source_ms'])/1000,t+(v['lag_ms']+v['source_ms']+55)/1000) for v in target['group']])
            output[name]=dict(t=t,present=bool(good or lpass),short_pass=bool(good),long_pass=bool(lpass),
                              short=target,long=lt,wrong_short=wrong,off_short=off,negative_long=ln,same_ear=ears,
                              same_ear_short=bool(ear_good),same_ear_controls=stereo_controls,timing=timing,
                              expected_window_device_pct=coverage(t+.13,t+.48),
                              same_tick_priority_stops=sum(v.get('reason')=='priority' and v['tick']==group['tick'] for v in e['stops']),
                              stop_after_ms=[round((int(e['audio_qpc_ns'])-when)/1e6,3) for e in e['stops']])
        t=min(v['t'] for v in output.values())
        fs=[stamp(p)/1e9-meta['first_qpc'] for e in group['kinds'].values() for p in e['clocks']['BOSS_FIRE']]
        end=max([t+2,*fs])+.45
        residual=partner_residual(both,output,data)
        results[seat]=dict(group=group,analysis=output,partner_subtraction=residual,clip=clip(folder,seat,t-.7,end,meta))
        print('P'+seat,[(k,v['present'],v['short']['coherent'],v['long']['r'],v['stop_after_ms'],
                          v['timing'] and v['timing']['before_earliest_fire_ms']) for k,v in output.items()],flush=True)
    (folder/'双预警原混音与时钟.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('op',choices=('archive','match','event','controls'));p.add_argument('folder',type=Path,nargs='?')
    a=p.parse_args()
    if a.op=='controls':controls()
    elif a.op=='archive':archive(a.folder)
    elif a.op=='match':analyze(a.folder)
    elif a.op=='event':print([(s,v['group'],v['tick'],v['target']) for s,v in events(a.folder).items()])

"""Check rescue start and both boss warnings in each independent process track on the native clock."""
import argparse
from itertools import combinations
import hashlib
import json
from pathlib import Path
import re
import sys
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from 三声四席回录 import PAIR
sys.path.insert(0,str(PAIR))
import 核对同拍齐射与追踪 as pair
from 核对二阶段追踪 import archive,check,reference_windows,decode_stereo,stereo_refs,scores,match

KINDS=('rescue_wait','barrage','tracking')
IDS={'rescue_wait':'134299897',**pair.KEYS}


def journal(folder):
    seats={str(i):[] for i in range(1,5)}
    for line in (folder/'录音事件.jsonl').read_text(encoding='utf8').splitlines():
        row=json.loads(line);f=dict(re.findall(r'(\w+)=([^\s]+)',row['line']))
        if 'event' in f:seats[str(row['seat'])].append(f)
    return seats


def select(rows,seat):
    plays=[e for e in rows if e.get('source_event')=='FEEDBACK_AUDIO' and e.get('viewer')==seat]
    boss=[e for e in rows if e['event']=='BOSS_WARN' and e['stage']=='3']
    down=next(e for e in plays if e['kind']=='rescue_wait' and any(b['kind']=='tracking' and
              b['round']==e['round'] and b['tick']==e['tick'] for b in boss))
    tr=next(e for e in boss if e['kind']=='tracking' and e['round']==down['round'] and e['tick']==down['tick'])
    rescue=next(e for e in rows if e['event']=='RESCUE_START' and e['round']==down['round'] and e['tick']==down['tick'])
    assert down['source']==rescue['player']=='3' and rescue['helpers']=='1'
    seq={k:[] for k in KINDS}
    for e in boss:
        if e['group']==tr['group'] and e['round']==tr['round']:seq[e['kind']].append(e)
    assert len(seq['tracking'])==1 and len(seq['barrage'])==5
    alert='r'+tr['round']+'.boss.'+tr['group']
    out=dict(tick=int(tr['tick']),group=tr['group'],target=tr['target'],life=tr['life'],rescue=rescue,kinds={})
    for kind in KINDS:
        token=down['token'] if kind=='rescue_wait' else alert
        ep=[e for e in plays if e['kind']==kind and e['token']==token]
        request=[e for e in rows if e.get('source_event')=='FEEDBACK_TRACK_REQUEST' and e.get('token')==token] if kind=='tracking' else []
        assert len(ep)==1 and ep[0]['sound']==IDS[kind] and ep[0]['native']=='1'
        if request:
            assert len(request)==1 and request[0]['tick']==tr['tick'] and 0<=int(ep[0]['tick'])-int(tr['tick'])<36
        else:assert ep[0]['tick']==tr['tick']
        keys={e['key'] for e in seq[kind]}
        ws=[e for e in rows if e.get('source_event')=='BOSS_WARN' and e.get('key') in keys]
        fs=[e for e in rows if e.get('source_event')=='BOSS_FIRE' and e.get('key') in keys]
        stop=[e for e in rows if e.get('source_event')=='FEEDBACK_STOP' and e.get('kind')==kind and e.get('token')==token]
        if kind!='rescue_wait':
            assert {e['key'] for e in ws}=={e['key'] for e in fs}==keys
            assert all(int(f['fired'])==int(tr['tick'])+(28 if kind=='barrage' else 36) for f in fs)
        out['kinds'][kind]=dict(play=ep[0],warnings=ws,fires=fs,stops=stop,logical_request=request)
    return out


def shifted_mix(bank,names):
    size=max(len(v) for v in bank.values())+round(3*match.RATE)
    signal=np.zeros((size,2));i=round(1.7*match.RATE)
    for name in names:signal[i:i+len(bank[name])]+=.3*bank[name]
    return signal


def preflight(data):
    bank={k:decode_stereo(data[k]['path']) for k in KINDS}
    out={};conditional={}
    for count in (1,2,3):
        for names in combinations(KINDS,count):
            mix=shifted_mix(bank,names)
            reads={k:check(mix,1.5,v['short']) for k,v in data.items()}
            assert all(not v['confirmed'] for k,v in reads.items() if k not in names)
            label='+'.join(names);out[label]=reads
            known={k:dict(t=1.5,present=k in names,reconstructed_onset_track_s=1.7) for k in KINDS}
            residual=remove_partners(mix,known,data)
            assert all(not v['target']['confirmed'] for k,v in residual.items() if k not in names)
            conditional[label]={k:v['target']['coherent'] for k,v in residual.items()}
    details={'sources':{k:dict(sha256=hashlib.sha256(data[k]['path'].read_bytes()).hexdigest(),
        windows=[round(1000*i/match.RATE) for i,_ in data[k]['short']]) for k in KINDS},'controls':out,
        'subtract_known_partners_on_synthetic':conditional}
    (HERE/'独音与组合预检.json').write_text(json.dumps(details,ensure_ascii=False,indent=2),encoding='utf8')
    print({label:{k:v['coherent'] for k,v in reads.items()} for label,reads in out.items()})


def coverage(meta,a,b):
    lo,hi=[round(t*meta['rate']) for t in (a,b)]
    assert 0<=lo<hi<=meta['length']*meta['rate']+1
    lost=sum(max(0,min(hi,p['frames_before']+p['delta'])-max(lo,p['frames_before']))
             for p in meta['packet_anomalies'] if p['delta']>meta['rate']//100)
    return round(100*(1-lost/(hi-lo)),2)


def remove_partners(track,observed,data):
    result={}
    for name in KINDS:
        others=[k for k in KINDS if k!=name and observed[k]['present']]
        if not others:continue
        positions={k:round(observed[k]['reconstructed_onset_track_s']*match.RATE) for k in others}
        n=round(.7*match.RATE)
        lo=min(positions.values());hi=max(positions.values())+n
        matrix=np.zeros((hi-lo,len(others)*2))
        for i,k in enumerate(others):
            ref=decode_stereo(data[k]['path'])[:n].astype(float)
            ref-=ref.mean(axis=0)
            a=positions[k]-lo
            matrix[a:a+len(ref),2*i:2*i+2]=ref
        y=track[lo:hi].astype(float);y-=y.mean(axis=0)
        coef=np.linalg.lstsq(matrix,y,rcond=1e-6)[0]
        predicted=matrix@coef
        remainder=track.copy()
        remainder[lo:hi]-=predicted.astype(remainder.dtype)
        target=check(remainder,observed[name]['t'],data[name]['short'])
        wrong=check(remainder,observed[name]['t'],data['rescue_done']['short'])
        result[name]=dict(other_sources=others,target=target,wrong_done=wrong,
            estimated_rms=round(float(np.sqrt(np.mean(predicted**2))),6),
            remaining_rms=round(float(np.sqrt(np.mean((y-predicted)**2))),6))
    return result


def analyze(folder,data):
    j=journal(folder)
    group={s:select(rows,s) for s,rows in j.items()}
    assert len({(v['tick'],v['group'],v['target'],v['kinds']['rescue_wait']['play']['token'],
        v['kinds']['tracking']['warnings'][0]['key']) for v in group.values()})==1
    refs=stereo_refs()
    report={}
    for seat,g in group.items():
        meta=json.loads((folder/f'P{seat}.json').read_text(encoding='utf8'))
        track=decode_stereo(folder/f'P{seat}.flac');mono=match.pcm(folder/f'P{seat}.flac')
        got={}
        for name,item in g['kinds'].items():
            play=item['play'];qpc=int(play['audio_qpc_ns']);t=qpc/1e9-meta['first_qpc']
            assert 1.5<t<meta['length']-1.65
            def long(at,k):
                r,lag,runner=match.best_peak(mono,at,data[k]['long'])
                return dict(r=round(r,4),lag_ms=round(lag*1000,2),runner=round(runner,4))
            body=check(track,t,data[name]['short'])
            wrong=check(track,t,data['rescue_done']['short']);off=check(track,t-1.4,data[name]['short'])
            short_pass=body['confirmed'] and max(wrong['coherent'],off['coherent'])<2
            head=long(t,name);negative=[long(t,'rescue_done'),long(t-1.4,name)]
            long_pass=head['r']>=.46 and head['r']-max(head['runner'],*(v['r'] for v in negative))>.075
            ear=scores(track,t,refs[name])
            ear_wrong=scores(track,t,refs['rescue_done']);ear_off=scores(track,t-1.4,refs[name])
            same_ear=max(v['coherent'] for v in ear)>=2 and max(v['coherent'] for v in [*ear_wrong,*ear_off])<2
            out=dict(t=t,short=body,wrong=wrong,off=off,long=head,negative_long=negative,same_ear=ear,
                same_ear_negative=dict(wrong=ear_wrong,off=ear_off),same_ear_short=bool(same_ear),
                short_pass=bool(short_pass),long_pass=bool(long_pass),present=bool(short_pass or long_pass),
                expected_device_pct=coverage(meta,t+.13,t+.48),
                same_tick_priority_stops=sum(e['reason']=='priority' and int(e['tick'])==g['tick'] for e in item['stops']))
            if out['present']:
                lag=float(np.median([v['lag_ms'] for v in body['group']])) if short_pass else head['lag_ms']
                onset=qpc+round(lag*1e6);a=t+lag/1000
                out.update(reconstructed_onset_track_s=a,onset_qpc_ns=onset,request_to_onset_ms=round(lag,3),
                    head_device_pct=coverage(meta,a,a+.2),short_device_pct=[
                        coverage(meta,t+(v['lag_ms']+v['source_ms'])/1000,t+(v['lag_ms']+v['source_ms']+55)/1000) for v in body['group']])
                ws=[pair.stamp(e) for e in item['warnings']];fs=[pair.stamp(e) for e in item['fires']]
                if fs:out.update(warning_to_onset_ms=round((onset-min(ws))/1e6,3),before_fire_ms=round((min(fs)-onset)/1e6,3))
            got[name]=out
        times=[pair.stamp(e)/1e9-meta['first_qpc'] for v in g['kinds'].values() for e in v['fires']]
        start=min(v['t'] for v in got.values())
        results=dict(group=g,analysis=got,remove_other_sources=remove_partners(track,got,data),
                     raw_excerpt=pair.clip(folder,seat,start-.7,max([start+2,*times])+.45,meta))
        report[seat]=results
        print('P'+seat,[(n,v['present'],v['short']['coherent'],v['long']['r'],v.get('request_to_onset_ms'),
                         v.get('before_fire_ms'),results['remove_other_sources'].get(n,{}).get('target',{}).get('coherent'))
                         for n,v in got.items()],flush=True)
    (folder/'同拍三声时钟与波形.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('operation',choices=('preflight','archive','match','event'))
    p.add_argument('folder',nargs='?',type=Path);a=p.parse_args()
    if a.operation=='archive':archive(a.folder)
    elif a.operation=='event':print({s:select(rows,s)['tick'] for s,rows in journal(a.folder).items()})
    elif a.operation=='preflight':preflight(pair.payloads())
    else:analyze(a.folder,pair.payloads())

"""Match original cues in independent process-loopback tracks on the native QPC clock."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import numpy as np

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
sys.path.insert(0,str(PROJECT/'playtest_assets'))
import verify_art_audio as match

PRIORITY=('rescue_wait','rescue_done','barrage','tracking')
FFMPEG=shutil.which('ffmpeg') or str(Path('C:/Program Files (x86)/EVCapture/ffmpeg.exe'))
os.environ['PATH']=str(Path(FFMPEG).parent)+os.pathsep+os.environ.get('PATH','')


def native_events(folder,seat,first):
    result=[]
    for row in map(json.loads,(folder/'录音事件.jsonl').read_text(encoding='utf-8').splitlines()):
        if row['seat']!=seat: continue
        line=row['line']
        if ' event=ART_AUDIO_CLOCK ' not in line:continue
        f=dict(re.findall(r'(\w+)=([^\s]+)',line))
        if 'viewer' in f and int(f['viewer'])!=seat:continue
        f['t']=int(f['audio_qpc_ns'])/1e9-first
        result.append(f)
    return result


def compact_wave(source,destination):
    if not destination.exists():
        subprocess.run([FFMPEG,'-loglevel','error','-i',str(source),'-c:a','flac',str(destination)],check=True)
    def digest(path):
        d=subprocess.run([FFMPEG,'-loglevel','error','-i',str(path),'-f','s16le','pipe:1'],capture_output=True,check=True)
        return hashlib.sha256(d.stdout).hexdigest()
    raw=digest(source)
    assert raw==digest(destination)
    return raw


def loop_phase_scores(audio,reference,start,end):
    """Match a mixed 180 ms window to any phase of the known loop. Measure residual as well as gain."""
    n=round(.18*match.RATE)
    repeated=np.r_[reference,reference[:n]]
    size=1<<(len(repeated)+n-2).bit_length()
    spectrum=np.fft.rfft(repeated,size)
    csum=np.r_[0.,np.cumsum(repeated,dtype=float)]
    power=np.r_[0.,np.cumsum(repeated.astype(float)**2)]
    energy=(power[n:]-power[:-n]-(csum[n:]-csum[:-n])**2/n)[:len(reference)]
    rows=[]
    for t in np.arange(max(0,start),min(len(audio)/match.RATE-.18,end-.18)+.001,.1):
        window=audio[round(t*match.RATE):round(t*match.RATE)+n].astype(float)
        window-=window.mean()
        ss=window.dot(window)
        if ss<1e-11:
            rows.append(dict(t=round(t,3),r=0,gain=0));continue
        dot=np.fft.irfft(spectrum*np.fft.rfft(window[::-1],size),size)[n-1:n-1+len(reference)]
        r=np.abs(dot)/np.sqrt(np.maximum(energy*ss,1e-20))
        i=int(np.argmax(r))
        rows.append(dict(t=round(t,3),r=round(float(r[i]),4),gain=round(float(abs(dot[i])/max(energy[i],1e-12)),5),
                         phase=round(i/match.RATE,5),rms=round(float(np.sqrt(ss/n)),8)))
    return rows


def analyze(folder):
    refs=match.templates()
    identities={v[0]:k for k,v in refs.items()}
    tracks=json.loads((folder/'进程绑定.json').read_text(encoding='utf-8'))
    result={}
    for seat in sorted(map(int,tracks['seats'])):
        owner=tracks['seats'][str(seat)]
        raw=Path(owner.get('raw') or tracks['raw'])
        meta_file=raw/f'P{seat}.json'
        wav=raw/f'P{seat}.wav'
        saved=folder/f'P{seat}.flac'
        if owner.get('recorder_exit') and not meta_file.exists() and not saved.exists():
            print(f'P{seat}: capture exited {owner["recorder_exit"]} with no finalized audio metadata',flush=True)
            continue
        if wav.is_file() and meta_file.is_file():
            pcm_sha=compact_wave(wav,saved)
            shutil.copyfile(meta_file,folder/meta_file.name)
        else:
            pcm_sha=None
        meta=json.loads((folder/f'P{seat}.json').read_text(encoding='utf-8'))
        assert meta['pid']==owner['pid']
        audio=match.pcm(saved)
        events=native_events(folder,seat,meta['first_qpc'])
        assert len(events)>0, f'P{seat} missing native QPC markers'
        plays=[e for e in events if e['source_event']=='FEEDBACK_AUDIO' and e.get('native')=='1']
        starts=[e for e in plays if e['kind'] in PRIORITY]
        samples=[]
        for event in starts:
            kind,t=event['kind'],event['t']
            if t<.12 or t+.55>len(audio)/match.RATE: continue
            score,lag,runner=match.best_peak(audio,t,refs[identities[kind]][2])
            source_others={k:match.best_peak(audio,t,refs[identities[k]][2])[0] for k in PRIORITY if k!=kind}
            negative=match.best_peak(audio,t-1.0,refs[identities[kind]][2])[0] if t>=1.12 else None
            samples.append(dict(kind=kind,token=event['token'],t=round(t,4),lag_ms=round(lag*1000,1),
                r=round(score,4),runner=round(runner,4),other_source={k:round(v,4) for k,v in source_others.items()},
                negative=None if negative is None else round(negative,4),
                match=bool(score>=.46 and score-runner>.075),ordinary=int(event['ordinary']),loops=int(event['loops'])))
        vortex=match.pcm(refs[identities['vortex']][1])
        loops=[]
        for event in events:
            if event.get('kind')!='vortex' or event['source_event']!='FEEDBACK_AUDIO':continue
            term=next((q for q in events if q['source_event']=='FEEDBACK_STOP' and q.get('kind')=='vortex'
                       and q.get('token')==event.get('token') and q['t']>=event['t']),None)
            if term and term['t']-event['t']>=.24:
                probes=loop_phase_scores(audio,vortex,event['t']+.1,min(term['t']+.02,event['t']+1.1))
                loops.append(dict(token=event['token'],start=round(event['t'],4),stop=round(term['t'],4),reason=term['reason'],windows=probes))
        markers=[{k:e[k] for k in ('source_event','phase','reason','voices','loops','t') if k in e}
                 for e in events if e['source_event'] in ('FEEDBACK_CLEAR','ART_AUDIO_STATE')]
        camp=next((e['t'] for e in markers if e.get('phase')=='fresh_camp'),None)
        post=loop_phase_scores(audio,vortex,camp+.15,camp+3) if camp is not None else []
        result[seat]=dict(pid=owner['pid'],rate=meta['rate'],pcm_sha=pcm_sha,seconds=meta['length'],
            packet_anomalies=len(meta.get('packet_anomalies',[])),cleanups=markers,priority=samples,
            measured_loops=loops,camp_windows=post)
        print('P',seat,[(s['kind'],s['r'],s['lag_ms']) for s in samples], 'camp',
              max((s['r'] for s in post),default=None),flush=True)
    (folder/'四席波形结果.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    args=parser.parse_args()
    analyze(HERE/args.run)

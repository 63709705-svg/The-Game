"""Match the first shared phase-two tracking warning to its own four process tracks using frozen cue tests."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import wave
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from 四席追踪回录 import PREVIOUS
sys.path.insert(0,str(PREVIOUS))
from 四席音轨取证 import PREVIOUS as METHODS
from 同侧立体声原件复核 import templates as stereo_refs, scores
sys.path.insert(0,str(METHODS))
from 复核短提示音指纹 import reference_windows, check
from 核对四席混音 import compact_wave, match, PRIORITY, FFMPEG
from 逐耳复核 import decode_stereo


def select(folder):
    journal=[json.loads(s) for s in (folder/'录音事件.jsonl').read_text(encoding='utf8').splitlines()]
    selected={}
    for seat in range(1,5):
        entries=[dict(re.findall(r'(\w+)=([^\s]+)',r['line'])) for r in journal if r['seat']==seat]
        warning=next(e for e in entries if e['event']=='BOSS_WARN' and e['stage']=='2' and e['kind']=='tracking')
        token='r'+warning['round']+'.boss.'+warning['group']
        audio=[e for e in entries if e['event']=='ART_AUDIO_CLOCK' and e['source_event']=='FEEDBACK_AUDIO'
               and e['kind']=='tracking' and e['token']==token]
        cues=[e for e in entries if e['event']=='BOSS_ATTACK_CUE' and e['kind']=='tracking'
              and e['round']==warning['round'] and e['group']==warning['group']]
        assert len(audio)==len(cues)==1
        a=audio[0]
        assert a['native']==cues[0]['native']=='1' and a['sound']==cues[0]['sound']=='134299891'
        assert a['viewer']==cues[0]['viewer']==str(seat) and a['tick']==warning['tick']==cues[0]['tick']
        assert a['path']==cues[0]['path']
        prior=[e for e in entries if e['event']=='ART_AUDIO_CLOCK' and e['source_event']=='FEEDBACK_AUDIO'
               and e['kind']=='barrage' and e['native']=='1' and int(e['audio_qpc_ns'])<int(a['audio_qpc_ns'])]
        before=prior[-1]
        assert any(e['event']=='BOSS_WARN' and e['kind']=='barrage' and e['stage']=='2'
                   and 'r'+e['round']+'.boss.'+e['group']==before['token'] for e in entries)
        fire=[e for e in entries if e['event']=='BOSS_FIRE' and e['key']==warning['key']]
        assert len(fire)==1 and int(fire[0]['fired'])==int(warning['at'])+36
        frames=[e for e in entries if e['event']=='ART_TRACK_FRAME' and e['key']==warning['key']]
        direct={e['source_event']:e for e in entries if e['event']=='ART_TRACK_CLOCK' and e['key']==warning['key']
                and e['stage']=='2' and e['kind']=='tracking' and e['group']==warning['group']}
        if direct:
            assert set(direct)=={'BOSS_WARN','BOSS_FIRE'} and int(direct['BOSS_FIRE']['tick'])-int(direct['BOSS_WARN']['tick'])==36
            assert direct['BOSS_WARN']['tick']==warning['tick'] and direct['BOSS_FIRE']['tick']==fire[0]['tick']
        def bounds(event):
            index=entries.index(event)
            samples=[]
            for i,e in enumerate(entries):
                stamp=e.get('audio_qpc_ns') if e['event']=='ART_AUDIO_CLOCK' else e.get('time_ns') if e in frames else None
                if stamp:
                    samples.append((i,dict(event=e['event'],label=e.get('label',e.get('kind',e.get('phase'))),
                                           tick=e['tick'],qpc_ns=int(stamp))))
            previous=[w for i,w in samples if i<index]
            later=[w for i,w in samples if i>index]
            return dict(before=previous[-1] if previous else None,after=later[0] if later else None)
        selected[str(seat)]=dict(warning=warning,cue=cues[0],audio=a,fire=fire,prior_barrage=before,
                                 frames=frames,direct_event_clocks=direct,
                                 warn_qpc_bounds=bounds(warning),fire_qpc_bounds=bounds(fire[0]))
    signatures={(e['warning']['round'],e['warning']['group'],e['warning']['key'],e['warning']['tick'],
                 e['warning']['target']) for e in selected.values()}
    assert len(signatures)==1,'Different boss warning across seats'
    return selected


def preflight():
    originals=match.templates()
    name,path,longs=originals[134299891]
    assert name=='tracking'
    mono=match.pcm(path)
    short=reference_windows(mono)
    foreground=decode_stereo(path)
    actual=np.vstack((np.zeros((round(1.7*match.RATE),2)),foreground,np.zeros((match.RATE,2))))
    # Known +200 ms dispatch lag in this synthetic source check. This is separate from the native evidence.
    checks={k:check(actual,1.5,reference_windows(match.pcm(sound))) for k,sound,_ in originals.values() if k in PRIORITY}
    out=dict(source=path.name,raw_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
             sample_rate=match.RATE,short_windows_ms=[round(1000*i/match.RATE) for i,_ in short],
             long_windows_ms=[[round(1000*i/match.RATE),round(1000*len(s)/match.RATE)] for i,s in longs],
             clean_source_checks=checks)
    assert checks['tracking']['confirmed'] and all(not v['confirmed'] for k,v in checks.items() if k!='tracking')
    (HERE/'冻结追踪音模板.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
    print('Template',out['short_windows_ms'],out['long_windows_ms'],
          {k:v['coherent'] for k,v in checks.items()})


def archive(folder):
    m=json.loads((folder/'进程绑定.json').read_text(encoding='utf8'))
    assert sorted(m['seats'])==['1','2','3','4'] and len({v['pid'] for v in m['seats'].values()})==4
    hashes={}
    for seat,owner in m['seats'].items():
        raw=Path(owner['raw'])
        meta=raw/f'P{seat}.json'
        assert owner['recorder_exit']==0 and json.loads(meta.read_text(encoding='utf8'))['pid']==owner['pid']
        hashes[seat]=compact_wave(raw/f'P{seat}.wav',folder/f'P{seat}.flac')
        shutil.copyfile(meta,folder/meta.name)
    (folder/'逐席PCM哈希.json').write_text(json.dumps(hashes,indent=2),encoding='utf8')


def clip(folder,seat,t,meta):
    out=folder/'原声节选'
    out.mkdir(exist_ok=True)
    raw=subprocess.run([FFMPEG,'-loglevel','error','-i',str(folder/f'P{seat}.flac'),
                        '-f','s16le','pipe:1'],capture_output=True,check=True).stdout
    lo,hi=[round((t+x)*meta['rate']) for x in (-.7,2)]
    assert 0<=lo<hi<=len(raw)//4
    dest=out/f'P{seat}_二阶段首次追踪.wav'
    with wave.open(str(dest),'wb') as w:
        w.setparams((2,2,meta['rate'],0,'NONE','not compressed'))
        w.writeframes(raw[lo*4:hi*4])
    return dict(file=dest.relative_to(folder).as_posix(),start=lo/meta['rate'],end=hi/meta['rate'])


def matches(folder):
    events=select(folder)
    refs={name:longs for name,path,longs in match.templates().values() if name in PRIORITY}
    short={name:reference_windows(match.pcm(path)) for name,path,_ in match.templates().values() if name in PRIORITY}
    stereo=stereo_refs()
    out={}
    for seat,row in events.items():
        meta=json.loads((folder/f'P{seat}.json').read_text(encoding='utf8'))
        t=int(row['audio']['audio_qpc_ns'])/1e9-meta['first_qpc']
        before=int(row['prior_barrage']['audio_qpc_ns'])/1e9-meta['first_qpc']
        assert 1.5<t<meta['length']-2
        y=decode_stereo(folder/f'P{seat}.flac')
        mono=match.pcm(folder/f'P{seat}.flac')
        def long(time,kind):
            r,lag,runner=match.best_peak(mono,time,refs[kind])
            return dict(r=round(r,4),lag_ms=round(lag*1000,2),runner=round(runner,4))
        target=check(y,t,short['tracking'])
        wrong={k:check(y,t,s) for k,s in short.items() if k!='tracking'}
        off=check(y,t-1.4,short['tracking'])
        unique=target['confirmed'] and all(v['coherent']<2 for v in [off,*wrong.values()])
        long_target=long(t,'tracking')
        wrong_long={k:long(t,k) for k in refs if k!='tracking'}
        off_long=long(t-1.4,'tracking')
        r=long_target['r']
        long_pass=r>=.46 and r-max(long_target['runner'],off_long['r'],*(v['r'] for v in wrong_long.values()))>.075
        ear=scores(y,t,stereo['tracking'])
        ear_wrong={k:scores(y,t,v) for k,v in stereo.items() if k!='tracking'}
        ear_off=scores(y,t-1.4,stereo['tracking'])
        neg=[*ear_off,*(v for items in ear_wrong.values() for v in items)]
        stereo_short=max(v['coherent'] for v in ear)>=2 and max(v['coherent'] for v in neg)<2
        stereo_long=any(v['long']['match'] and v['long']['r']-max(n['long']['r'] for n in neg)>.075 for v in ear)
        onset=None
        def coverage(a,b):
            lo,hi=[round(time*meta['rate']) for time in (a,b)]
            gaps=sum(max(0,min(hi,p['frames_before']+p['delta'])-max(lo,p['frames_before']))
                     for p in meta['packet_anomalies'] if p['delta']>meta['rate']//100)
            return round(100*(1-gaps/(hi-lo)),2)
        if unique or long_pass:
            lag=float(np.median([w['lag_ms'] for w in target['group']])) if unique else long_target['lag_ms']
            native=int(row['audio']['audio_qpc_ns'])
            output_time=round(native+lag*1e6)
            bounds=row['fire_qpc_bounds']
            onset=dict(qpc_ns=output_time,lag_after_cue_ms=round(lag,3),
                lead_to_fire_ms={k:round((v['qpc_ns']-output_time)/1e6,3) if v else None for k,v in bounds.items()})
            if row['direct_event_clocks']:
                warn_time=int(row['direct_event_clocks']['BOSS_WARN']['time_ns'])
                fire_time=int(row['direct_event_clocks']['BOSS_FIRE']['time_ns'])
                onset['after_warn_ms']=round((output_time-warn_time)/1e6,3)
                onset['before_fire_ms']=round((fire_time-output_time)/1e6,3)
                onset['warn_to_fire_ms']=round((fire_time-warn_time)/1e6,3)
            onset['head_200ms_device_pct']=coverage(t+lag/1000,t+lag/1000+.2)
            onset['real_pct_per_eligible_window']=[
                coverage(t+(w['lag_ms']+w['source_ms'])/1000,t+(w['lag_ms']+w['source_ms']+55)/1000)
                for w in target['group']]
        out[seat]=dict(event=row,recording_t=t,device_percent=coverage(t+.13,t+.48),onset=onset,
            clip=clip(folder,seat,t,meta),short=target,wrong_short=wrong,off_short=off,
            short_pass=bool(unique),long=long_target,wrong_long=wrong_long,off_long=off_long,long_pass=bool(long_pass),
            same_ear=dict(target=ear,wrong=ear_wrong,off=ear_off,short_pass=bool(stereo_short),long_pass=bool(stereo_long)),
            preceding_barrage=dict(own=check(y,before,short['barrage']),tracking=check(y,before,short['tracking'])))
        print('P'+seat,'tracking',row['warning']['key'],row['warning']['group'],row['audio']['path'],
              target['coherent'],unique,long_target,long_pass,'same ear',stereo_short,stereo_long,flush=True)
    (folder/'同一追踪预警四席声纹.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('operation',choices=('archive','match','event','preflight'))
    args=p.parse_args()
    if args.operation=='preflight':preflight()
    elif args.operation=='archive': archive(args.folder)
    elif args.operation=='event':
        events=select(args.folder)
        print([(s,v['warning']['key'],v['warning']['group'],v['audio']['path']) for s,v in events.items()])
    else:matches(args.folder)

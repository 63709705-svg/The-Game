"""Compare native cue QPC with the first later ordinary/loop playback and align actual packet coverage."""
import json
from pathlib import Path
import re
import sys
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from 四席音轨取证 import PREVIOUS
sys.path.insert(0,str(PREVIOUS))
from 核对四席混音 import match
from 逐耳复核 import decode_stereo


def interval(folder):
    records={str(s):[] for s in range(1,5)}
    for line in (folder/'录音事件.jsonl').read_text(encoding='utf8').splitlines():
        event=json.loads(line)
        k=dict(re.findall(r'(\w+)=([^\s]+)',event['line']))
        if k.get('event')=='ART_AUDIO_CLOCK' and (k.get('source_event')=='FEEDBACK_STOP' or
                (k.get('source_event')=='FEEDBACK_AUDIO' and k.get('native')=='1')):
            records[str(event['seat'])].append(k)
    report={}
    for seat,events in records.items():
        events.sort(key=lambda k:int(k['audio_qpc_ns']))
        idx=next(i for i,k in enumerate(events) if k['source_event']=='FEEDBACK_AUDIO' and k['kind']=='rescue_wait')
        start=events[idx]
        next_play=next(k for k in events[idx+1:] if k['source_event']=='FEEDBACK_AUDIO' and k['bus'] in ('ordinary','loop'))
        def compact(k):
            return {name:k[name] for name in ('kind','bus','audio_qpc_ns','tick','frame','token')}
        report[seat]=dict(rescue=compact(start),following=compact(next_play),
            delta_ms=round((int(next_play['audio_qpc_ns'])-int(start['audio_qpc_ns']))/1e6,4),
            delta_feedback_frames=int(next_play['frame'])-int(start['frame']))
        stop=next((k for k in events[idx+1:] if k['source_event']=='FEEDBACK_STOP'
                   and k['kind']==start['kind'] and k['token']==start['token']),None)
        if stop:
            report[seat]['retirement']=dict(**compact(stop),reason=stop.get('reason'),
                delta_ms=round((int(stop['audio_qpc_ns'])-int(start['audio_qpc_ns']))/1e6,4))
    return report


def at_source(folder):
    source=match.pcm(match.templates()[134299897][1]).astype(float)
    energy=(source**2).sum()
    onset=json.loads((folder/'开救起音连续性.json').read_text(encoding='utf8'))
    cues=json.loads((folder/'四席波形结果.json').read_text(encoding='utf8'))
    output={}
    for seat,signal in onset.items():
        meta=json.loads((folder/f'P{seat}.json').read_text(encoding='utf8'))
        gaps=[(p['frames_before'],p['frames_before']+p['delta']) for p in meta['packet_anomalies']
              if p['delta']>meta['rate']//100]
        cue=next(e for e in cues[seat]['priority'] if e['kind']=='rescue_wait')
        anchor=signal['anchor_ms']
        track=decode_stereo(folder/f'P{seat}.flac').astype(float)
        raw_start=round((cue['t']+anchor/1000)*match.RATE)
        head_end=round(.075*match.RATE)
        # Fix one alignment on the head; do not optimize later windows independently.
        head=source[:head_end]-np.mean(source[:head_end])
        start=max(range(raw_start-2,raw_start+3),key=lambda pos:
                  np.linalg.norm(head @ track[pos:pos+head_end]))
        def coverage(a,b):
            i,j=[round((cue['t']+(anchor+k)/1000)*meta['rate']) for k in (a,b)]
            n=sum(max(0,min(j,end)-max(i,start))for start,end in gaps)
            return dict(real_percent=round(100*(1-n/(j-i)),2),replacement_frames=n)
        windows=[]
        for begin,end in [(0,25),(25,50),(50,75),(75,100),(100,125),(125,150),
                          (150,175),(175,200),(200,400),(400,766)]:
            i,j=[round(k*match.RATE/1000) for k in (begin,end)]
            entry=dict(source_ms=[begin,end],qpc_after_call_ms=[round(anchor+begin,2),round(anchor+end,2)],
                       packet=coverage(begin,end),source_energy_percent=round(100*sum(source[i:j]**2)/energy,3))
            if begin<400:
                ref=source[i:j]-np.mean(source[i:j])
                stereo=track[start+i:start+j]
                mix=stereo-stereo.mean(axis=0)
                gain=ref@mix/(ref@ref)
                residual=mix-ref[:,None]*gain
                entry['fixed_fit']=dict(gain_lr=np.round(gain,4).tolist(),
                    residual_rms_lr=np.round(np.sqrt(np.mean(residual**2,axis=0)),5).tolist())
            passage=next((q for q in signal['passages'] if q['source_ms']==begin),None)
            if passage:entry['highest_local_peak']=passage
            windows.append(entry)
        output[seat]=dict(anchor_ms=anchor,windows=windows)
    return output


if __name__=='__main__':
    data={}
    for room in sys.argv[1:]:
        folder=HERE/room
        clocks=interval(folder)
        data[room]=clocks
        print(room[:8],[(p,v['following']['kind'],v['delta_feedback_frames'],v['delta_ms']) for p,v in clocks.items()])
        if (folder/'开救起音连续性.json').exists():
            (folder/'开救期限与设备实际样本.json').write_text(json.dumps(at_source(folder),ensure_ascii=False,indent=2),encoding='utf8')
    (HERE/'开救到下一次普通或循环的原生时钟.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')

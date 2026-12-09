"""Confirm short cues through independent loud source passages aligned to the same output onset."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from 核对四席混音 import HERE, match, PRIORITY
from 逐耳复核 import decode_stereo


def reference_windows(sound):
    n=round(.055*match.RATE)
    # Window choices depend only on the original Ogg, independently of the recordings.
    limit=min(len(sound),round(.6*match.RATE))
    offsets=range(0,limit-n+1,round(.005*match.RATE))
    energy={i:float(np.dot(sound[i:i+n],sound[i:i+n])) for i in offsets}
    selected=[]
    for i in sorted(energy,key=energy.get,reverse=True):
        if energy[i]<max(energy.values())*.035:break
        if all(abs(i-j)>=round(.064*match.RATE) for j,_ in selected):
            s=sound[i:i+n].astype(float)
            selected.append((i,s-s.mean()))
            if len(selected)==5:break
    return sorted(selected,key=lambda v:v[0])


def check(track,t,refs):
    windows=[]
    for offset,ref in refs:
        choices=[]
        for lr in range(2):
            for shift in (0,.49):
                r,lag,other=match.best_peak(track[:,lr],t+shift,[(offset,ref)])
                choices.append((r,lag+shift,other,lr))
        r,lag,other,lr=max(choices)
        windows.append(dict(source_ms=round(1000*offset/match.RATE,2),r=round(r,4),lag_ms=round(1000*lag,2),
                            runner=round(other,4),channel='LR'[lr]))
    eligible=[w for w in windows if w['r']>=.46 and w['r']-w['runner']>.075]
    groups=[[q for q in eligible if abs(w['lag_ms']-q['lag_ms'])<=2] for w in eligible]
    group=max(groups,key=lambda g:(len(g),sum(w['r'] for w in g)),default=[])
    return dict(confirmed=len(group)>=2,coherent=len(group),group=group,windows=windows)


def main(folder):
    data=json.loads((folder/'四席波形结果.json').read_text(encoding='utf8'))
    refs={v[0]:reference_windows(match.pcm(v[1])) for v in match.templates().values() if v[0] in PRIORITY}
    output={}
    for seat,j in data.items():
        x=decode_stereo(folder/f'P{seat}.flac')
        points=[]
        for event in j['priority']:
            kind,t=event['kind'],event['t']
            body=check(x,t,refs[kind])
            wrong={nm:check(x,t,ref)['coherent'] for nm,ref in refs.items() if nm!=kind}
            negative=check(x,t-1.4,refs[kind])['coherent'] if t>1.5 else None
            points.append(dict(kind=kind,token=event['token'],t=t,body=body,wrong_source_windows=wrong,
                               off_event_windows=negative,unique=bool(body['confirmed'] and max(wrong.values())<2 and (negative or 0)<2)))
        output[seat]=points
        print(seat,[(e['kind'],e['body']['coherent'],e['unique']) for e in points],flush=True)
    (folder/'短提示同钟指纹.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf8')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('run')
    main(HERE/p.parse_args().run)

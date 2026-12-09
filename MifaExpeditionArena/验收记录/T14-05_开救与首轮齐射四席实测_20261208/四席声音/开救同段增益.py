"""Measure the same preselected original passage in the independently recorded 2D casts."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from 四席音轨取证 import PREVIOUS
sys.path.insert(0,str(PREVIOUS))
from 核对四席混音 import match
from 逐耳复核 import decode_stereo


def measure(folder):
    short=json.loads((folder/'短提示同钟指纹.json').read_text(encoding='utf8'))
    original=match.pcm(match.templates()[134299897][1])
    rate=match.RATE
    window=round(.055*rate)
    # Offset 65 ms is a source-selected high-energy passage used by the original short-window test.
    ref=original[round(.065*rate):round(.065*rate)+window].astype(float)
    ref-=ref.mean()
    out={}
    for seat,events in short.items():
        e=next(v for v in events if v['kind']=='rescue_wait')
        point=next(x for x in e['body']['windows'] if x['source_ms']==65.)
        start=e['t']+point['lag_ms']/1000+.065
        audio=decode_stereo(folder/f'P{seat}.flac').astype(float)
        trials=[]
        for i in range(round(start*rate)-3,round(start*rate)+4):
            # Fix the right channel across all seats/rooms; only search rounding uncertainty.
            x=audio[i:i+window,1].copy()
            if len(x)!=window:continue
            x-=x.mean()
            gain=np.dot(x,ref)/np.dot(ref,ref)
            predict=gain*ref
            r=abs(np.dot(x,ref))/np.sqrt(max(1e-14,np.dot(x,x)*np.dot(ref,ref)))
            trials.append((r,gain,np.sqrt(np.mean((x-predict)**2)),i))
        r,gain,residual,i=max(trials)
        meta=json.loads((folder/f'P{seat}.json').read_text(encoding='utf8'))
        a=i/rate*meta['rate'];b=(i+window)/rate*meta['rate']
        gaps=sum(max(0,min(v['frames_before']+v['delta'],b)-max(v['frames_before'],a))
                 for v in meta['packet_anomalies'] if v['delta']>meta['rate']//100)
        out[seat]=dict(source_ms=65,channel='R',r=round(r,4),fit_gain=round(abs(gain),5),
                       residual_rms=round(residual,7),real_device_pct=round(100*(1-gaps/(b-a)),1))
    return out


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('room',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args()
    j=measure(a.room)
    a.output.write_text(json.dumps(j,ensure_ascii=False,indent=2),encoding='utf8')
    print(j)

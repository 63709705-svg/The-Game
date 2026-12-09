"""Describe where the 2D alert's first 200 ms are observable; this check does not change acceptance."""
from pathlib import Path
import argparse
import json
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from 四席音轨取证 import PREVIOUS
sys.path.insert(0,str(PREVIOUS))
from 核对四席混音 import match
from 逐耳复核 import decode_stereo


def inspect(folder):
    source=match.pcm(match.templates()[134299897][1])
    rows=json.loads((folder/'短提示同钟指纹.json').read_text(encoding='utf8'))
    result={}
    for seat,events in rows.items():
        e=next(v for v in events if v['kind']=='rescue_wait')
        x=decode_stereo(folder/f'P{seat}.flac')
        # Use initial source-selected windows and keep the original timing of the mixed clip.
        anchor=e['body']['windows'][0]['lag_ms']/1000
        matches=[]
        for offset_ms in range(0,200,25):
            offset=round(offset_ms*match.RATE/1000)
            n=round(.025*match.RATE)
            ref=source[offset:offset+n].astype(float);ref-=ref.mean()
            options=[]
            for channel in range(2):
                t=e['t']+anchor+offset/match.RATE
                center=round(t*match.RATE)
                h=round(.045*match.RATE)
                a=x[center-h:center+h+n,channel].astype(float)
                if len(a)<2*h+n:continue
                scores=np.correlate(a,ref,mode='valid')
                cs=np.r_[0,np.cumsum(a)];energy=np.r_[0,np.cumsum(a*a)]
                denom=np.maximum(1e-15,(energy[n:]-energy[:-n]-(cs[n:]-cs[:-n])**2/n)*np.dot(ref,ref))
                rs=np.abs(scores)/np.sqrt(denom)
                j=int(rs.argmax())
                options.append((rs[j],(j-h)*1000/match.RATE,channel))
            if options:
                r,delta,channel=max(options)
                matches.append(dict(source_ms=offset_ms,correlation=round(float(r),3),
                    lag_ms=round(anchor*1000+delta,2),shift_ms=round(delta,2),channel='LR'[channel]))
        result[seat]=dict(anchor_ms=round(anchor*1000,2),passages=matches)
    (folder/'开救起音连续性.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    for seat,r in result.items():print(seat,[(w['correlation'],w['shift_ms']) for w in r['passages']])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('room',type=Path)
    inspect(p.parse_args().room)

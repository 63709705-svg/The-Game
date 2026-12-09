"""Check device-packet gaps and background level without using the log as proof of audible sound."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from 四席音轨取证 import FFMPEG


def sample(folder):
    results=json.loads((folder/'四席波形结果.json').read_text(encoding='utf8'))
    devices={}
    for seat,t in results.items():
        meta=json.loads((folder/f'P{seat}.json').read_text(encoding='utf8'))
        raw=subprocess.run([FFMPEG,'-loglevel','error','-i',str(folder/f'P{seat}.flac'),'-f','s16le','pipe:1'],
                           capture_output=True,check=True).stdout
        y=np.frombuffer(raw,dtype='<i2').reshape(-1,2)
        valid=np.ones(y.shape[0],dtype=bool)
        for p in meta['packet_anomalies']:
            if p['delta']>meta['rate']//100:
                valid[p['frames_before']:p['frames_before']+p['delta']]=False
        def window(a,b):
            lo=max(0,int(np.rint(a*meta['rate'])));hi=min(len(y),int(np.rint(b*meta['rate'])))
            x=valid[lo:hi]
            if not len(x):return None
            sig=y[lo:hi][x].astype(np.float64)/32768
            rms=float(np.sqrt(np.mean(sig**2))) if len(sig) else 0
            return dict(real_pct=round(100*x.mean(),1),dbfs=round(20*np.log10(rms),1) if rms else None)
        devices[seat]=[]
        for e in t['priority']:
            c=e['t']
            devices[seat].append(dict(cue=e['kind'],token=e['token'],qpc_offset_seconds=c,r=e['r'],lag=e['lag_ms'],
                before=window(c-.35,c),expected_onset=window(c+.13,c+.48),search_interval=window(c-.08,c+.55),
                longer_interval=window(c+.10,c+1.20)))
    return devices


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args()
    j=sample(a.input)
    a.output.write_text(json.dumps(j,ensure_ascii=False,indent=2),encoding='utf8')
    for seat,items in j.items(): print(seat,[(e['cue'],e['expected_onset']) for e in items])

"""Use the same duration/threshold on both ears; compare outputs with wrong sounds and off-event controls."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from 核对四席混音 import HERE, FFMPEG, match, PRIORITY


def decode_stereo(path):
    raw=subprocess.run([FFMPEG,'-loglevel','error','-i',str(path),'-ar',str(match.RATE),'-ac','2',
                        '-f','f32le','pipe:1'],capture_output=True,check=True).stdout
    x=np.frombuffer(raw,dtype='<f4').reshape(-1,2)
    return np.concatenate((x[:1],x[1:]-.65*x[:-1]),axis=0)

def per_ear(audio,t,ref):
    trials=[]
    for channel in range(2):
        for shift in (0,.48):
            r,lag,runner=match.best_peak(audio[:,channel],t+shift,ref)
            trials.append((r,shift+lag,runner,channel))
    return max(trials)

def analysis(directory):
    refs={entry[0]:entry[2] for entry in match.templates().values() if entry[0] in PRIORITY}
    stages=json.loads((directory/'四席波形结果.json').read_text(encoding='utf8'))
    out={}
    for seat,j in stages.items():
        audio=decode_stereo(directory/f'P{seat}.flac')
        rows=[]
        for row in j['priority']:
            t,k=row['t'],row['kind']
            results={h:per_ear(audio,t,ex) for h,ex in refs.items()}
            r,lag,runner,ch=results[k]
            other=max(v[0] for h,v in results.items() if h!=k)
            controls=[per_ear(audio,t-d,refs[k])[0] for d in (1.3,2.1) if t-d>.1]
            rows.append(dict(kind=k,token=row['token'],lane='LR'[ch],r=round(r,3),lag_ms=round(lag*1000,1),
                runner=round(runner,3),wrong=round(other,3),off_event=[round(x,3) for x in controls],
                match=bool(r>=.46 and r-runner>.075 and r-other>.075 and (not controls or r-max(controls)>.075))))
        out[seat]=rows
        print(seat,[(x['kind'],x['r'],x['lag_ms'],x['match']) for x in rows],flush=True)
    (directory/'逐耳复核.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
if __name__=='__main__':
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument('run')
    analysis(HERE/arg.parse_args().run)

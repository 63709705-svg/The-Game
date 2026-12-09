"""Estimate candidate level/timing changes in the original mixtures. The native run decides acceptance."""
import json
from pathlib import Path
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from 核对三声同拍 import KINDS,pair,check,decode_stereo,match


def run(folder):
    events=json.loads((folder/'同拍三声时钟与波形.json').read_text(encoding='utf8'))
    data=pair.payloads()
    bank={k:decode_stereo(data[k]['path']) for k in KINDS}
    presets=[('原声',1,0),('追踪1.10',1.1,0),('追踪1.22',1.22,0),('追踪1.35',1.35,0),
             ('开救延后100ms',1,.1),('开救延后200ms',1,.2),('开救延后300ms',1,.3),
             ('开救延后100ms追踪1.22',1.22,.1),('开救延后200ms追踪1.22',1.22,.2),
             *[(f'开救延后{ms}ms',1,ms/1000) for ms in (400,450,500,550,600,650,700,750,800)]]
    results={}
    for seat,row in events.items():
        raw=decode_stereo(folder/f'P{seat}.flac').astype(float)
        times={k:v['t'] for k,v in row['analysis'].items()}
        begins={}
        for k,entry in row['analysis'].items():
            if entry['present']:at=entry['reconstructed_onset_track_s']
            else:
                hit=row['remove_other_sources'][k]['target'];assert hit['confirmed']
                at=entry['t']+np.median([w['lag_ms'] for w in hit['group']])/1000
            begins[k]=round(at*match.RATE)
        lo=min(begins.values());hi=max(begins[k]+len(bank[k]) for k in KINDS)
        matrix=np.zeros((hi-lo,6))
        for i,k in enumerate(KINDS):
            n=len(bank[k]);start=begins[k]-lo
            matrix[start:start+n,2*i:2*i+2]=bank[k]
        coef=np.linalg.lstsq(matrix,raw[lo:hi],rcond=1e-6)[0]
        estimated={k:(bank[k]@coef[i*2:i*2+2]) for i,k in enumerate(KINDS)}
        offsets={k:(v/match.RATE-times[k])*1000 for k,v in begins.items()}
        out={}
        for label,gain,delay in presets:
            modified=raw.copy()
            pos=begins['tracking'];v=estimated['tracking'];modified[pos:pos+len(v)]+=(gain-1)*v
            if delay:
                pos=begins['rescue_wait'];v=estimated['rescue_wait'];modified[pos:pos+len(v)]-=v
                pos+=round(delay*match.RATE);modified[pos:pos+len(v)]+=v
            checks={k:check(modified,times[k],data[k]['short']) for k in KINDS}
            out[label]={k:dict(n=h['coherent'],r=[g['r'] for g in h['group']],lag=[g['lag_ms'] for g in h['group']]) for k,h in checks.items()}
        for ms,gain in [(ms,g) for ms in (90,140,190,240,300,375,450,550,650) for g in (1,1.22,1.5)]:
            modified=raw.copy();offset=round(ms*match.RATE/1000)
            pos=begins['tracking'];v=estimated['tracking'];modified[pos:pos+len(v)]-=v
            modified[pos+offset:pos+offset+len(v)]+=gain*v
            reads={k:check(modified,times[k],data[k]['short']) for k in KINDS}
            out[f'追踪延后{ms}ms倍率{gain}']={k:dict(n=h['coherent'],r=[g['r'] for g in h['group']],lag=[g['lag_ms'] for g in h['group']]) for k,h in reads.items()}
        for db in (.6,.7,.8,.9):
            modified=raw.copy();pos=begins['rescue_wait'];v=estimated['rescue_wait']
            modified[pos:pos+len(v)]+=(db-1)*v
            reads={k:check(modified,times[k],data[k]['short']) for k in KINDS}
            out[f'开救倍率{db}']={k:dict(n=h['coherent'],r=[g['r'] for g in h['group']],lag=[g['lag_ms'] for g in h['group']]) for k,h in reads.items()}
        levels={}
        for k in KINDS:
            original=bank[k][:round(.55*match.RATE)]
            predicted=estimated[k][:len(original)]
            levels[k]=dict(relative_gain=round(float(np.sqrt(np.mean(predicted**2)/np.mean(original**2))),5),
                           first_550ms_rms=round(float(np.sqrt(np.mean(predicted**2))),6))
        results[seat]=dict(position_ms=offsets,fitted_levels=levels,cases=out)
        print(seat,[(label,tuple(v[k]['n'] for k in KINDS)) for label,v in out.items()],flush=True)
    (folder/'实测混音候选近似.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':run(Path(sys.argv[1]))

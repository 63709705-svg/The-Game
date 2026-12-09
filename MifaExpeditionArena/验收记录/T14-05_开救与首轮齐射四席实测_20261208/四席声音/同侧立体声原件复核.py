"""Match original source L→recorded L and R→R, with the previously frozen passage choices/thresholds."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from 四席音轨取证 import PREVIOUS
sys.path.insert(0,str(PREVIOUS))
from 核对四席混音 import PRIORITY, match
from 逐耳复核 import decode_stereo
from 复核短提示音指纹 import reference_windows


def templates():
    result={}
    for kind,path,long_preselected in match.templates().values():
        if kind not in PRIORITY:continue
        stereo=decode_stereo(path)
        mono=match.pcm(path)
        selected=reference_windows(mono)
        def same_ear(choices,ch):
            parts=[]
            for offset,mono_ref in choices:
                ref=stereo[offset:offset+len(mono_ref),ch].astype(float)
                assert len(ref)==len(mono_ref)
                ref-=ref.mean()
                parts.append((offset,ref))
            return parts
        result[kind]={'short':[same_ear(selected,ch) for ch in (0,1)],
                      'long':[same_ear(long_preselected,ch) for ch in (0,1)],
                      'lr':float(np.corrcoef(stereo.T)[0,1])}
    return result


def scores(track,t,ref):
    ears=[]
    for ch in range(2):
        x=track[:,ch]
        r,lag,runner=match.best_peak(x,t,ref['long'][ch])
        long=dict(r=round(r,4),lag_ms=round(lag*1000,2),runner=round(runner,4),
                  match=bool(r>=.46 and r-runner>.075))
        passages=[]
        for offset,source in ref['short'][ch]:
            hits=[]
            for shift in (0,.49):
                r,lag,runner=match.best_peak(x,t+shift,[(offset,source)])
                hits.append((r,1000*(lag+shift),runner))
            r,lag,runner=max(hits)
            passages.append(dict(source_ms=round(1000*offset/match.RATE,2),r=round(r,4),
                                 lag_ms=round(lag,2),runner=round(runner,4)))
        good=[p for p in passages if p['r']>=.46 and p['r']-p['runner']>.075]
        candidates=[[p for p in good if abs(p['lag_ms']-q['lag_ms'])<=2] for q in good]
        group=max(candidates,key=lambda g:(len(g),sum(v['r'] for v in g)),default=[])
        ears.append(dict(ear='LR'[ch],long=long,coherent=len(group),group=group,passages=passages))
    return ears


def analyze(folder,destination):
    refs=templates()
    source=json.loads((folder/'四席波形结果.json').read_text(encoding='utf8'))
    records={}
    for seat,j in source.items():
        audio=decode_stereo(folder/f'P{seat}.flac')
        events=[]
        # Sample only the requested first event for each cue, precluding a later barrage control.
        for kind in ('rescue_wait','barrage'):
            e=next(x for x in j['priority'] if x['kind']==kind)
            t=e['t']
            target=scores(audio,t,refs[kind])
            wrong={key:scores(audio,t,ref) for key,ref in refs.items() if key!=kind}
            early=scores(audio,t-1.4,refs[kind]) if t>1.5 else []
            wrong_short=max(v['coherent'] for m in wrong.values() for v in m)
            early_short=max((v['coherent'] for v in early),default=0)
            good_short=max(v['coherent'] for v in target)>=2 and max(wrong_short,early_short)<2
            wrong_r=max(v['long']['r'] for m in wrong.values() for v in m)
            early_r=max((v['long']['r'] for v in early),default=0)
            good_long=any(v['long']['match'] and v['long']['r']-max(wrong_r,early_r)>.075 for v in target)
            events.append(dict(kind=kind,token=e['token'],t=t,target=target,wrong=wrong,early=early,
                               wrong_short=wrong_short,early_short=early_short,wrong_r=wrong_r,early_r=early_r,
                               short_confirmed=bool(good_short),long_confirmed=bool(good_long),passed=bool(good_short or good_long)))
        records[seat]=events
        print(folder.name[:8],seat,[(x['kind'],[v['coherent'] for v in x['target']],
            [v['long']['r'] for v in x['target']],x['passed'])for x in events],flush=True)
    report={'source_channel_correlation':{k:round(ref['lr'],4) for k,ref in refs.items()},'seats':records}
    destination.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('room',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();analyze(a.room,a.output)

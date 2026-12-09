"""Search a cue's body on its native clock as an independent check when onset is masked."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from 核对四席混音 import HERE, PRIORITY, match, loop_phase_scores
from 复核营地余音 import chains


def run(folder):
    sources={v[0]:match.pcm(v[1]) for v in match.templates().values() if v[0] in PRIORITY}
    j=json.loads((folder/'四席波形结果.json').read_text(encoding='utf8'))
    report={}
    for seat,previous in j.items():
        audio=match.pcm(folder/f'P{seat}.flac')
        cues=[]
        for e in previous['priority']:
            kind,t=e['kind'],e['t']
            scores={}
            for name,ref in sources.items():
                rows=loop_phase_scores(audio,ref,t+.1,min(t+1.7,t+.9+len(ref)/match.RATE))
                found=chains(rows,len(ref)/match.RATE)
                # A natural one-shot must start in the native call's time neighborhood.
                scores[name]=[dict(chain=s,lag=round(s['start']-t-s['source'],4)) for s in found
                              if -.08<=s['start']-t-s['source']<=1.05]
            ref=sources[kind]
            negative=chains(loop_phase_scores(audio,ref,max(0,t-1.8),max(0,t-.25)),len(ref)/match.RATE)
            row=dict(kind=kind,token=e['token'],t=t,old_onset_match=e['match'],by_source=scores,off_event=negative)
            cues.append(row)
        report[seat]=cues
        print(seat,[(e['kind'],[(q['chain']['windows'],q['chain']['r_max'],q['lag'])for q in e['by_source'][e['kind']]]) for e in cues],flush=True)
    (folder/'关键提示全段.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('run')
    run(HERE/p.parse_args().run)

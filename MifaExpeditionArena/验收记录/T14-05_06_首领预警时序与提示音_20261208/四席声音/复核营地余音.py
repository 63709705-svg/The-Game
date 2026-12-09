"""Resolve source phase and continuous matches; an isolated correlation peak is insufficient."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from 核对四席混音 import HERE, compact_wave, match, native_events, loop_phase_scores


def chains(rows,period):
    found=[]
    for w in rows:
        if w['r']<.46 or w['gain']<.005:continue
        if found:
            last=found[-1][-1]
            advance=(w['phase']-last['phase'])%period
            step=w['t']-last['t']
            if abs(advance-step)<.018 and abs(step-.1)<.005:
                found[-1].append(w)
                continue
        found.append([w])
    return [dict(start=r[0]['t'],end=round(r[-1]['t']+.18,3),source=r[0]['phase'],
                 last_source=r[-1]['phase'],windows=len(r),r_min=min(v['r'] for v in r),r_max=max(v['r'] for v in r),
                 gain_median=round(float(np.median([v['gain'] for v in r])),4),
                 rms_max=max(v['rms'] for v in r)) for r in found if len(r)>=2]


def analyze(folder):
    refs=match.templates()
    originals={k:match.pcm(v[1]) for k,v in refs.items()}
    loop,win=originals[134299896],originals[134299901]
    cross={}
    for key,x in originals.items():
        if key==134299896:continue
        rows=loop_phase_scores(x,loop,0,len(x)/match.RATE)
        cross[refs[key][0]]=round(max((w['r'] for w in rows),default=0),4)
    report={'reference_vs_vortex':cross,'seats':{}}
    tracks=json.loads((folder/'进程绑定.json').read_text(encoding='utf8'))['seats']
    for seat in tracks:
        if not (folder/f'P{seat}.flac').exists(): continue
        audio=match.pcm(folder/f'P{seat}.flac')
        meta=json.loads((folder/f'P{seat}.json').read_text(encoding='utf8'))
        events=native_events(folder,int(seat),meta['first_qpc'])
        def get(kind,value,key):
            return next((e['t'] for e in events if e['source_event']==kind and e.get(key)==value),None)
        camp=get('ART_AUDIO_STATE','fresh_camp','phase')
        before=get('ART_AUDIO_STATE','before_victory','phase')
        win_at=get('FEEDBACK_AUDIO','result_win','kind')
        stop=get('FEEDBACK_CLEAR','round_ended','reason')
        if camp is None:continue
        warp=meta['length']-(meta['last_packet_qpc']-meta['first_qpc'])
        def search(data,ref,t1,t2):
            rows=loop_phase_scores(data,ref,t1,t2)
            summary=chains(rows,len(ref)/match.RATE)
            return dict(segments=summary,rows=rows)
        ret=dict(camp=camp,stop=stop,before=before,win=win_at,total=meta['length'],
                 end_minus_last_packet_ms=round(1000*warp,1))
        ret['active']=search(audio,loop,max(0,stop-1.3),stop)
        ret['return']=search(audio,loop,camp+.05,min(meta['length'],camp+8))
        ret['win_output']=search(audio,win,max(0,win_at-.5),min(meta['length'],win_at+7)) if win_at is not None else None
        ret['pre_room_control']=search(audio,loop,0,min(3,max(0,camp-10)))
        report['seats'][seat]=ret
    (folder/'营地逐窗相位.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    for k,v in report['seats'].items():
        print(k,'active',len(v['active']['segments']),'camp',[(round(x['start']-v['camp'],2),round(x['end']-v['camp'],2),x['r_max']) for x in v['return']['segments']],
              'result',[(round(x['start']-v['win']-x['source'],2),x['windows'],x['r_max']) for x in (v['win_output'] or {}).get('segments',[])])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    analyze(HERE/parser.parse_args().run)

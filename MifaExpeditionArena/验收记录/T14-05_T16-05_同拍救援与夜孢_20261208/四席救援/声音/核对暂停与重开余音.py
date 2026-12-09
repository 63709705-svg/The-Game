"""Check real device audio for replayed cue heads and coherent continuing source phases after lifecycle boundaries."""
import argparse
import json
from pathlib import Path
import sys
import subprocess
import wave
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from 核对三声同拍 import KINDS,journal,pair,match,decode_stereo,check,coverage
from 核对四席混音 import loop_phase_scores
from 复核营地余音 import chains


def scan(audio,stereo,meta,start,end,name,source,data):
    # A phase may continue into this interval even when the original onset occurred earlier.
    windows=loop_phase_scores(audio,source,start,end)
    for row in windows:
        row['actual_device_pct']=coverage(meta,row['t'],row['t']+.18)
    continuing=chains(windows,len(source)/match.RATE)
    # Also detect distinct replays of the short, front-loaded rescue alert. Retain only onsets in this interval.
    replays=[]
    if name in KINDS:
        for t in np.arange(max(.1,start-.45),end,.7):
            hit=check(stereo,float(t),data[name]['short'])
            if hit['confirmed']:
                onset=float(t)+float(np.median([v['lag_ms'] for v in hit['group']]))/1000
                if start<=onset<end and not any(abs(r['t']-onset)<.003 for r in replays):
                    replays.append(dict(t=round(onset,5),body=hit))
    return dict(checked_windows=len(windows),r_max=max((v['r'] for v in windows),default=None),
                device_pct=coverage(meta,start,end),continuing=continuing,replayed_heads=replays,windows=windows)


def inspect(folder,spans):
    result={};rows=journal(folder);data=pair.payloads()
    originals=match.templates()
    refs={k:match.pcm(v['path']) for k,v in data.items() if k in KINDS}
    refs['vortex']=match.pcm(originals[134299896][1])
    for seat,items in rows.items():
        meta=json.loads((folder/f'P{seat}.json').read_text(encoding='utf8'))
        audio=match.pcm(folder/f'P{seat}.flac');stereo=decode_stereo(folder/f'P{seat}.flac')
        pcm=subprocess.run([pair.FFMPEG,'-v','error','-i',str(folder/f'P{seat}.flac'),'-f','s16le','pipe:1'],
                           capture_output=True,check=True).stdout
        out={}
        for label,(initial,final) in spans.items():
            def marker(phase):
                return next(r for r in items if r.get('phase')==phase and any(k in r for k in ('audio_qpc_ns','time_ns','qpc_ns')))
            begin,end_mark=marker(initial),marker(final)
            a,b=[pair.stamp(e)/1e9-meta['first_qpc'] for e in (begin,end_mark)]
            assert 0<=a<b<meta['length']
            entry=dict(start_qpc_ns=pair.stamp(begin),end_qpc_ns=pair.stamp(end_mark),seconds=round(b-a,4),
                       begin_marker=begin,end_marker=end_mark,signals={})
            path=folder/'原声节选'/f'P{seat}_{label}.wav'
            path.parent.mkdir(exist_ok=True);i,j=[round(t*meta['rate']) for t in (a,b)]
            with wave.open(str(path),'wb') as w:
                w.setparams((2,2,meta['rate'],0,'NONE','not compressed'));w.writeframes(pcm[4*i:4*j])
            entry['clip']=path.relative_to(folder).as_posix()
            for name,ref in refs.items():
                entry['signals'][name]=scan(audio,stereo,meta,a,b,name,ref,data)
            out[label]=entry
            print('P'+seat,label,round(b-a,2),[(k,len(v['continuing']),len(v['replayed_heads']),v['device_pct'])
                   for k,v in entry['signals'].items()],flush=True)
        # Validate the vortex template against real battle output in this same process and room.
        # Seek a complete source phase just before each fresh/renewed instance is retired.
        loops=[]
        for i,e in enumerate(items):
            if e.get('source_event')!='FEEDBACK_AUDIO' or e.get('kind')!='vortex' or e.get('native')!='1':continue
            stop=next((q for q in items[i+1:] if q.get('source_event')=='FEEDBACK_STOP' and q.get('kind')=='vortex'
                       and q.get('token')==e['token']),None)
            if not stop:continue
            a=pair.stamp(e)/1e9-meta['first_qpc'];b=pair.stamp(stop)/1e9-meta['first_qpc']
            if a<0 or b>meta['length'] or b-a<.44:continue
            part=scan(audio,stereo,meta,a,min(b,a+1.6),'vortex',refs['vortex'],data)
            loops.append(dict(token=e['token'],start=a,stop=b,reason=stop['reason'],r_max=part['r_max'],
                              continuing=part['continuing'],device_pct=part['device_pct']))
        out['battle_vortex_controls']=loops
        result[seat]=out
    (folder/'暂停与重开逐窗实声.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('folder',type=Path)
    p.add_argument('--span',action='append',nargs=3,metavar=('LABEL','START_PHASE','END_PHASE'),required=True)
    a=p.parse_args();inspect(a.folder,{v[0]:v[1:] for v in a.span})

"""Reuse the preceding review's PID binding, WASAPI recorder and unchanged source-match rules."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import sys
import time

HERE=Path(__file__).resolve().parent
PREVIOUS=HERE.parents[1]/'T14-05_06_首领预警时序与提示音_20261208/四席声音'
sys.path.insert(0,str(PREVIOUS))
from 四席进程回录 import capture
from 核对四席混音 import analyze, FFMPEG
from 复核短提示音指纹 import main as short_matches
from 复核关键提示全段 import run as body_matches


def record(logs,seats):
    if not re.fullmatch('[0-9a-f]{32}',logs.name):raise ValueError('Requires one specified native room ID')
    output=HERE/logs.name
    with ThreadPoolExecutor(max_workers=len(seats)) as pool:
        jobs=[pool.submit(capture,logs,output/f'P{seat}绑定',{seat}) for seat in seats]
        for job in jobs:job.result()
    merged,journal={},[]
    for s in seats:
        d=output/f'P{s}绑定'
        m=json.loads((d/'进程绑定.json').read_text(encoding='utf8'))
        for seat,item in m['seats'].items():merged[seat]=dict(**item,raw=m['raw'])
        journal.extend((d/'录音事件.jsonl').read_text(encoding='utf8').splitlines())
    (output/'进程绑定.json').write_text(json.dumps(dict(run=logs.name,seats=merged),ensure_ascii=False,indent=2),encoding='utf8')
    (output/'录音事件.jsonl').write_text('\n'.join(journal)+'\n',encoding='utf8')


def clips(d):
    import subprocess
    import wave
    j=json.loads((d/'四席波形结果.json').read_text(encoding='utf8'))
    out=d/'原声节选'
    out.mkdir(exist_ok=True)
    index=[]
    for seat,v in j.items():
        a=subprocess.run([FFMPEG,'-loglevel','error','-i',str(d/f'P{seat}.flac'),'-f','s16le','pipe:1'],
                         capture_output=True,check=True).stdout
        seen=set()
        for cue in v['priority']:
            key=cue['kind']
            if key not in ('rescue_wait','barrage'):continue
            round_token=cue['token'].split('.')[0]
            if (round_token,key) in seen:continue
            seen.add((round_token,key))
            pos=cue['t']
            name={'rescue_wait':'救援开始','barrage':'首轮齐射'}[key]
            p=out/f'P{seat}_{round_token}_{name}.wav'
            start=max(0,round((pos-.7)*44100));end=min(len(a)//4,round((pos+2.0)*44100))
            with wave.open(str(p),'wb') as w:
                w.setparams((2,2,44100,0,'NONE','not compressed'));w.writeframes(a[start*4:end*4])
            index.append(dict(seat=seat,cue=key,token=cue['token'],from_sec=start/44100,to_sec=end/44100,file=p.name))
    (out/'时间索引.json').write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('operation',choices=('record','record-next','decode','match','clips'))
    p.add_argument('room')
    p.add_argument('--seats',nargs='+',type=int,choices=(1,2,3,4),default=[1,2,3,4])
    a=p.parse_args()
    if a.operation=='record-next':
        logroot=Path(a.room)
        if logroot.name!='.log' or not any(re.fullmatch(r'MifaTeamCues(?:Repeat|Volume|Hold)?-\d+',part) for part in logroot.parts):
            raise ValueError('specify the designated new isolated test map')
        earliest=time.time()-15
        until=time.monotonic()+600
        while time.monotonic()<until:
            tickets=[f for f in logroot.glob('*/editor-access-*-p*.txt')
                     if re.fullmatch('[0-9a-f]{32}',f.parent.name) and f.stat().st_mtime>=earliest]
            if tickets:
                run=max(tickets,key=lambda f:f.stat().st_mtime).parent
                print('New isolated room',run,flush=True)
                record(run,sorted(set(a.seats)))
                break
            time.sleep(.15)
        else: raise TimeoutError('No new room opened in the specified project')
    if a.operation=='record': record(Path(a.room),sorted(set(a.seats)))
    if a.operation=='decode': analyze(HERE/a.room)
    if a.operation=='match':short_matches(HERE/a.room);body_matches(HERE/a.room)
    if a.operation=='clips':clips(HERE/a.room)

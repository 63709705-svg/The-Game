"""Export unmodified stereo samples from one seat, with a matching time index for listening."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import wave


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room')
    parser.add_argument('--seat',type=int,default=1)
    args=parser.parse_args()
    root=Path(__file__).resolve().parent/args.room
    result=json.loads((root/'四席波形结果.json').read_text(encoding='utf-8'))[str(args.seat)]
    ff=shutil.which('ffmpeg') or 'C:/Program Files (x86)/EVCapture/ffmpeg.exe'
    source=root/f'P{args.seat}.flac'
    args_decode=[ff,'-loglevel','error','-i',str(source),'-f','s16le','pipe:1']
    pcm=subprocess.run(args_decode,capture_output=True,check=True).stdout
    out=root/'原声节选'
    out.mkdir(exist_ok=True)
    keynames={'rescue_wait':'救援开始','rescue_done':'救援完成','barrage':'首领齐射','tracking':'首领追踪'}
    segments=[]
    for kind,label in keynames.items():
        e=next((cue for cue in result['priority'] if cue['kind']==kind),None)
        if e: segments.append((label,e['t']-.55,e['t']+(3.1 if kind=='rescue_done' else 1.9)))
    e=next((item for item in result['cleanups'] if item.get('phase')=='before_victory'),None)
    camp=next((item for item in result['cleanups'] if item.get('phase')=='fresh_camp'),None)
    if e and camp: segments.append(('胜利清场与回营',e['t']-.55,camp['t']+3.0))
    index=[]
    for label,a,b in segments:
        a=max(0,round(a*44100))
        b=min(len(pcm)//4,round(b*44100))
        filename=f'P{args.seat}_{label}.wav'
        with wave.open(str(out/filename),'wb') as wav:
            wav.setparams((2,2,44100,0,'NONE','not compressed'))
            wav.writeframes(pcm[4*a:4*b])
        index.append(dict(file=filename,from_seconds=round(a/44100,6),to_seconds=round(b/44100,6)))
    (out/f'P{args.seat}_时间索引.json').write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()

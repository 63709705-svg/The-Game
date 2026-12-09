"""Encode a native expedition recording and retain the matching gameplay log."""
import argparse
import shutil
import subprocess
from pathlib import Path
import re
import json

from PIL import Image
from run_check import finished_png

def extract_milestones(log, captures, dest, title):
    prefix=f"pace_{log.parent.name}_"
    current=None
    frames={}
    titles={}
    for line in log.read_text(encoding="utf-8-sig",errors="replace").splitlines():
        fields=dict(re.findall(r"(\w+)=([^\s]+)",line))
        event=fields.get("event")
        if event=="CHOICE_OPEN":
            current=fields["batch"]
        elif event=="CHOICE_CLOSE" and fields["batch"]==current:
            current=None
        elif event=="PACE_FRAME" and fields["phase"]=="choice" and current:
            frames.setdefault(current,[]).append(int(fields["frame"]))
        elif event=="ATTUNE_APPLIED" and fields["spell"]=="SP_003":
            titles[fields["batch"]]="首次调律" if fields["node"]=="7" else "第二次调律"
        elif event=="CHOICE_OFFER" and fields.get("kind")=="imprint":
            titles[fields["batch"]]="事件刻印"
    for batch,name in titles.items():
        choices=frames.get(batch,[])
        candidates=[captures/(prefix+f"f{n:05d}.png") for n in reversed(choices)]
        src=next((p for p in candidates if finished_png(p)),None)
        if src:
            shutil.copy2(src,dest/(title+"_"+name+".png"))
    finish=captures/(prefix+"finish.png")
    if finished_png(finish):
        shutil.copy2(finish,dest/(title+"_首领交接.png"))

def encode(log, captures, dest, title):
    dest.mkdir(parents=True, exist_ok=True)
    run_id = log.parent.name
    prefix = f"pace_{run_id}_"
    pattern = re.compile(r"\bevent=PACE_FRAME frame=(\d+) control=(\d+) battle=(\d+) phase=(\w+)")
    rows = [tuple(int(v) if k<3 else v for k,v in enumerate(match.groups()))
            for match in pattern.finditer(log.read_text(encoding="utf-8",errors="replace"))]
    if not rows or [r[0] for r in rows] != list(range(1,len(rows)+1)):
        raise ValueError("Missing captured frame records")
    # Y3 accepts a single screen request per rendering frame. If a card and the
    # rolling recorder coincide, its full-size snapshot is the same instant.
    frames = {int(p.stem[-5:]):p for p in captures.glob(prefix+"f?????.png") if p.stem[-5:].isdigit()}
    absent=[n for n,_,_,_ in rows if n not in frames or not finished_png(frames[n])]
    if len(absent) > len(rows)*.02:
        raise ValueError(f"Too many unrendered frames: {absent}")
    video = dest/(title+"（4倍速）.mp4")
    sample=next(iter(frames.values()))
    with Image.open(sample) as im: size=im.size
    cmd=["ffmpeg","-hide_banner","-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24",
         "-s",f"{size[0]}x{size[1]}","-r","8","-i","-","-vf","pad=ceil(iw/2)*2:ceil(ih/2)*2,fps=24",
         "-frames:v",str(len(rows)*3),
         "-c:v","libx264","-preset","veryfast","-crf","19","-pix_fmt","yuv420p","-movflags","+faststart",str(video)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        previous=None
        for n,_,_,_ in rows:
            if n not in absent:
                with Image.open(frames[n]) as im: previous=im.convert("RGB").tobytes()
            if previous is None: raise ValueError("Missing first captured frame")
            proc.stdin.write(previous)
        # Older fps filters need the next slot's timestamp to emit all three
        # copies of the last 8 Hz sample. The output is capped at its true end.
        proc.stdin.write(previous)
        proc.stdin.close()
        if proc.wait(): raise RuntimeError("ffmpeg encoding failed")
    duration=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(video)],text=True))
    if abs(duration-len(rows)/8)>.05: raise ValueError("Video duration mismatch")
    shutil.copy2(log,dest/(title+".log"))
    extract_milestones(log,captures,dest,title)
    info={"run":run_id,"expected_samples":len(rows),"held_previous_frame":absent,
          "sampled_control_seconds":0.5,"playback_multiplier":4,"duration":duration,"video":video.name}
    (dest/(title+"_回放索引.json")).write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding="utf-8")
    return info

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("title")
    parser.add_argument("--captures",type=Path,default=Path("E:/Program Files/y3/games/2.0/game/LocalData/MifaArenaCaptures"))
    args=parser.parse_args()
    print(json.dumps(encode(args.log,args.captures,args.output,args.title),ensure_ascii=False))

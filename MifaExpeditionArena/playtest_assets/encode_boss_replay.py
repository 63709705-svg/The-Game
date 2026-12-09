"""Join the recorded eight-minute expedition (4×) and the boss through settlement (1×)."""
import argparse
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

import numpy as np
from PIL import Image, ImageOps

from run_check import finished_png
from verify_build import events, load, require


def mix_native_cues(rows,frames,prelude,total,work,video):
    """Reconstruct the boss warnings using this room's event times and original sound files."""
    pack=Path(__file__).resolve().parent/"boss_attack_audio"
    config=json.loads((pack/"manifest.json").read_text(encoding="utf-8"))
    files={"tracking":"comfx_devil_start","barrage":"comfx_stone_land"}
    sounds={};sources={};result=[]
    rate=48000
    mixed=np.zeros((math.ceil(total*rate),2),dtype=np.float32)
    for kind,stem in files.items():
        source,=list(pack.rglob(stem+".ogg"))
        asset=source.read_bytes()
        proof=config["files"][source.relative_to(pack).as_posix()]
        require(hashlib.md5(asset).hexdigest()==proof[0] and len(asset)==proof[1],"Original warning audio changed")
        decoded=subprocess.check_output(["ffmpeg","-v","error","-i",str(source),"-f","f32le","-ar",str(rate),
                                         "-ac","2","-"])
        sounds[kind]=np.frombuffer(decoded,"<f4").reshape((-1,2))
        sources[kind]=source.relative_to(pack).as_posix()
    # The first requested frame starts at replay zero after four control ticks.
    # Use the preceding capture to retain any paused control slots.
    for cue in events(rows,"BOSS_ATTACK_CUE",viewer=1):
        preceding=[f for f in frames if f["_index"]<=cue["_index"]]
        if preceding:
            f=preceding[-1]
            time=(int(f["control"])-4+max(0,min(4,int(cue["tick"])-int(f["battle"]))))/20
        else:
            time=0
        seconds=prelude+time
        start=round(seconds*rate)
        kind=cue["kind"]
        piece=sounds[kind][:len(mixed)-start]
        mixed[start:start+len(piece)]+=piece*.65
        sound_object={"barrage":134299890,"tracking":134299891}[kind]
        source_id={"barrage":100026,"tracking":100007}[kind]
        require(int(cue["sound"])==sound_object and cue["native"]=="1" and cue["path"]=="3d",
                "Delivery capture lacks the production 3D SoundEntity")
        result.append({"kind":kind,"sound_object_id":sound_object,"source_asset_id":source_id,"tick":int(cue["tick"]),
                       "group":int(cue["group"]),"replay_second":round(seconds,3),"native_handle":cue["native"]=="1"})
    require(result and np.max(np.abs(mixed))>.01,"Warning soundtrack is empty")
    with wave.open(str(work/"cues.wav"),"wb") as output:
        output.setparams((2,2,rate,0,"NONE","not compressed"))
        output.writeframes((np.clip(mixed,-1,1)*32767).astype("<i2").tobytes())
    final=work/"full_sound.mp4"
    subprocess.run(["ffmpeg","-v","error","-y","-i",str(video),"-i",str(work/"cues.wav"),
                    "-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac","-b:a","160k",
                    "-movflags","+faststart",str(final)],check=True)
    track=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","a:0","-show_entries",
        "stream=codec_name,channels,duration","-of","json",str(final)],text=True))["streams"][0]
    require(track["codec_name"]=="aac" and int(track["channels"])==2 and abs(float(track["duration"])-total)<.1,
            "Reconstructed warning audio track has incorrect duration or channels")
    return final,{"provenance":"按本局原生日志同步合成两条预警音；未录制系统混音。","source_files":sources,
                  "sample_rate":rate,"cue_events":result}


def encode_segment(records, prefix, directory, output, size, input_fps, sample_ticks):
    require(records and [int(r["frame"]) for r in records]==list(range(1,len(records)+1)),
            f"Missing or out-of-order {prefix} frame requests")
    require(all(int(b["control"])-int(a["control"])==sample_ticks for a,b in zip(records,records[1:])),
            f"Irregular {prefix} capture timestamps")
    available={}
    for r in records:
        n=int(r["frame"])
        file=directory/(prefix+f"_f{n:05d}.png")
        if finished_png(file): available[n]=file
    require(available, f"No complete native PNGs for {prefix}")
    cmd=["ffmpeg","-hide_banner","-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24",
         "-s",f"{size[0]}x{size[1]}","-r",str(input_fps),"-i","-","-vf","fps=24",
         "-c:v","libx264","-preset","veryfast","-crf","19","-pix_fmt","yuv420p",
         "-video_track_timescale","24000","-movflags","+faststart",str(output)]
    substitutions={}
    previous=None
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        for row in records:
            n=int(row["frame"])
            if n in available:
                current=n
            else:
                current=previous or min(available)
                substitutions[n]=current
            if n in available or previous is None:
                with Image.open(available[current]) as im:
                    # Native screens use the same HUD proportions. Preserve the full
                    # frame when the engine rounds a requested resolution differently.
                    frame=im.convert("RGB")
                    if frame.size!=size: frame=ImageOps.pad(frame,size,color="black")
                    pixels=frame.tobytes()
            proc.stdin.write(pixels)
            previous=current
        proc.stdin.close()
        require(proc.wait()==0,f"Video encoder failed for {prefix}")
    phases={}
    for row in records:
        phase=row.get("phase","unknown")
        entry=phases.setdefault(phase,{"first":int(row["frame"]),"last":0,"captured":0})
        entry["last"]=int(row["frame"])
        if int(row["frame"]) in available: entry["captured"]+=1
    return {"sample_slots":len(records),"complete_native_frames":len(available),
            "control_ticks_per_sample":sample_ticks,"input_fps":input_fps,
            "speed_multiplier":input_fps*sample_ticks/20,"expected_seconds":len(records)/input_fps,
            "first_battle_tick":int(records[0]["battle"]),"last_battle_tick":int(records[-1]["battle"]),
            "phases":phases,"substitutions":substitutions}


def encode(log,captures,dest):
    rows=load(log,"BOSS")
    run_id=rows[0]["run"]
    require(rows[0]["client"]=="1","Supply the first client's native log")
    traversal=events(rows,"PACE_FRAME")
    fight=events(rows,"BOSS_FRAME")
    require(traversal and fight and int(traversal[0]["battle"])<=20 and
            int(traversal[-1]["battle"])>=9580 and fight[-1]["phase"]=="result",
            "The two streams must cover ordinary play and the result screen")
    dest.mkdir(parents=True,exist_ok=True)
    target=dest/"八分钟远征与首领完整实机.mp4"
    sample=next(p for p in captures.glob("boss_"+run_id+"_f?????.png") if finished_png(p))
    with Image.open(sample) as im: size=tuple(n+n%2 for n in im.size)
    with tempfile.TemporaryDirectory(prefix="mifa_boss_video_") as tmp:
        work=Path(tmp)
        pre=encode_segment(traversal,"pace_"+run_id,captures,work/"field.mp4",size,8,10)
        boss=encode_segment(fight,"boss_"+run_id,captures,work/"fight.mp4",size,5,4)
        (work/"segments.txt").write_text("file field.mp4\nfile fight.mp4\n",encoding="ascii")
        subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-f","concat","-safe","1",
                        "-i","segments.txt","-c","copy","-movflags","+faststart","full.mp4"],
                       cwd=work,check=True)
        encoded=work/"full.mp4"
        proof=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0",
            "-count_frames","-show_entries","stream=width,height,avg_frame_rate,duration,nb_read_frames",
            "-of","json",str(encoded)],text=True))["streams"][0]
        duration=float(proof["duration"])
        require(abs(duration-pre["expected_seconds"]-boss["expected_seconds"])<.12
                and abs(int(proof["nb_read_frames"])-duration*24)<=1 and
                abs(float(Fraction(proof["avg_frame_rate"]))-24)<.02,"Joined video duration/frame count mismatch")
        encoded,audio=mix_native_cues(rows,fight,pre["expected_seconds"],duration,work,encoded)
        shutil.copy2(encoded,target)
    with target.open("rb") as stream: digest=hashlib.file_digest(stream,"sha256").hexdigest()
    result={"run":run_id,"video":target.name,"resolution":list(size),"encoded_frames":int(proof["nb_read_frames"]),
            "duration_seconds":duration,"sha256":digest,"expedition":pre,"boss":boss,"audio":audio}
    (dest/"完整实机回放索引.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log",type=Path)
    parser.add_argument("dest",type=Path)
    parser.add_argument("--captures",type=Path,
        default=Path("E:/Program Files/y3/games/2.0/game/LocalData/MifaArenaCaptures"))
    args=parser.parse_args()
    print(json.dumps(encode(args.log,args.captures,args.dest),ensure_ascii=False,indent=2))

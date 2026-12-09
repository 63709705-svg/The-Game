"""Match the original UI cue in a single-process recording and measure its post-stop tail."""
import argparse
import ctypes as ct
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
import wave
import numpy as np


HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
SOURCE=next((PROJECT/"playtest_assets/feedback_audio").rglob("ui_levelup.ogg"))
DECODER=Path("C:/Program Files/Unity2020/Editor/Data/Tools/FSBTool/x64/libvorbisfile64.dll")
RATE=11025
ARMS=("natural","direct_true","direct_false","sdk_true")


def decode(source,dll_path):
    with os.add_dll_directory(str(dll_path.parent)):
        lib=ct.CDLL(str(dll_path))
    pointer=ct.c_void_p
    for name,restype,args in (
        ("ov_fopen",ct.c_int,[ct.c_char_p,pointer]),
        ("ov_read",ct.c_long,[pointer,pointer,ct.c_int,ct.c_int,ct.c_int,ct.c_int,ct.POINTER(ct.c_int)]),
        ("ov_clear",ct.c_int,[pointer])):
        fn=getattr(lib,name); fn.restype=restype; fn.argtypes=args
    if hashlib.sha256(source.read_bytes()).hexdigest()!="6b36918730701429ad2d97e0a1e88b15dc468685f3e4b640e17c174edbdb07ae":
        raise ValueError("Unexpected original cue")
    # Request the Windows short path for the decoder's narrow file API.
    short=ct.create_unicode_buffer(32768)
    n=ct.windll.kernel32.GetShortPathNameW(str(source),short,len(short))
    path=short.value if 0<n<len(short) else str(source)
    stream=ct.create_string_buffer(16384)
    if lib.ov_fopen(path.encode("mbcs"),stream):
        raise ValueError(f"Vorbis decoder could not open {source}")
    chunks=[]
    try:
        buf=ct.create_string_buffer(8192)
        channel=ct.c_int()
        while True:
            n=lib.ov_read(stream,buf,len(buf),0,2,1,ct.byref(channel))
            if not n:break
            if n<0:raise ValueError(f"Vorbis read error {n}")
            chunks.append(buf.raw[:n])
    finally:
        lib.ov_clear(stream)
    signal=np.frombuffer(b"".join(chunks),dtype="<i2").reshape(-1,2)
    if signal.shape!=(132608,2):raise ValueError("Unexpected decoded PCM shape")
    return signal


def mono(stereo,side=False):
    count=len(stereo)//4*4
    channels=stereo[:count].reshape(-1,4,2).mean(axis=1) / 32768
    x=(channels[:,0]-channels[:,1])/2 if side else channels.mean(axis=1)
    return np.r_[x[0],x[1:]-.65*x[:-1]]


def correlate(track,ref,start,end):
    start=max(0,start)
    end=min(end,len(track)-len(ref))
    if end<start:raise ValueError("Target window outside audio recording")
    x=track[start:end+len(ref)]
    ref=ref-ref.mean()
    size=1<<(len(x)+len(ref)-2).bit_length()
    conv=np.fft.irfft(np.fft.rfft(x,size)*np.fft.rfft(ref[::-1],size),size)[len(ref)-1:len(x)]
    n=len(ref)
    power=np.r_[0.,np.cumsum(x*x)]
    sums=np.r_[0.,np.cumsum(x)]
    denom=np.sqrt(np.maximum(1e-14,(power[n:]-power[:-n])-(sums[n:]-sums[:-n])**2/n)*np.dot(ref,ref))
    scores=np.divide(conv,denom,out=np.zeros_like(conv),where=denom>1e-13)
    at=int(np.argmax(scores))
    return start+at,float(scores[at]),float(conv[at]/max(np.dot(ref,ref),1e-14))


def measure(original,audio,play,request):
    offset=round(.06*RATE)
    end=round(.27*RATE)
    ref=original[offset:end]
    begin,score,_=correlate(audio,ref,round((play-.1)*RATE)+offset,round((play+.55)*RATE)+offset)
    if score<.55:raise ValueError(f"Original cue onset not identified (r={score:.3f} at {play:.3f})")
    onset=(begin-offset)/RATE
    # Probe on the original cue timeline. Stop wall time is aligned to audible onset via the measured playback delay.
    age=request-play
    if not .35<age<.95:raise ValueError(f"Unexpected controller interval {age}")
    ref_base=[]
    samples=[]
    for i in range(-8,33):
        rel=i*.04
        index=round((age+rel)*RATE)
        ref=original[index:index+round(.04*RATE)]
        expected=round(onset*RATE)+index
        actual,r,gain=correlate(audio,ref,expected-round(.002*RATE),expected+round(.002*RATE))
        samples.append(dict(t=round(rel,3),r=round(r,4),gain=round(gain,6),
                            shift_ms=round((actual-expected)*1000/RATE,2)))
        if i<0 and r>=.5:ref_base.append(gain)
    if len(ref_base)<5:raise ValueError(f"Insufficient original cue before stop: {len(ref_base)}/8")
    initial=statistics.median(ref_base)
    for s in samples:
        s["gain_rel"]=round(s["gain"]/initial,4)
        s["cue_visible"]=s["r"]>=.46 and s["gain_rel"]>=.06
    # Two contiguous bins protect against a single coincidental correlation after the true cue has stopped.
    holds=[max(0,round((s["t"]+.04)*1000)) for prev,s in zip(samples,samples[1:])
           if prev["cue_visible"] and s["cue_visible"]]
    return dict(play_sec=round(play,6),stop_sec=round(request,6),matched_onset_sec=round(onset,6),
                onset_lag_ms=round((onset-play)*1000,2),onset_r=round(score,4),
                controller_interval_ms=round(age*1000,3),last_seen_pair_end_ms=max(holds,default=0),
                samples=samples)


def verify(room,stereo):
    binding=json.loads((room/"进程录音绑定.json").read_bytes())
    cap=json.loads((room/"开牌音.json").read_bytes())
    assert binding["room"]==room.name and cap["pid"]==binding["pid"] and cap["rate"]==44100 and cap["peak"]>0
    with wave.open(str(room/"开牌音.wav"),"rb") as wav:
        assert (wav.getnchannels(),wav.getsampwidth(),wav.getframerate(),wav.getnframes())==(2,2,44100,cap["frames"])
        raw=np.frombuffer(wav.readframes(wav.getnframes()),dtype="<i2").reshape(-1,2)
    sources={"mid":mono(stereo),"side":mono(stereo,True)}
    tracks={"mid":mono(raw),"side":mono(raw,True)}
    records={}
    ended=False
    device=None
    log,=room.glob("lua_player01_*.log")
    for line in log.read_text(encoding="utf-8-sig",errors="replace").splitlines():
        if "[MIFA] " not in line or "event=SOUND_STOP_" not in line:continue
        r=dict(re.findall(r"(\w+)=([^\s]+)",line.split("[MIFA] ",1)[1]))
        assert r["run"]==room.name and r["client"]=="1"
        if r["event"]=="SOUND_STOP_DEVICE":
            assert device is None
            device=r
            continue
        if r["event"]=="SOUND_STOP_END":
            assert r["pass"]=="1" and r["failures"]=="0" and r["windows"]=="20"
            ended=True;continue
        event=r["event"].removeprefix("SOUND_STOP_")
        bucket=records.setdefault(int(r["seq"]),{})
        assert event not in bucket
        bucket[event]=r
    assert ended and set(records)==set(range(1,21))
    rows=[]
    for seq,bucket in sorted(records.items()):
        play,stop=bucket["PLAY"],bucket["REQUEST"]
        assert play["arm"]==stop["arm"] and play["key"]==stop["key"]=="134299899" and play["volume"]=="48"
        ns=lambda event,key:int(event[key])/1e9-cap["first_qpc"]
        item=dict(seq=seq,arm=play["arm"],fade_out=float(play["fade_out"]))
        for projection in ("mid","side"):
            try:
                item[projection]=measure(sources[projection],tracks[projection],ns(play,"end_ns"),ns(stop,"begin_ns"))
            except ValueError as error:
                item[projection]={"unidentified":str(error)}
        measured=[v for k,v in item.items() if k in ("mid","side") and "unidentified" not in v]
        if not measured:raise ValueError(f"No reliable projection in seq {seq}")
        if len(measured)==2 and abs(measured[0]["matched_onset_sec"]-measured[1]["matched_onset_sec"])>.003:
            raise ValueError(f"Inconsistent stereo alignment in seq {seq}")
        low=min(v["matched_onset_sec"] for v in measured)+.06
        high=max(v["matched_onset_sec"]+v["controller_interval_ms"]/1000 for v in measured)+1.32
        obstacles=[]
        for a in cap["packet_anomalies"]:
            # A gap between timestamped packets belongs before the newer packet. Also include the flagged packet itself.
            left=min(a["frames_before"]/44100,a["time"])
            right=max(a["frames_before"]/44100,a["time"])+a["frames"]/44100
            if left<high and right>low:obstacles.append(a)
        item["packet_anomalies_in_measurement"]=obstacles
        rows.append(item)
    tails={}
    for fade,expected in ((0.,3),(.8,2)):
        for arm in ARMS:
            matches=[r for r in rows if r["fade_out"]==fade and r["arm"]==arm]
            assert len(matches)==expected
            tails[f"{fade}/{arm}"]={projection:[r[projection].get("last_seen_pair_end_ms") for r in matches]
                                    for projection in ("mid","side")}
    for row in rows:
        if row["arm"]=="natural" and any(row[p].get("last_seen_pair_end_ms",0)<1120 for p in ("mid","side")):
            raise ValueError(f"Uncut cue did not validate the observable post-stop range in seq {row['seq']}")
    evidence=dict(room=room.name,pid=cap["pid"],sound_device=device,source_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                  trials_with_recording_anomalies=[r["seq"] for r in rows if r["packet_anomalies_in_measurement"]],
                  received_samples_cap_ms=1320,bin_ms=40,raw_capture=cap,tail_ms=tails,trials=rows)
    out=room/"停声尾音与原波形.json"
    out.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(tails))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path,nargs="?")
    parser.add_argument("--decoder",type=Path,default=DECODER)
    parser.add_argument("--self-check",action="store_true")
    args=parser.parse_args()
    stereo=decode(SOURCE,args.decoder)
    original=mono(stereo)
    if args.self_check:
        trials={}
        for fade in (0,.8,3):
            audio=np.zeros(len(original)+3*RATE)
            t=np.arange(len(original))/RATE
            envelope=np.maximum(0,1-np.maximum(0,t-.55)/max(fade,1e-12)) if fade!=3 else np.ones(len(t))
            at=round(1.034*RATE)
            audio[at:at+len(t)]=original*envelope*.41
            trials[fade]=measure(original,audio,1.,1.55)["last_seen_pair_end_ms"]
        assert trials[0]<=40 and 700<=trials[.8]<=840 and trials[3]>=1260, trials
        print("s16 stereo",stereo.shape,"different LR",int(np.sum(stereo[:,0]!=stereo[:,1])),"tail bins",trials)
    if args.room:verify(args.room,stereo)

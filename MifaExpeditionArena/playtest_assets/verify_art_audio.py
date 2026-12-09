"""Compare local Y3 cue timestamps with the actual process-loopback WAV and original OGG waveforms."""
import argparse
import bisect
import datetime as dt
import hashlib
import json
import re
import subprocess
from pathlib import Path

import numpy as np

ROOT=Path(__file__).resolve().parent
RATE=12000
MIN_R=.46


def pcm(path):
    data=subprocess.run(["ffmpeg","-v","error","-i",str(path),"-ac","1","-ar",str(RATE),
                         "-f","f32le","pipe:1"],capture_output=True,check=True).stdout
    x=np.frombuffer(data,dtype="<f4")
    return np.concatenate((x[:1],x[1:]-.65*x[:-1]))


def templates():
    fb=ROOT/"feedback_audio"
    meta=json.loads((fb/"manifest.json").read_bytes())["objects"]
    candidates={int(key):(entry["cue"],fb/entry["file"]) for key,entry in meta.items()}
    boss=ROOT/"boss_attack_audio"
    files=json.loads((boss/"manifest.json").read_bytes())["files"]
    candidates[134299890]=("barrage",boss/next(f for f in files if "stone" in f))
    candidates[134299891]=("tracking",boss/next(f for f in files if "devil" in f))
    result={}
    for key,(kind,path) in candidates.items():
        x=pcm(path)
        active=np.flatnonzero(np.abs(x)>.022*np.max(np.abs(x)))
        if not active.size: raise ValueError(f"Empty source: {path}")
        first=int(active[0])
        excerpts=[]
        # Both passages start close to the audible onset, before an ordinary voice may be preempted.
        for shift,length in ((0,.16),(.085,.23)):
            offset=first+round(shift*RATE)
            ref=x[offset:offset+round(length*RATE)].astype(np.float64)
            if len(ref)<RATE*.075: continue
            ref-=ref.mean()
            if ref.dot(ref)>1e-9: excerpts.append((offset,ref))
        result[key]=(kind,path,excerpts)
    return result


def best_peak(track,t,excerpts):
    best=(-1,0.,0.)
    for offset,ref in excerpts:
        start=max(0,round((t-.08)*RATE)+offset)
        end=min(len(track),round((t+.55)*RATE)+offset+len(ref))
        x=track[start:end].astype(np.float64)
        n=len(ref)
        if len(x)<n+2: continue
        size=1<<(len(x)+n-2).bit_length()
        conv=np.fft.irfft(np.fft.rfft(x,size)*np.fft.rfft(ref[::-1],size),size)
        sums=np.r_[0.,np.cumsum(x)]
        power=np.r_[0.,np.cumsum(x*x)]
        energy=power[n:]-power[:-n]-(sums[n:]-sums[:-n])**2/n
        denominator=np.sqrt(np.maximum(energy,1e-15)*ref.dot(ref))
        r=np.abs(conv[n-1:len(x)]/denominator)
        i=int(np.argmax(r))
        score=float(r[i])
        if score>best[0]:
            lag=(start+i-offset)/RATE-t
            # Reject ambiguous alternatives outside the same transient.
            cut=int(.036*RATE)
            other=max(np.max(r[:max(0,i-cut)],initial=0),np.max(r[i+cut:],initial=0))
            best=(score,lag,float(other))
    return best


def spaced_indices(n,limit):
    return sorted(set(np.linspace(0,n-1,min(n,limit),dtype=int))) if n else []


def verify(folder,max_samples,captures):
    media=folder/"media"
    capture=json.loads((media/"audio.json").read_bytes())
    first=float(capture["first_wall"])
    wave=media/"audio.wav"
    audio=pcm(wave)
    if not len(audio) or not np.max(np.abs(audio)) or abs(len(audio)/RATE-capture["length"])>.03:
        raise ValueError("Invalid process-loopback capture or a frame-count discrepancy")
    refs=templates()
    originals={k:pcm(path) for k,(_,path,_) in refs.items()}
    similar={k:{} for k in refs}
    for k,(_,_,excerpts) in refs.items():
        for j,other in originals.items():
            if k!=j:
                similarity=best_peak(other,0.,excerpts)[0]
                if similarity>=.85: similar[k][j]=round(similarity,3)
    bindings={kind:key for key,(kind,_,_) in refs.items()}
    source=(ROOT.parent/"maps/EntryMap/script/mifa_feedback.lua").read_text(encoding="utf-8")
    bindings.update({name:int(key) for name,key in re.findall(r"(\w+)\s*=\s*\{(134299\d{3}),'(?:ordinary|loop|rescue|boss|ui)'",source)})
    log,=folder.glob("lua_player01_*.log")
    year=dt.datetime.fromtimestamp(first).year
    lines=log.read_text(encoding="utf-8-sig",errors="replace").splitlines()
    def local_stamp(line):
        stamp=line[1:line.index("]")]
        return dt.datetime.strptime(f"{year}-{stamp}","%Y-%m-%d %H:%M:%S.%f").timestamp()
    clocks=[]
    for line in lines:
        f=re.search(r"event=ART_FRAME frame=(\d+)",line)
        if f:
            image=captures/f"art_{folder.name}_f{int(f[1]):05d}.png"
            if image.exists():
                t=local_stamp(line)
                clocks.append((t,image.stat().st_birthtime-t))
    if len(clocks)<10: raise ValueError("Native frame creation clocks missing")
    frames=[p[0] for p in clocks]
    rows={kind:[] for kind in bindings}
    by_object={k:[] for k in refs}
    for line in lines:
        if "event=FEEDBACK_AUDIO " not in line: continue
        row=dict(re.findall(r"(\w+)=([^\s]+)",line))
        if row["viewer"]!="1" or row["native"]!="1" or row["run"]!=folder.name: continue
        wall=local_stamp(line)
        index=bisect.bisect_left(frames,wall)
        near=sorted(clocks[max(0,index-5):index+5],key=lambda p:abs(p[0]-wall))[:7]
        if not near or abs(near[0][0]-wall)>2: continue
        correction=float(np.median([p[1] for p in near]))
        time_in_audio=wall+correction-first
        k=int(row["sound"])
        if bindings.get(row["kind"])!=k or k not in refs: raise ValueError("Sound object mismatch")
        if 0.1<time_in_audio<len(audio)/RATE-.65:
            rows[row["kind"]].append((time_in_audio,row["token"],row["path"],correction))
            by_object[k].append((time_in_audio,row["token"]))
    report={}
    for kind,key in bindings.items():
        _,path,excerpts=refs[key]
        allrows=rows[kind]
        sampled=[allrows[i] for i in spaced_indices(len(allrows),max_samples)]
        samples=[]
        negatives=[]
        for timestamp,token,mode,correction in sampled:
            score,lag,runner=best_peak(audio,timestamp,excerpts)
            ambiguous=any((time!=timestamp or other_token!=token) and -.08<=timestamp+lag-time<=.55
                          for time,other_token in by_object[key])
            competing=max((best_peak(audio,timestamp,refs[k][2])[0] for k in similar[key]),default=0.)
            family=score>=MIN_R and score-runner>.075 and not ambiguous
            ok=family and score-competing>.075
            samples.append({"音频秒":round(timestamp,3),"日志局部校正毫秒":round(correction*1000,1),
                            "事件":token,"通道":mode,"相关系数":round(score,3),
                            "备选峰":round(runner,3),"同原音归属重叠":ambiguous,
                            "近似源相关系数":round(competing,3),"仅可确认近似音族":family and not ok,
                            "匹配":ok,"延时毫秒":round(lag*1000,1) if ok else None})
            # Off-event controls use the same OGG and size of search window, away from nearby equal cues.
            for shift in (1.15,-1.35,2.15,-2.35):
                off=timestamp+shift
                if 0<off<len(audio)/RATE-1 and all(abs(off-r[0])>.85 for k in (key,*similar[key]) for r in by_object[k]):
                    negatives.append(best_peak(audio,off,excerpts)[0]);break
        matches=[s for s in samples if s["匹配"]]
        delays=[s["延时毫秒"] for s in matches]
        report[kind]={"声音对象":key,"原音":str(path.relative_to(ROOT)),"原生事件总数":len(allrows),
                      "均匀抽样":len(samples),"波形确认":len(matches),"未辨认":len(samples)-len(matches),
                      "抽样覆盖秒":[round(sampled[0][0],2),round(sampled[-1][0],2)] if sampled else [],
                      "相似原音与互相关":similar[key],"仅确认音族":sum(s["仅可确认近似音族"] for s in samples),
                      "延时中位数毫秒":round(float(np.median(delays)),1) if matches else None,
                      "已识别延时范围毫秒":[min(delays),max(delays)] if delays else [],
                      "离事件对照数":len(negatives),"离事件对照最高相关系数":round(max(negatives),3) if negatives else None,
                      "样本":samples}
    return {"实机编号":folder.name,"玩家席位":1,"录音进程":capture["pid"],"起点Unix秒":first,
            "录音秒":capture["length"],"原始采样率":capture["rate"],"环回峰值":capture["peak"],
            "WAV_SHA256":hashlib.sha256(wave.read_bytes()).hexdigest(),"参考声音数":len(refs),
            "本地时钟参照":{"PNG帧数":len(frames),"帧间隔中位数秒":round(float(np.median(np.diff(frames))),3),
                         "时钟偏差四分位数毫秒":[round(float(np.quantile([p[1] for p in clocks],q))*1000,1) for q in (0,.25,.5,.75,1)]},
            "方法":"每条日志用最近七个引擎截图的Windows文件创建时间与ART_FRAME日志时间差的中位数校正，再减去WASAPI首包墙钟。13个OGG和回录统一转12kHz单声道、预加重，在事件前80至后550毫秒搜索源波形。相关系数至少0.46，且与相隔36ms的次峰差大于0.075。延时还原至OGG时间零点。",
            "识别范围":"只统计原生播放返回成功、在录音内且附近有原生截图的事件。截图约每0.15秒一次，从屏幕采样至文件创建仍有少量时间，故数值表示相对可见游戏帧的录音偏差；未包含终端音箱延时。未辨认可能来自混音、抢占、同音其他事件归属重叠或声像处理。未触发保留零样本。",
            "逐类结果":report}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--samples",type=int,default=20)
    parser.add_argument("--captures",type=Path,default=Path("E:/Program Files/y3/games/2.0/game/LocalData/MifaArenaCaptures"))
    args=parser.parse_args()
    args.out.write_text(json.dumps(verify(args.folder,args.samples,args.captures),ensure_ascii=False,indent=2)+"\n",encoding="utf-8")

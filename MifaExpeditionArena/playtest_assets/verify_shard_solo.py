"""Verify two real solo pickups and encode source-timed HWND frames at normal speed."""
import argparse
import bisect
import csv
import hashlib
import json
from math import dist
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys

from PIL import Image, ImageStat

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verify_growth import verify as verify_growth


def require(test, message):
    if not test:
        raise ValueError(message)


def log_rows(path):
    for line in path.read_text(encoding="utf-8-sig",errors="replace").splitlines():
        if "[MIFA]" in line:
            yield dict(re.findall(r"(\w+)=([^\s]+)",line.split("[MIFA]",1)[1]))


def single(rows, name, **values):
    found=[r for r in rows if r["event"]==name and all(r.get(k)==str(v) for k,v in values.items())]
    require(len(found)==1, f"Expected exactly one {name} {values}, got {len(found)}")
    return found[0]


def pos(row,prefix=""):
    return tuple(float(row[prefix+k]) for k in ("x","y"))


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def centre_pixels(path,row):
    with Image.open(path) as im:
        x=round(float(row["screen_x"])*im.width/float(row["width"]))
        y=round((1-float(row["screen_y"])/float(row["height"]))*im.height)
        with im.convert("RGB").crop((x-8,y-8,x+9,y+9)) as part:
            return sum(abs(r-116)+abs(g-255)+abs(b-236)<50 for r,g,b in part.get_flattened_data())


def verify_flight(rows,frames,amount,initial):
    shard=frames[0]["id"]
    require(all(r["id"]==shard for r in frames),"Different shard inside flight")
    claim=single(rows,"XP_ATTRACT",id=shard,player=1)
    pickup=single(rows,"XP_PICKUP",id=shard,player=1)
    credit=single(rows,"XP_TEAM",id=shard,player=1)
    start,end=int(claim["tick"]),int(pickup["tick"])
    require(end-start==6 and int(credit["tick"])==end and int(credit["gained"])==amount
            and int(credit["total"])==initial+amount,"Ledger or flight length mismatch")
    flight=[r for r in frames if start<=int(r["tick"])<=end]
    require([int(r["tick"]) for r in flight]==list(range(start,end+1)),"Gap in flight samples")
    gaps=[dist(pos(r),pos(r,"target_")) for r in flight]
    require(gaps[0]>0 and all(a>b for a,b in zip(gaps,gaps[1:])) and gaps[-1]<.05
            and dist(pos(flight[0],"target_"),pos(flight[-1],"target_"))>1,"No visible approach to moving collector")
    require(all(int(r["total"])==initial and r["visible"]=="1" and r["collector"]=="1" for r in flight[:-1])
            and int(flight[-1]["total"])==initial+amount and flight[-1]["visible"]=="0",
            "Shard disappeared or credited at the wrong time")
    return flight,gaps


def encode(ffmpeg,pictures,destination):
    with Image.open(pictures[0]) as image:
        source_size=image.size
        width,height=(x//2*2 for x in source_size)
    cmd=[str(ffmpeg),"-hide_banner","-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24",
         "-s",f"{width}x{height}","-r","20","-i","-","-an","-c:v","libx264","-threads","3",
         "-crf","18","-preset","veryfast","-pix_fmt","yuv420p","-movflags","+faststart",str(destination)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        for path in pictures:
            with Image.open(path) as picture:
                require(picture.size==source_size,"Window size changed during pickup")
                proc.stdin.write(picture.crop((0,0,width,height)).convert("RGB").tobytes())
        proc.stdin.close()
        require(proc.wait()==0,"Video encoding failed")


def export(run,captures,out,ffmpeg):
    out.mkdir(parents=True,exist_ok=True)
    log,=run.glob("lua_player01_*.log")
    legacy=verify_growth(log)
    rows=list(log_rows(log))
    run_id=run.name
    require(legacy["run"]==run_id and legacy["passed"],"Legacy solo growth cases failed")
    slow=[r for r in rows if r["event"]=="SHARDSOLO_FRAME"]
    live=[r for r in rows if r["event"]=="SHARDSOLO_LIVE"]
    require(slow and live,"Missing live or step-timed evidence")
    slow_shard=slow[0]["id"]
    live_shard=next(r["id"] for r in live if r["stage"]=="drop")
    sf,sg=verify_flight(rows,[r for r in slow if r["stage"].startswith("f")],4,0)
    lf,lg=verify_flight(rows,[r for r in live if r["stage"] in ("walk","arrival")],6,4)
    require(slow_shard!=live_shard,"The normal-speed control must be the second independent pickup")
    capture=run/"shard-window"
    index=json.loads((capture/"frames.json").read_text(encoding="utf-8"))
    require(index["time_scale"]==1 and index["run"]==run_id and index["shard"]==live_shard
            and index["window_title"]=="Y3" and index["pid"] and index["hwnd"],"Invalid WGC mapping")
    times=[f["qpc_100ns"]/1e7 for f in index["frames"]]
    live_start,live_end=[int(r["counter_ns"])/1e9 for r in (lf[0],lf[-1])]
    actual=[i for i,t in enumerate(times) if live_start<=t<=live_end]
    live_seconds=live_end-live_start
    require(.20<live_seconds<.50 and len(actual)>=3 and all(a<b for a,b in zip(times,times[1:])),
            f"Insufficient original-speed coverage: {live_seconds:.3f}s / {len(actual)} WGC frames")
    raw=out/"原速窗口帧"
    raw.mkdir(exist_ok=True)
    for row in index["frames"]:
        src=capture/row["file"]
        shutil.copy2(src,raw/src.name)
        row["sha256"]=fingerprint(src)
    require(len({index["frames"][i]["sha256"] for i in actual})>=3,"Repeated source frames during pickup")
    contrast=[]
    for i in (actual[0],actual[len(actual)//2],actual[-1]):
        with Image.open(raw/index["frames"][i]["file"]) as im:
            contrast.append(round(ImageStat.Stat(im.resize((128,72)).convert("L")).stddev[0],2))
    require(min(contrast)>8,"Blank or dark window capture")
    (raw/"frames.json").write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding="utf-8")
    if (capture/"capture-diagnostics.json").is_file():
        shutil.copy2(capture/"capture-diagnostics.json",raw/"capture-diagnostics.json")
    # Nearest real window frame at each output timestamp; no generated intermediate pixels.
    sequence=[]
    for i in range(round((times[-1]-times[0])*20)+1):
        t=times[0]+i/20
        hi=min(len(times)-1,bisect.bisect_left(times,t))
        lo=max(0,hi-1)
        choice=lo if abs(times[lo]-t)<abs(times[hi]-t) else hi
        sequence.append(raw/index["frames"][choice]["file"])
    encode(ffmpeg,sequence,out/"单人原速拾取_20fps.mp4")
    native=out/"引擎逐拍原图"
    native.mkdir(exist_ok=True)
    counts={}
    for row in slow:
        src=captures/row["file"]
        if not src.exists():
            require(row["stage"] not in {f"f{i:02}" for i in range(8)}|{"drop"},"Missing native frame "+src.name)
            continue
        shutil.copy2(src,native/src.name)
        if row["visible"]=="1":
            counts[row["stage"]]=centre_pixels(src,row)
    require(sum(counts.get(f"f{i:02}",0)>=3 for i in range(6))>=3,"Mint gem missing from visual samples")
    shutil.copy2(log,out/"单人原始引擎.log")
    (out/"单人成长回归.json").write_text(json.dumps(legacy,ensure_ascii=False,indent=2),encoding="utf-8")
    with (out/"单人逐帧轨迹.csv").open("w",encoding="utf-8-sig",newline="") as out_csv:
        writer=csv.writer(out_csv)
        writer.writerow(["取景","灵屑ID","阶段","战斗帧","角色x_cm","角色y_cm","灵屑x_cm","灵屑y_cm","二者距离_cm",
                         "控件可见","累计经验","原生控件x","原生控件y","原图附近薄荷色像素","QPC_ns"])
        for label,group in (("原速窗口",lf),("逐拍引擎",sf)):
            for r in group:
                writer.writerow([label,r["id"],r["stage"],r["tick"],*pos(r,"target_"),*pos(r),round(dist(pos(r),pos(r,"target_")),3),
                                 r["visible"],r["total"],r["screen_x"],r["screen_y"],counts.get(r["stage"],"") if label=="逐拍引擎" else "",
                                 r.get("counter_ns",r.get("wall_ns"))])
    result={"运行":run_id,"旧单人成长验收通过项":legacy["cases_passed"],"原速灵屑":live_shard,"逐拍灵屑":slow_shard,
            "原速吸附秒数":round(live_seconds,4),"原速段窗口源帧数":len(times),"原速飞行窗口源帧数":len(actual),
            "窗口帧间隔中位毫秒":round(statistics.median(b-a for a,b in zip(times,times[1:]))*1000,2),
            "窗口帧间隔最大毫秒":round(max(b-a for a,b in zip(times,times[1:]))*1000,2),
            "原速逐拍距离_cm":[round(d,2) for d in lg],"逐拍对照距离_cm":[round(d,2) for d in sg],"窗口亮度标准差":contrast,
            "逐拍薄荷色像素":counts,"原速窗口尺寸":[],"原始日志_sha256":fingerprint(log),
            "原速录制":"第2颗，真实游戏窗口与正常墙钟；WGC按QPC获取，输出按20fps选择最近源帧，无插帧。",
            "逐拍对照":"第1颗，截图导出期间墙钟0.125倍；每图相邻一个20 Hz战斗帧。"}
    with Image.open(sequence[0]) as image: result["原速窗口尺寸"]=list(image.size)
    (out/"单人验收结果.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("run","captures","out","ffmpeg"):
        parser.add_argument(key,type=Path)
    args=parser.parse_args()
    export(args.run,args.captures,args.out,args.ffmpeg)

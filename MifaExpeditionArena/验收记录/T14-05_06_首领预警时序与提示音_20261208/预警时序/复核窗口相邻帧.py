"""Replay first-wave, stationary-camera WGC strips from the four clients."""
import argparse
import json
from pathlib import Path
import re
import numpy as np

def read_seat(root,seat):
    folder=root/"正式四窗"/f"P{seat}"
    meta=json.loads((folder/"窗口首见.json").read_text(encoding="utf8"))
    log,=(root/"正式四席").glob(f"lua_player{seat:02}_*.log")
    rows=[dict(re.findall(r"(\w+)=([^\s]+)",line)) for line in log.read_text(encoding="utf-8-sig").splitlines()
          if " event=ART_FAN_PIXELS label=danger_mix " in line or " event=ART_FAN_TIMING group=1 " in line]
    timing,=[r for r in rows if r["event"]=="ART_FAN_TIMING"]
    views=sorted([r for r in rows if r["event"]=="ART_FAN_PIXELS"],key=lambda r:int(r["lane"]))
    assert len(views)==3 and all(int(v["viewer"])==seat and v["run"]==meta["run"] for v in views)
    _,_,w,h=meta["crop"]
    with np.load(folder/"窗口石地原像素.npz") as src:
        ys,ts,rgb=(src[k] for k in ("rows","ticks","strips"))
    assert len(ts)==len(meta["frames"])==len(rgb) and np.all(np.diff(ts)>0)
    xs=[]
    for v in views:
        for segment in v["points"].split("|"):
            x1,y1,x2,y2=np.fromstring(segment,sep=",")
            x1,x2=x1*w/int(v["width"]),x2*w/int(v["width"])
            y1,y2=h-y1*h/int(v["height"]),h-y2*h/int(v["height"])
            xs.append(np.rint(x1+(ys-y1)*(x2-x1)/(y2-y1)).astype(int))
    xs=np.array(xs).T
    swatch_row=np.argmin(abs(ys-.74*h))
    swatch_x=round(.96*w)
    samples=[]
    for i,(timestamp,pixels) in enumerate(zip(ts,rgb)):
        pixels=pixels.astype(np.int16)
        orange=np.max(abs(pixels-[255,158,44]),axis=2)<=24
        found=np.any([orange[np.arange(len(ys))[:,None],np.clip(xs+dx,0,w-1)] for dx in range(-4,5)],axis=0)
        counts=found.sum(axis=0)
        patch=pixels[swatch_row,swatch_x-3:swatch_x+4,:]
        color="other"
        for name,value in (("green",[22,245,160]),("blue",[35,70,245])):
            if int((np.max(abs(patch-value),axis=1)<=25).sum())>=5: color=name
        ms=round((int(timestamp)/1e7-meta["marks"]["danger_mix"])*1000,3)
        assert ms==meta["frames"][i]["ms"]
        samples.append({"index":i,"system_relative_ticks_100ns":int(timestamp),"ms_from_screenshot_request":ms,
                "ms_from_warning_lock":round((int(timestamp)*100-int(timing["lock_ns"]))/1e6,3),
                "previous_gap_ms":round((int(timestamp)-int(ts[i-1]))/1e4,3) if i else None,
                "nine_strokes":counts.tolist(),"detected":int((counts>=10).sum()),"reference":color,
                "swatch_median_rgb":np.median(patch,axis=0).astype(int).tolist()})
    first=next((i for i,s in enumerate(samples) if s["detected"]),None)
    first_green=next((i for i,s in enumerate(samples) if s["reference"]=="green"),None)
    assert first==first_green
    if first is not None:
        assert samples[first]["nine_strokes"]==[13]*9 and first>0
        assert samples[first-1]["reference"]=="blue" and samples[first-1]["nine_strokes"]==[0]*9
    return {"seat":seat,"run":meta["run"],"pid":meta["pid"],"hwnd":meta["hwnd"],"samples":samples,
            "first_fan":first,"first_green":first_green}

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    root=ap.parse_args().root
    result={f"P{s}":read_seat(root,s) for s in range(1,5)}
    out=root/"正式四窗"/"原像素相邻帧与参考色.json"
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    for seat,v in result.items():
        i=v["first_fan"]
        print(seat,len(v["samples"]),v["samples"][i if i is not None else -1])

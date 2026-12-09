"""Compare native request tick, PNG orange strokes, reference image, caps and damage."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
from PIL import Image

ARCHIVE=Path(__file__).resolve().parents[2]

def load(name, path):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

fan=load("fan",ARCHIVE/"T14-05_06_四席危险线与策划核对_20261208/复核四席危险线.py")
cap=load("cap",ARCHIVE/"T14-05_06_整扇与端帽_20261208/齐边界面四席/复算端帽.py")
LABELS=("danger_mix","fan1_t2","fan1_t5","fan1_t12","fan2_t3","fan2_t4","fan2_t17",
        "wing3_t1","wing3_t3","wing3_t6","wing3_t10")

def reference(rgb):
    height,width=rgb.shape[:2]
    x,y=round(.96*width), round(.74*height)
    patch=rgb[y-3:y+4,x-3:x+4]
    colors={"blue":[35,70,245],"green":[22,245,160]}
    counts={k:int((np.max(abs(patch-value),axis=-1)<=25).sum()) for k,value in colors.items()}
    nearby={}
    for name,color in colors.items():
        y0,y1=y-30,y+31
        x0,x1=x-28,min(width,x+29)
        yy,xx=np.where(np.max(abs(rgb[y0:y1,x0:x1]-color),axis=-1)<=25)
        nearby[name]={"pixels":len(xx),"bbox":([int(min(xx))+x0,int(min(yy))+y0,
                    int(max(xx))+x0,int(max(yy))+y0] if len(xx) else None)}
    return {"center":[x,y],"samples":49,**counts,
            "median_rgb":np.median(patch,axis=(0,1)).astype(int).tolist(),"nearby":nearby,
            "color":next((k for k,v in counts.items() if v>=39),"other")}

def caps(rgb,lanes,caprows):
    h,w=rgb.shape[:2]
    ink=np.max(abs(rgb-[255,158,44]),axis=-1)<=24
    out=[]
    for row in caprows:
        lane=next(v for v in lanes if v["key"]==row["key"])
        def native(points):
            pos=np.array(points)
            return np.column_stack([pos[:,0]*w/int(lane["width"]),h-pos[:,1]*h/int(lane["height"])])
        profiles=[]
        for side in lane["points"].split("|")[1:]:
            start,end=native(np.fromstring(side,sep=",").reshape(2,2))
            profiles.append(cap.count(cap.sample(ink,start,end,last=True)))
        points=native([np.fromstring(p,sep=",") for p in row["points"].split("|")])
        hits=[]
        for i,(start,end) in enumerate(zip(points,points[1:])):
            hits.extend(cap.sample(ink,start,end,include_first=i==0))
        out.append({"lane":int(lane["lane"]),"tail65":profiles,"cap":cap.count(hits)})
    return out

def main(folder,out,first_only=False):
    report={"pixels":"Stone pixels like 255,158,44 within 20 per channel. Normal tolerance 3 px. A long line needs at least 80% of tested stone samples. Cap and tail RGB tolerance 24.",
            "seats":{},"missing":[],"contacts":None,"scope":"first-wave diagnostic" if first_only else "completed four-seat room"}
    for seat in range(1,5):
        log,=folder.glob(f"lua_player{seat:02}_*.log")
        rows=fan.records(log)
        end=fan.only(rows,"ART_TEST_END")
        run=end["run"]
        assert int(end["client"])==seat and end["owners"]=="4"
        if not first_only: assert int(end["failures"])==0
        assert report.setdefault("run",run)==run
        if not first_only:
            ledger=fan.ledger(rows)
            if report["contacts"] is None:report["contacts"]=ledger
            assert report["contacts"]==ledger
        fire_times=[]
        for group in ((1,) if first_only else (1,2)):
            warns=fan.matching(rows,"BOSS_WARN",group=group,kind="barrage",stage=1)
            assert len(warns)==3
            for warn in warns:
                shot=fan.only(rows,"BOSS_FIRE",key=warn["key"])
                start=int(warn["at"])
                assert int(shot["tick"])-start==28
                fire_times.append({"group":group,"key":warn["key"],"warn":start,"fired":int(shot["tick"])})
        assert report.setdefault("fire",fire_times)==fire_times
        shots={}
        report["seats"][seat]={"cases":int(end["cases"]),"failures":int(end["failures"]),"log":log.name,
                "log_sha256":hashlib.sha256(log.read_bytes()).hexdigest(),"frames":shots}
        for label in (LABELS[:4] if first_only else LABELS):
            request=fan.only(rows,"ART_CAPTURE",label=label,seat=seat)
            views=fan.matching(rows,"ART_FAN_PIXELS",label=label,viewer=seat)
            badges=fan.matching(rows,"ART_FAN_SEAT",label=label,viewer=seat)
            limits=fan.matching(rows,"ART_FAN_CAP_PIXELS",label=label,viewer=seat)
            layer=fan.only(rows,"ART_FAN_LAYERS",label=label,viewer=seat)
            assert len(views)==len(limits)==3 and len(badges)==4
            assert all(v["tick"]==request["tick"] and v["run"]==run for v in [*views,*badges,*limits,layer])
            tick=int(request["tick"])
            name=request["file"]
            rec={"capture_tick":tick,"warn_tick":int(views[0]["warned"]),"offset":tick-int(views[0]["warned"]),
                 "density":layer["density"],"file":name,"png":(folder/name).is_file()}
            shots[label]=rec
            if not rec["png"]:
                report["missing"].append(name)
                continue
            scan=fan.scan(folder/name,views,badges,seat,None)
            lines=[dict(lane=s["lane"],role=["axis","+edge","-edge"][s["edge"]-1],orange=s["orange"],samples=s["samples"],
                        detected=bool(s["samples"] and s["orange"]>=.8*s["samples"])) for s in scan["strokes"]]
            rec.update(lines=lines,axes=sum(s["detected"] for s in lines if s["role"]=="axis"),
                       edges=sum(s["detected"] for s in lines if s["role"]!="axis"),sha256=scan["sha256"])
            with Image.open(folder/name) as image:
                rgb=np.asarray(image.convert("RGB"),dtype=np.int16)
            if label=="danger_mix" or label.startswith("fan1_"):
                rec["reference"]=reference(rgb)
            if seat==4 and label.startswith("wing3_"):
                rec["endcaps"]=caps(rgb,views,limits)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    return report

if __name__=="__main__":
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument("folder",type=Path)
    args.add_argument("out",type=Path)
    args.add_argument("--first-only",action="store_true")
    opts=args.parse_args()
    report=main(opts.folder,opts.out,opts.first_only)
    print(report["run"],{s: [(k,f.get("axes"),f.get("edges"),f.get("reference",{}).get("color"))
          for k,f in data["frames"].items() if f["png"]] for s,data in report["seats"].items()})

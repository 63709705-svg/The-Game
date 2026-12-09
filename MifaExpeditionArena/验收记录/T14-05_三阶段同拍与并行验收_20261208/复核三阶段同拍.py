"""Match one six-projectile group to four independent local projections and native PNGs."""
import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ARCHIVE = Path(__file__).resolve().parents[1]
source = ARCHIVE / "T14-05_二阶段追踪四席实测_20261208/画面/复核四席追踪.py"
spec = importlib.util.spec_from_file_location("tracking", source)
tracking = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tracking)
LABELS = tuple("track3_"+x for x in ("lock","12","moved","after_fan","flight4","turn13"))


def measure_fan(image, rows):
    rgb=np.asarray(image.convert("RGB"),dtype=np.int16)
    h,w=rgb.shape[:2]
    mask=tracking.near(rgb,[255,158,44],20)
    segments=[]
    for r in sorted(rows,key=lambda r:int(r["lane"])):
        scale=np.array([w/int(r["width"]),-h/int(r["height"])])
        for role,value in zip(("axis","left","right"),r["points"].split("|")):
            a,b=np.fromstring(value,sep=",").reshape(2,2)*scale+[0,h]
            segments.append((r["key"],role,a,b))
    report=[]
    for i,(key,role,a,b) in enumerate(segments):
        d=b-a; perpendicular=np.array([-d[1],d[0]])/np.linalg.norm(d)
        ts=np.linspace(0,1,max(2,round(np.linalg.norm(d)/3)))
        q=a+ts[:,None]*d
        visible=(q[:,0]>=4)&(q[:,0]<w-4)&(q[:,1]>=4)&(q[:,1]<h-4)
        # Avoid HUD bars at the top and the bottom. Exclude positions shared with
        # another ray, so one painted line cannot be counted twice for two lanes.
        use=visible&(q[:,1]>.42*h)&(q[:,1]<.89*h)&(q[:,0]>.17*w)&(q[:,0]<.94*w)
        for j,(_,_,start,end) in enumerate(segments):
            if i==j:
                continue
            v=end-start
            t=np.clip(((q-start)@v)/np.dot(v,v),0,1)
            use &= np.linalg.norm(q-start-t[:,None]*v,axis=1)>7
        inside=q[use]
        xy=np.rint(inside[:,None,:]+np.arange(-3,4)[None,:,None]*perpendicular).astype(int)
        hits=int(np.any(mask[xy[:,:,1],xy[:,:,0]],axis=1).sum())
        report.append({"key":key,"role":role,"start":tracking.pos(a),"end":tracking.pos(b),
            "visible_fraction":round(float(visible.mean()),3),"independent_samples":len(inside),"orange":hits,
            "coverage":round(hits/len(inside),3) if len(inside) else None})
    return report


def main(room,out):
    out.mkdir(exist_ok=True,parents=True)
    first_log,=room.glob("lua_player01_*.log")
    requested={r["label"] for r in tracking.records(first_log) if r.get("event")=="ART_CAPTURE"}
    tracking.LABELS=tuple(label for label in LABELS if label in requested)
    overview_label=tracking.LABELS[0]
    tracking.main(room,out,174)
    tracks=json.loads((out/"四席追踪像素.json").read_bytes())
    j={"run":tracks["run"],"screen_criteria":"Independently spaced samples along 15 projected segments; PNG x [.17,.94], y [.42,.89], farther than 7 px from every other segment, normal ±3 px. Visible fraction includes all in-window areas, including HUD.","seats":{}}
    sheet=Image.new("RGB",(2*768,2*(432+22)),(26,29,33))
    draw=ImageDraw.Draw(sheet)
    for seat in range(1,5):
        path,=room.glob(f"lua_player{seat:02}_*.log")
        events=list(tracking.records(path))
        def matches(event,**filters):
            return [r for r in events if r["event"]==event and all(r.get(k)==str(v) for k,v in filters.items())]
        track,=matches("ART_TRACK_FRAME",viewer=seat,label=LABELS[0])
        event_group=track["group"]
        warnings=matches("BOSS_WARN",stage=3,group=event_group)
        keys=[r["key"] for r in warnings]
        assert len(set(keys))==6 and len({r["at"] for r in warnings})==1
        assert {r["target"] for r in warnings}=={"2"}
        fire=[]
        for r in warnings:
            s,=matches("BOSS_FIRE",key=r["key"])
            w=int(r["at"]); actual=int(s["tick"])
            assert s["tick"]==s["fired"] and actual-w==(28 if r["kind"]=="barrage" else 36)
            fire.append({"kind":r["kind"],"key":r["key"],"warn":w,"fire":actual,"delta":actual-w})
        assert sum(r["kind"]=="barrage" for r in fire)==5
        end,=matches("ART_TEST_END")
        assert end["client"]==str(seat) and end["failures"]=="0"
        frames={}
        j["seats"][seat]={"cases":int(end["cases"]),"fire":fire,"frames":frames}
        for name,rec in tracks["seats"][str(seat)].items():
            if not rec.get("png"):
                frames[name]={"request":rec.get("request",False),"png":False}
                continue
            lanes=matches("ART_FAN_PIXELS",viewer=seat,label=name,group=event_group)
            assert len(lanes)==5 and all(int(r["tick"])==rec["tick"] for r in lanes)
            with Image.open(room/rec["filename"]) as im:
                lines=measure_fan(im,lanes)
                actual=sum(v["independent_samples"]>=12 and v["coverage"]>=.80 for v in lines)
                frames[name]={"file":rec["filename"],"tick":rec["tick"],"png":True,"independently_visible":actual,"lines":lines}
                if name==overview_label:
                    x=((seat-1)%2)*768; y=((seat-1)//2)*(432+22)
                    draw.text((x+5,y+4),f"P{seat}   {name}   tick {rec['tick']}",fill=(245,245,245))
                    sheet.paste(im.convert("RGB").resize((768,432),Image.Resampling.LANCZOS),(x,y+22))
    sheet.save(out/("同拍四席全景.png" if overview_label==LABELS[0] else "飞行转向四席全景.png"))
    (out/"五路原图与六枚实际发射.json").write_text(json.dumps(j,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("room",type=Path)
    p.add_argument("output",type=Path)
    opt=p.parse_args()
    main(opt.room,opt.output)

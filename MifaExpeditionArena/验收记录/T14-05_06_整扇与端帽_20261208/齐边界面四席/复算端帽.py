"""沿同席同拍的实际投影测量九条方向线的末端与三个远端帽。"""
import json
import re
from pathlib import Path
from statistics import median

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent

def read(log):
    return [dict(re.findall(r"(\w+)=([^\s]+)", line))
            for line in log.read_text(encoding="utf-8-sig").splitlines()
            if "event=ART_FAN_CAP_PIXELS " in line or "event=ART_FAN_PIXELS " in line]

def sample(orange, start, end, last=False, include_first=True):
    h, w = orange.shape
    delta = end - start
    length = np.linalg.norm(delta)
    unit = delta / length
    offsets = np.arange(-3, 4)[:, None] * np.array([-unit[1], unit[0]])
    pts = (end - np.arange(64, -1, -1)[:, None] * unit if last else
           np.linspace(start, end, int(np.ceil(length)) + 1))
    buf = []
    for pos in pts[int(not include_first):]:
        xy = np.rint(pos + offsets).astype(int)
        on = np.all((xy >= 0) & (xy < [w, h]), axis=1)
        buf.append(bool(orange[xy[:, 1], xy[:, 0]].any()) if on.all() else None)
    return buf

def count(buf):
    code = "".join("x" if x is None else "+" if x else "." for x in buf)
    return {"orange": code.count("+"), "in_frame": len(code)-code.count("x"), "cropped": code.count("x"),
            "longest_gap_px": max(map(len, re.findall(r"\.+", code)), default=0), "profile": code}

def main():
    raw=json.loads((HERE / "四席同局与石地取样.json").read_text("utf8"))
    result={"run": raw["run"], "method": "Native 1280x720; no registration; RGB 255,158,44 +/-24; normal +/-3px; x=cropped.", "seats": {}}
    for seat, record in raw["seats"].items():
        rows=read(HERE / record["log"])
        captures={}
        result["seats"][seat]=captures
        for label, m in record["captures"].items():
            with Image.open(HERE / m["file"]) as image:
                rgb=np.asarray(image.convert("RGB"), dtype="int16")
            h,w=rgb.shape[:2]
            orange=np.abs(rgb - [255,158,44]).max(axis=2)<=24
            wings=[v for v in m["wing_rows"] if v["sides"]==2]
            contrasts=[v["contrast"] for v in wings if v["contrast"] is not None]
            strokes=m["strokes"]
            local=[r for r in rows if r["viewer"]==seat and r["label"]==label and r["run"]==raw["run"] and int(r["tick"])==m["tick"]]
            caps=[r for r in local if r["event"]=="ART_FAN_CAP_PIXELS"]
            view={r["lane"]: r for r in local if r["event"]=="ART_FAN_PIXELS"}
            assert len(caps)==3 and [int(c["lane"]) for c in caps]==[s["lane"] for s in strokes[::3]]
            data={"density": m["density"], "tick":m["tick"], "stone_orange":sum(z["orange"] for z in strokes),
                  "stone_samples":sum(z["samples"] for z in strokes),
                  "stone_lines_above_80pct":sum(z["orange"]>.8*z["samples"] for z in strokes),
                  "indiv_stone": [[s["orange"],s["samples"]] for s in strokes],
                  "bright_wing": {"orange":sum(v["orange"] for v in wings),"samples":len(wings),
                                  "dark_edge":sum(v["dark"] for v in wings),
                                  "median_contrast":round(median(contrasts),2) if contrasts else None},
                  "last_65px": [], "cap": []}
            captures[label]=data
            for s in strokes:
                row=count(sample(orange,np.array(s["start"]),np.array(s["end"]),last=True))
                data["last_65px"].append({"lane":s["lane"],"stroke":["center","+normal","-normal"][s["edge"]-1],**row})
            for c in caps:
                points=np.asarray([item.split(",") for item in c["points"].split("|")], dtype=float)
                assert len(points)==5 and m["size"]==[w,h]
                # The two cap bases must also match the separately logged line endpoints.
                projection=view[c["lane"]]
                assert projection["key"]==c["key"]
                points[:,0]*=w/int(projection["width"])
                points[:,1]=h-points[:,1]*h/int(projection["height"])
                lane=int(c["lane"])
                sides=[z for z in strokes if z["lane"]==lane]
                assert max(np.linalg.norm(points[0]-sides[2]["end"]),np.linalg.norm(points[-1]-sides[1]["end"]))<.015
                buf=[]
                for i in range(4):
                    buf.extend(sample(orange,points[i],points[i+1],include_first=i==0))
                data["cap"].append({"lane":lane,"vertices":np.round(points,2).tolist(),**count(buf)})
    (HERE/"九线尾段与端帽逐席.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")

if __name__=="__main__":
    main()

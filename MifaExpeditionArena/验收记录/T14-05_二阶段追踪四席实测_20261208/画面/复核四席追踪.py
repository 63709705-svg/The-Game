"""Compare each engine PNG with the same viewer's signed projection; coordinates start top left."""
import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


LABELS = ("track2_lock", "track2_12", "track2_moved", "track2_flight4", "track2_turn13")
SEAT_COLORS = ((126,235,221), (241,198,129), (171,194,248), (237,174,196))
ARCHIVE = Path(__file__).resolve().parents[2]
TEXT_REFERENCE = ARCHIVE / "T15_首局选卡与回营复查_20261203/11651a106abd4d63ae86c71c88074931/boss_11651a106abd4d63ae86c71c88074931_tracking.png"


def near(rgb, color, tolerance):
    return np.max(np.abs(rgb - color), axis=-1) <= tolerance


def records(path):
    for line in path.read_text(encoding="utf8", errors="replace").splitlines():
        if "[MIFA]" in line:
            yield dict(re.findall(r"(\w+)=([^\s]+)", line.split("[MIFA]", 1)[1]))


def points(value, sx, sy, height):
    result = []
    for pair in value.split("|"):
        if pair in ("off", "none"):
            result.append(None)
        else:
            x, y = map(float, pair.split(","))
            result.append(np.array([x*sx, height-y*sy]))
    return result


def pos(point):
    return [round(float(z), 1) for z in point] if point is not None else None


def shape(mask, center, radius_x, radius_y):
    if center is None:
        return None
    h, w = mask.shape
    x, y = center
    x0, y0 = max(0, round(x-radius_x)), max(0, round(y-radius_y))
    x1, y1 = min(w, round(x+radius_x)+1), min(h, round(y+radius_y)+1)
    if x0 >= x1 or y0 >= y1:
        return {"in_view":False, "pixels":0, "bbox":None}
    yy, xx = np.nonzero(mask[y0:y1,x0:x1])
    return {"in_view":True, "pixels":int(len(xx)), "bbox":
            [int(xx.min()+x0), int(yy.min()+y0), int(xx.max()+x0), int(yy.max()+y0)] if len(xx) else None}


def segment(mask, start, end):
    h,w = mask.shape
    vec = end-start
    length = np.linalg.norm(vec)
    normal = np.array([-vec[1],vec[0]]) / max(.001,length)
    count = max(2,round(length))
    sampled = []
    for t in np.linspace(.05,.95,count):
        p = start+vec*t
        xy = np.rint(p+np.arange(-3,4)[:,None]*normal).astype(int)
        xy = xy[(xy[:,0]>=0)&(xy[:,0]<w)&(xy[:,1]>=0)&(xy[:,1]<h)]
        if len(xy):
            sampled.append(bool(mask[xy[:,1],xy[:,0]].any()))
    return {"start":pos(start),"end":pos(end),"samples":len(sampled),"hit":sum(sampled),
            "fraction":round(sum(sampled)/len(sampled),3) if sampled else None}


def projected_arrow(segs):
    # A ground-plane homography through the axis and two parallel capsule edges.
    # u is a fraction of the 171 cm span, v a signed fraction of its 51 cm radius.
    rows=[]; values=[]
    for (u,v),(x,y) in zip(((0,0),(1,0),(0,1),(1,1),(0,-1),(1,-1)),segs):
        rows.extend([[u,v,1,0,0,0,-x*u,-x*v],[0,0,0,u,v,1,-y*u,-y*v]])
        values.extend([x,y])
    co=np.r_[np.linalg.lstsq(rows,values,rcond=None)[0],1].reshape(3,3)
    def at(u,v):
        p=co @ [u,v,1]
        return p[:2]/p[2]
    return [at(.51,.46),at(.51,-.46),at(.81,0)]


def unique_arrow(mask,arms,segs):
    a,b,head=arms
    others=list(zip(segs[::2],segs[1::2]))
    def distance(p,c,d):
        q=d-c
        return np.linalg.norm(p-c-np.clip(np.dot(p-c,q)/np.dot(q,q),0,1)*q)
    h,w=mask.shape
    result=[]
    for start,other in ((a,b),(b,a)):
        vec=head-start
        n=np.array([-vec[1],vec[0]])/np.linalg.norm(vec)
        hit=samples=0
        for t in np.linspace(.04,.95,max(8,round(np.linalg.norm(vec)))):
            p=start+vec*t
            if min(distance(p,c,d) for c,d in [*others,(other,head)])<3.1:
                continue
            coords=np.rint(p+np.arange(-1,2)[:,None]*n).astype(int)
            if any(x<0 or x>=w or y<0 or y>=h for x,y in coords):
                continue
            samples+=1
            hit+=bool(mask[coords[:,1],coords[:,0]].any())
        result.append({"start":pos(start),"tip":pos(head),"unique_hit":hit,"unique_samples":samples})
    return result


def template_percent(mask, foot, scale_x, scale_y, label_offset):
    # The four complete historical characters occupy x615..666, y261..272 on a 1280×695 PNG.
    # Allow only a two-pixel residual shift for glyph rasterization inside the projected label box.
    with Image.open(TEXT_REFERENCE) as im:
        old = near(np.asarray(im.convert("RGB"), dtype=np.int16)[260:274,613:668], [255,184,251], 18)
    template = np.asarray(Image.fromarray(old).resize(
        (max(1,round(old.shape[1]*scale_x)),max(1,round(old.shape[0]*scale_y))),
        Image.Resampling.NEAREST))
    h,w=mask.shape
    yy,xx=np.nonzero(template)
    if not len(xx):
        return None
    fractions=np.minimum(3,4*xx//template.shape[1])
    x0=round(foot[0]-27*scale_x)
    y0=round(foot[1]-label_offset-6.5*scale_y)
    best=None
    for dy in range(-2,3):
        for dx in range(-2,3):
            xp=xx+x0+dx
            yp=yy+y0+dy
            good=(xp>=1)&(xp<w-1)&(yp>=1)&(yp<h-1)
            hits=np.zeros(len(xx),dtype=bool)
            for a,b in ((0,0),(-1,0),(1,0),(0,-1),(0,1)):
                hits[good] |= mask[yp[good]+b,xp[good]+a]
            if best is None or np.sum(hits)>best[0]:
                by_char=[round(float(hits[fractions==i].mean()),3) for i in range(4)]
                best=(int(hits.sum()),by_char,dx,dy)
    return {"reference_pixels":len(xx),"matched":best[0],"by_character":best[1],
            "offset":[best[2],best[3]]}


def locate_flight(shaft, tips, trail):
    head,tail,left,right=trail
    # Measure the geometry at the logged position. The separate bounded search describes
    # command/readback displacement if the displayed shape does not lie at that position.
    # Exclude the tip junction and use both independent wing starts plus the rear shaft.
    p1=np.linspace(tail,head,15)[1:7]
    p2=np.concatenate([np.linspace(k,head,13)[1:9] for k in (left,right)])
    h,w=shaft.shape
    shift=np.arange(-48,49)
    dy,dx=np.meshgrid(shift,shift,indexing="ij")
    def scores(mask,pts):
        total=np.zeros(dx.shape,np.int32)
        for x,y in np.rint(pts).astype(int):
            hit=np.zeros(dx.shape,bool)
            for a,b in ((0,0),(1,0),(-1,0),(0,1),(0,-1)):
                xx=dx+x+a; yy=dy+y+b
                safe=(xx>=0)&(xx<w)&(yy>=0)&(yy<h)
                hit[safe]|=mask[yy[safe],xx[safe]]
            total+=hit
        return total
    sh=scores(shaft,p1); ar=scores(tips,p2)
    matched=sh+ar
    hi=matched.max()
    totals=np.where(matched==hi,dx*dx+dy*dy,10000)
    i,j=np.unravel_index(np.argmin(totals),totals.shape)
    k=len(shift)//2
    return {"tip":pos(head),"shaft":segment(shaft,tail,head),"tip_left":segment(tips,left,head),
            "tip_right":segment(tips,right,head),"sample_totals":[len(p1),len(p2)],
            "at_projection":[int(sh[k,k]),int(ar[k,k])],
            "best_nearby":{"offset":[int(dx[i,j]),int(dy[i,j])],"shaft":int(sh[i,j]),"tips":int(ar[i,j])}}


def analyze(image, row, label_offset, ui=None, flight=None):
    rgb=np.asarray(image.convert("RGB"),dtype=np.int16)
    h,w=rgb.shape[:2]
    sx=w/int(row["width"])
    sy=h/int(row["height"])
    px_scale=float(row["scale"])*sx
    py_scale=float(row["scale"])*sy
    def native(field):
        return points(row[field],sx,sy,h)
    feet=native("feet")
    plates=native("plates")
    ix=int(row["target"])-1
    target=feet[ix]
    labels=near(rgb,[255,184,251],18)
    reticles=near(rgb,[255,179,251],20)
    lines=near(rgb,[237,117,240],25)
    shift=-label_offset*py_scale
    if label_offset==174 and target[1]+shift<110*py_scale:
        shift=92*py_scale
    label_center=target+np.array([0,shift])
    if ui:
        label_center=np.array([float(ui["label_x"])*sx,h-float(ui["label_y"])*sy])
    segs=native("lines")
    caps=native("caps")
    seat_stats=[]
    for j in range(4):
        ink=near(rgb,SEAT_COLORS[j],18)
        seat_stats.append({"seat":j+1,"foot":pos(feet[j]),"plate":pos(plates[j]),
                           "plate_ink":shape(ink,plates[j],46*px_scale,15*py_scale),
                           "reticle_ink":shape(reticles,feet[j],13*px_scale,13*py_scale)})
    details={"png_size":[w,h],"source_viewport":[int(row["width"]),int(row["height"])],
             "areas":int(row["areas"]),"ordinary_shots":int(row["shots"]),"density":row["density"],
             "whole_frame_core_px":{"path":int(near(rgb,[237,117,240],15).sum()),
                                    "text_or_reticle":int(near(rgb,[255,184,251],15).sum())},
             "seats":seat_stats,"lock_label_center":pos(label_center),
             "lock_label_ink":shape(labels,label_center,(77 if label_offset==174 else 44)*px_scale,15*py_scale),
             "axis_and_sides":[segment(lines,a,b) for a,b in zip(segs[::2],segs[1::2])],
             "caps":[[segment(lines,a,b) for a,b in zip(cap,cap[1:])] for cap in (caps[:5],caps[5:])],
             "shot_ground_pixel":pos(native("shot_pos")[0])}
    if label_offset==174:
        details["label_dark_back"]=shape(near(rgb,[40,22,48],4),label_center,77*px_scale,17*py_scale)
        details["label_suffix_ink"]=shape(labels,label_center+[45*px_scale,0],15*px_scale,15*py_scale)
        details["initial_direction_arrow"]=unique_arrow(lines,projected_arrow(segs),segs)
    else:
        details["lock_text_template"]=template_percent(labels,target,px_scale/(695/1080),py_scale/(695/1080),label_offset*py_scale)
    if ui:
        details["label_log_tick"]=int(ui["tick"])
    anchors=[*caps,target,label_center]
    if flight:
        trace=points(flight["points"],sx,sy,h)
        details["flight_arrow"]=locate_flight(lines,near(rgb,[255,210,252],16),trace)
        details["flight_arrow"]["world_direction"]=[float(flight["dx"]),float(flight["dy"])]
        anchors.extend(trace)
    return details, anchors


def main(folder, out, label_offset):
    out.mkdir(parents=True,exist_ok=True)
    areas={}
    missing=[]
    data={"geometry":"Engine bottom-left xy converted to PNG top-left. No image registration. Target markers sampled at all four feet. Axis, sides and each cap segment use their true normal ±3 px, excluding each segment's first and last 5%.",
          "colors":{"path":[237,117,240],"reticle":[255,179,251],"text":[255,184,251]},
          "text_reference":str(TEXT_REFERENCE.relative_to(ARCHIVE)), "label_offset_design_px":label_offset,
          "seats":{},"missing_png":missing}
    imgs={}
    for viewer in range(1,5):
        log,=folder.glob(f"lua_player{viewer:02}_*.log")
        all_rows=list(records(log))
        shots=data["seats"][viewer]={}
        for label in LABELS:
            frames=[r for r in all_rows if r.get("event")=="ART_TRACK_FRAME" and r.get("label")==label and r.get("viewer")==str(viewer)]
            captures=[r for r in all_rows if r.get("event")=="ART_CAPTURE" and r.get("label")==label and r.get("seat")==str(viewer)]
            if not frames and not captures:
                shots[label]={"request":False}
                continue
            row,=frames
            request,=captures
            assert row["tick"]==request["tick"] and row["run"]==request["run"]
            assert data.setdefault("run",row["run"])==row["run"]
            path=folder/request["file"]
            entry={"request":True,"filename":path.name,"tick":int(row["tick"]),"offset":int(row["offset"]),
                   "key":row["key"],"target":int(row["target"]),"png":path.exists()}
            shots[label]=entry
            if not path.exists():
                missing.append(path.name)
                continue
            ui=[v for v in all_rows if v.get("event")=="ART_TRACK_UI" and v.get("key")==row["key"]
                and v["run"]==row["run"] and int(v["tick"])<=int(row["tick"])]
            flight=[v for v in all_rows if v.get("event")=="ART_TRACK_FLIGHT" and v.get("key")==row["key"]
                    and v.get("label")==label and v.get("viewer")==str(viewer) and v["tick"]==row["tick"]]
            with Image.open(path) as im:
                details, anchors=analyze(im,row,label_offset,ui[-1] if ui else None,flight[0] if flight else None)
                entry.update(details)
                imgs[viewer,label]=im.convert("RGB")
                areas[viewer,label]=anchors
            entry["sha256"]=hashlib.sha256(path.read_bytes()).hexdigest()
    (out/"四席追踪像素.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    cw,ch=440,220
    sheet=Image.new("RGB",(4*cw,len(LABELS)*(ch+24)),(23,25,30))
    draw=ImageDraw.Draw(sheet)
    for i,label in enumerate(LABELS):
        for viewer in range(1,5):
            x,y=(viewer-1)*cw,i*(ch+24)
            ident=(viewer,label)
            frame=data["seats"][viewer][label]
            draw.text((x+8,y+5),f"P{viewer}   {label}   "+(f"tick {frame['tick']}" if frame.get("request") else "no request"),
                      fill=(236,236,239))
            if ident not in imgs:
                draw.text((x+8,y+77),"PNG unavailable",fill=(255,188,160))
                continue
            anchors=np.asarray(areas[ident]); center=(anchors.min(0)+anchors.max(0))/2
            im=imgs[ident]; w,h=im.size
            cx=int(np.clip(round(center[0]),cw//2,w-cw//2))
            cy=int(np.clip(round(center[1]),ch//2,h-ch//2))
            sheet.paste(im.crop((cx-cw//2,cy-ch//2,cx+cw//2,cy+ch//2)),(x,y+24))
    sheet.save(out/"四席追踪原尺寸裁图.png")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--label-offset",type=float,default=127)
    args=parser.parse_args()
    main(args.room,args.out,args.label_offset)

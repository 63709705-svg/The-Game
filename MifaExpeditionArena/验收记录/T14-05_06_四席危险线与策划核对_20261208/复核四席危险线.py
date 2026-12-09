"""Reconcile each original client's PNG with its local projection and the shared boss damage ledger."""
import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image


LABELS = ("danger_mix","fan1_t12","fan2_t4","fan2_t17")
EXTRA = ("fan1_t2","fan1_t5","fan2_t3","wing3_t1","wing3_t3","wing3_t6","wing3_t10")
COLORS = ((126,235,221),(241,198,129),(171,194,248),(237,174,196))


def records(path):
    out = []
    for line in path.read_text(encoding="utf-8",errors="replace").splitlines():
        if "[MIFA]" in line:
            out.append(dict(re.findall(r"(\w+)=([^\s]+)",line.split("[MIFA]",1)[1])))
    return out


def matching(rows, event, **fields):
    return [r for r in rows if r.get("event")==event and all(r.get(k)==str(v) for k,v in fields.items())]


def only(rows, event, **fields):
    found = matching(rows,event,**fields)
    assert len(found)==1,(event,fields,len(found))
    return found[0]


def luminance(pixels):
    s = pixels/255.
    s = np.where(s<=.04045,s/12.92,((s+.055)/1.055)**2.4)
    return s @ [.2126,.7152,.0722]


def clip(a, vector, w, h):
    low, high = 0.,1.
    for anchor,delta,maximum in zip(a,vector,(w-1,h-1)):
        if abs(delta)<.000001:
            if not 0<=anchor<=maximum: return None
        else:
            t1,t2=sorted((-anchor/delta,(maximum-anchor)/delta))
            low,high=max(low,t1),min(high,t2)
    return (low,high) if low<=high else None


def scan(path,view,badges,viewer,wing,stone=None):
    with Image.open(path) as src:
        rgb=np.asarray(src.convert("RGB"),dtype=np.int16)
    h,w=rgb.shape[:2]
    sx,sy=w/int(view[0]["width"]),h/int(view[0]["height"])
    seg=[]
    for lane in sorted(view,key=lambda r:int(r["lane"])):
        for edge,chunk in enumerate(lane["points"].split("|"),1):
            x1,y1,x2,y2=map(float,chunk.split(","))
            a=np.array([x1*sx,h-y1*sy])
            b=np.array([x2*sx,h-y2*sy])
            seg.append((int(lane["lane"]),edge,a,b-a))
    core=np.max(abs(rgb-[255,158,44]),axis=2)<=20
    dark=np.max(abs(rgb-[30,22,32]),axis=2)<=12
    boxes=stone or [[round(.16*w),round(.61*h),round(.89*w),round(.89*h)]]
    def inside(q,box):
        return box[0]<=q[0]<=box[2] and box[1]<=q[1]<=box[3]
    def distance(p,a,d):
        ratio=np.clip(np.dot(p-a,d)/np.dot(d,d),0,1)
        return np.linalg.norm(p-a-ratio*d)
    badges_xy=np.array([[float(b["sx"])*sx,h-float(b["sy"])*sy] for b in badges])
    results=[];wing_rows=[]
    for j,(key,edge,a,d) in enumerate(seg):
        cut=clip(a,d,w,h)
        row=dict(lane=key,edge=edge,start=[round(float(q),2) for q in a],end=[round(float(q),2) for q in a+d],
                 visible_fraction=0,screen_samples=0,screen_orange=0,actor_or_hud_samples=0,actor_or_hud_orange=0,
                 samples=0,orange=0,shadow=0)
        results.append(row)
        if cut is None: continue
        lo,hi=cut
        length=np.linalg.norm(d)
        n=np.array([-d[1],d[0]])/length
        row["visible_fraction"]=round(float(hi-lo),4)
        row["clipped_at_start"]=bool(lo>0)
        row["clipped_at_end"]=bool(hi<1)
        for t in np.linspace(lo,hi,max(2,round((hi-lo)*length/2))):
            center=a+t*d
            if not (10<=center[0]<w-10 and 10<=center[1]<h-10): continue
            offsets=np.arange(-9,10)
            idx=np.rint(center+offsets[:,None]*n).astype(int)
            xx,yy=idx.T
            cc=offsets[(abs(offsets)<=3)&core[yy,xx]]
            dd=offsets[(abs(offsets)<=6)&dark[yy,xx]]
            if len(cc): dd=[q for q in dd if min(abs(cc-q))<=4]
            else: dd=[]
            found=bool(len(cc))
            row["screen_samples"]+=1
            row["screen_orange"]+=int(found)
            # The unit and overhead HUD occupy a different foreground from stone.
            ax=center[0]-badges_xy[:,0];ay=center[1]-badges_xy[:,1]
            over_unit=np.any((abs(ax)<h*.065)&(ay>=-h*.145)&(ay<h*.055))
            over_hud=(center[1]<h*.215 or (center[0]<.165*w and center[1]>.76*h)
                      or (center[1]>.92*h and (.36*w<center[0]<.64*w or center[0]>.76*w)))
            if over_unit or over_hud:
                row["actor_or_hud_samples"]+=1
                row["actor_or_hud_orange"]+=int(found)
            elif any(inside(center,box) for box in boxes):
                row["samples"]+=1;row["orange"]+=int(found);row["shadow"]+=int(bool(dd))
            if not wing or not inside(center,wing) or over_hud: continue
            flank_idx=np.flatnonzero(abs(offsets)>=7)
            if any(distance(q,aa,delta)<4 for q in idx[flank_idx] for k,(_,_,aa,delta) in enumerate(seg) if k!=j):
                continue
            pix=rgb[yy[flank_idx],xx[flank_idx]];lum=luminance(pix)
            warm=(pix[:,0]>=160)&(pix[:,1]>=90)&(pix[:,0]-pix[:,2]>=50)&(lum>=.34)
            sides=int(np.sum(warm[:3])>=2)+int(np.sum(warm[3:])>=2)
            if not sides: continue
            bg=np.median(lum[warm])
            idx2=np.unique(np.r_[cc,dd].astype(int)+9)
            vals=luminance(rgb[yy[idx2],xx[idx2]]) if found else []
            ratio=max((max(q,bg)+.05)/(min(q,bg)+.05) for q in vals) if len(vals) else None
            wing_rows.append(dict(lane=key,edge=edge,x=int(round(center[0])),y=int(round(center[1])),sides=sides,orange=found,
                                  dark=bool(dd),contrast=round(float(ratio),3) if ratio else None))
    own=next(b for b in badges if int(b["actor"])==viewer)
    x=int(round(float(own["sx"])*sx));y=int(round(h-float(own["sy"])*sy))
    yy,xx=np.ogrid[:h,:w]
    radius=(xx-x)**2+(yy-y)**2
    annulus=(radius>=(h*.014)**2)&(radius<=(h*.08)**2)
    ink=int(np.sum(annulus&(np.max(abs(rgb-COLORS[viewer-1]),axis=2)<=12)))
    return dict(file=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),size=[w,h],
                stone_rectangles=boxes,registration=[0,0],method="native finite segment, normal cross-sections, no registration",
                strokes=results,own_foot=[x,y],own_color_pixels_near_foot=ink,wing_roi=wing,wing_rows=wing_rows)


def ledger(data):
    results=[]
    for wave in (1,2):
        ps=matching(data,"ART_FAN_PROBE",wave=wave)
        assert len(ps)==4
        group=ps[0]["group"]
        warns=matching(data,"BOSS_WARN",group=group,kind="barrage",stage=1)
        assert len(warns)==3
        for s in warns:
            fire=only(data,"BOSS_FIRE",key=s["key"])
            assert int(fire["tick"])-int(s["warned"] if "warned" in s else s["at"])==28
        for p in ps:
            x,y=float(p["x"]),float(p["y"])
            allowed=[]
            for s in warns:
                rx,ry=x-float(s["x"]),y-float(s["y"])
                vx,vy=float(s["dx"]),float(s["dy"])
                u=max(0,min(float(s["span"]),rx*vx+ry*vy))
                if (rx-vx*u)**2+(ry-vy*u)**2<=float(s["radius"])**2: allowed.append(s["key"])
            expected=p["expected"]=="hit"
            assert allowed==([p["key"]] if expected else []),(wave,p,allowed)
            ends=[r for s in warns for r in matching(data,"BOSS_SHOT_END",key=s["key"],hit=p["seat"],reason="hit")]
            paid=[r for s in warns for r in matching(data,"DAMAGE_APPLIED",key=s["key"],target=p["seat"])]
            result=only(data,"ART_FAN_RESULT",wave=wave,seat=p["seat"])
            held_until=int(result["tick"])
            later=[dict(tick=int(r["tick"]),key=r["key"],amount=float(r["amount"])) for r in paid if int(r["tick"])>held_until]
            ends=[r for r in ends if int(r["tick"])<=held_until]
            paid=[r for r in paid if int(r["tick"])<=held_until]
            assert len(ends)==len(paid)==int(expected)
            if expected: assert ends[0]["key"]==paid[0]["key"]==p["key"] and float(paid[0]["amount"])>0
            results.append(dict(wave=wave,group=int(group),seat=int(p["seat"]),zone=p["expected"],key=p["key"],
                                offset=float(p["offset"]),radius=float(p["radius"]),resolved=bool(ends),
                                amount=float(paid[0]["amount"]) if paid else 0,
                                hp_before=float(result["hp_before"]),hp_after=float(result["hp_after"]),
                                held_until=held_until,after_position_change=later))
    return results


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder",type=Path)
    ap.add_argument("--captures",type=Path)
    ap.add_argument("--wing-rois",type=Path,help="JSON mapping actual PNG name to [left,top,right,bottom] after visual review")
    ap.add_argument("--stone-rois",type=Path,help="JSON mapping PNG name to a list of visible stone rectangles")
    ap.add_argument("--out",type=Path,required=True)
    args=ap.parse_args();wings=json.loads(args.wing_rois.read_text(encoding="utf-8")) if args.wing_rois else {}
    stone=json.loads(args.stone_rois.read_text(encoding="utf-8")) if args.stone_rois else {}
    results={"seats":{},"missing":[]}
    logpaths=sorted(args.folder.glob("lua_player??_*.log")) or sorted(args.folder.glob("P?.log"))
    assert len(logpaths)==4
    for viewer,log in enumerate(logpaths,1):
        data=records(log)
        end=only(data,"ART_TEST_END")
        assert end["client"]==str(viewer) and end["owners"]=="4" and end["failures"]=="0"
        if viewer==1: results["run"]=end["run"]
        assert end["run"]==results["run"]
        outcome=ledger(data)
        if viewer==1: results["contacts"]=outcome
        else: assert outcome==results["contacts"]
        if matching(data,"ART_CAPTURE",label="wing3_t3"):
            third=matching(data,"BOSS_WARN",group=3,kind="barrage",stage=1)
            assert len(third)==3
            for warn in third:
                fire=only(data,"BOSS_FIRE",key=warn["key"])
                assert int(fire["tick"])-int(warn["at"])==28
            center=sorted(third,key=lambda r:int(r["id"]))[1]["key"]
            only(data,"BOSS_SHOT_END",key=center,hit=1,reason="hit")
            paid=only(data,"DAMAGE_APPLIED",key=center,target=1)
            wing_contact=dict(key=center,seat=1,amount=float(paid["amount"]),tick=int(paid["tick"]))
            if viewer==1: results["wing_comparison_contact"]=wing_contact
            else: assert wing_contact==results["wing_comparison_contact"]
        seat={"log":log.name,"cases":int(end["cases"]),"captures":{}}
        results["seats"][viewer]=seat
        labels=LABELS+tuple(s for s in EXTRA if matching(data,"ART_CAPTURE",label=s,seat=viewer))
        for label in labels:
            shot=only(data,"ART_CAPTURE",label=label,seat=viewer)
            view=matching(data,"ART_FAN_PIXELS",label=label,viewer=viewer)
            badges=matching(data,"ART_FAN_SEAT",label=label,viewer=viewer)
            layers=only(data,"ART_FAN_LAYERS",label=label,viewer=viewer)
            assert len(view)==3 and len(badges)==4 and len({r["key"] for r in view})==3
            assert all(v["tick"]==shot["tick"] and v["run"]==end["run"] for v in view+badges+[layers])
            assert layers["density"]==("full" if label.startswith(("fan2","wing3")) else "low"),(viewer,label,layers["density"])
            file=shot["file"]; path=(args.captures or args.folder)/file
            if not path.is_file():
                results["missing"].append(file)
                continue
            m=scan(path,view,badges,viewer,wings.get(file),stone.get(file))
            m.update(tick=int(shot["tick"]),group=int(view[0]["group"]),warned=int(view[0]["warned"]),
                     fire_at=int(view[0]["fire_at"]),areas=int(layers["areas"]),player_shots=int(layers["player_shots"]),density=layers["density"],
                     identities=[{k:int(b[k]) for k in ("actor","nameplate","ring","arrow")} for b in badges])
            seat["captures"][label]=m
            print(viewer,label,"offset",m["registration"],"ground",[(s["orange"],s["samples"]) for s in m["strokes"]])
    args.out.write_text(json.dumps(results,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()

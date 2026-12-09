"""Archive a real two-owner run and compare aligned mint label pixels at five controlled render stages."""
from pathlib import Path
from hashlib import sha256
import argparse
import json
import re
import shutil
import sys
import numpy as np
from PIL import Image

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
sys.path.insert(0,str(PROJECT/"playtest_assets"))
from verify_shard_pair import verify

STAGES={"single17":[17],"gem":[],"separate":[17,88],"overlap":[17,88],"single88":[88]}
FIELDS=re.compile(r"\b(\w+)=([^\s]+)")

def write(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+"\n",encoding="utf8")

def copy_verified(src,dst):
    digest=sha256(src.read_bytes()).hexdigest()
    if not dst.exists():shutil.copyfile(src,dst)
    assert sha256(dst.read_bytes()).hexdigest()==digest,(src,dst)
    return digest

def crops(folder,r):
    with Image.open(folder/r["file"]) as im:
        assert im.size==(1280,720)
        pixels=np.asarray(im.convert("RGB"),dtype=np.int16)
    result=[]
    for item in r["labels"]:
        x,y=item["pixel_center"]
        rx,ry=r["pixel_half_width"],r["pixel_half_height"]
        crop=pixels[y-ry:y+ry+1,x-rx:x+rx+1]
        assert crop.shape[:2]==(2*ry+1,2*rx+1)
        # The project's pickup label is RGB 174/255/227. Solid mint pixels distinguish it from the darker gem.
        mask=np.abs(crop-[174,255,227]).sum(axis=2)<33
        result.append(mask)
    return result

def archive(room,photos,out):
    out.mkdir(parents=True,exist_ok=True)
    native=verify(room,photos)
    assert native["运行编号"]==room.name
    fingerprints={}
    for c in native["双端证据"]:
        for name in c["screenshots"]:
            fingerprints[name]=copy_verified(photos/name,out/name)
        fingerprints[c["log"]]=copy_verified(room/c["log"],out/c["log"])
    version=json.loads((out/"运行版本.json").read_text(encoding="utf-8-sig"))
    expected={Path(q.get("path") or q["file"]).name:q["sha256"].lower() for q in version["source_files"]}
    assert version["room"]==room.name
    for name in ("mifa_shard_pair_check.lua","mifa_shard_popup_capture.lua","mifa_shard_popup_layers.lua"):
        if name in expected:
            dest=out/name
            src=dest if dest.is_file() else PROJECT/"maps/EntryMap/script"/name
            assert sha256(src.read_bytes()).hexdigest()==expected[name],name
            fingerprints[name]=copy_verified(src,dest)
    sources=[HERE.parent/"回营/经验HUD修后.lua",HERE/"mifa_growth_view.lua",HERE/"G层级保护/mifa_growth_view.lua"]
    growth=next(p for p in sources if sha256(p.read_bytes()).hexdigest()==expected["mifa_growth_view.lua"])
    fingerprints["mifa_growth_view.lua"]=copy_verified(growth,out/"mifa_growth_view.lua")
    assert all(digest==expected[name] for name,digest in fingerprints.items() if name.endswith(".lua"))
    byseat={}
    for c in native["双端证据"]:
        seat=str(c["seat"]);frames={};end=[]
        for line in (room/c["log"]).open(encoding="utf-8-sig",errors="replace"):
            if " event=SHARDPAIR_POPUP_" not in line:continue
            data=dict(FIELDS.findall(line))
            assert data["run"]==room.name and data["client"]==seat
            if data["event"]=="SHARDPAIR_POPUP_END":
                end.append(data)
                continue
            stage=data["stage"]
            assert data["seat"]==seat and stage in STAGES and stage not in frames and int(data["total"])==4
            name=f"shardpair_{room.name}_p{seat}_popup_{stage}.png"
            fingerprints[name]=copy_verified(photos/name,out/name)
            w,h,scale=map(float,[data["width"],data["height"],data["scale"]])
            def pivot(x,y):return [round(float(x)*1280/w),round(720-float(y)*720/h)]
            labels=[dict(amount=int(data[f"amount{i}"]),age=int(data[f"age{i}"]),
                         pixel_center=pivot(data[f"sx{i}"],data[f"sy{i}"])) for i in range(1,int(data["count"])+1)]
            assert [p["amount"] for p in labels]==STAGES[stage]
            assert all(0<=p["age"]<20 for p in labels)
            if stage=="overlap":assert labels[0]["pixel_center"]==labels[1]["pixel_center"]
            if stage=="separate":assert labels[0]["pixel_center"]!=labels[1]["pixel_center"]
            assert bool(int(data["gem"]))==(stage!="single17")
            row=dict(tick=int(data["tick"]),stage=stage,file=name,labels=labels,
                     gem_pixel_center=pivot(data["gx"],data["gy"]) if int(data["gem"]) else None,
                     pixel_half_width=round(85*scale*1280/w),pixel_half_height=round(23*scale*720/h))
            row["mint_pixels"]=[int(mask.sum()) for mask in crops(out,row)]
            frames[stage]=row
        assert set(frames)==set(STAGES) and len(end)==1 and end[0]["labels"]=="6" and end[0]["photos"]=="5" and end[0]["total"]=="4"
        byseat[seat]=frames
    write(out/"双端实机回执.json",dict(room=room.name,native=native,frames=byseat,sha256=fingerprints))
    print(room.name,len(fingerprints),[(s,{n:r["mint_pixels"] for n,r in rs.items()}) for s,rs in byseat.items()])

def agreement(first,second):
    assert first.shape==second.shape
    # Compare translated glyph cores only. Include both masks in the denominator, including unmatched pixels.
    best=(0,0,0); h,w=first.shape
    padded=np.pad(second,4)
    for dy in range(-4,5):
        for dx in range(-4,5):
            other=padded[4+dy:4+dy+h,4+dx:4+dx+w]
            common=int((first&other).sum())
            if common>best[0]:best=(common,dx,dy)
    den=int(first.sum()+second.sum())
    return dict(e_pixels=int(first.sum()),f_pixels=int(second.sum()),common=best[0],shift=list(best[1:]),
                dice=round(2*best[0]/den,5) if den else None)

def compare(ef,ff):
    e,f=[json.loads((p/"双端实机回执.json").read_text(encoding="utf8")) for p in (ef,ff)]
    assert all(e["sha256"][n]==f["sha256"][n] for n in ("mifa_shard_pair_check.lua","mifa_shard_popup_capture.lua"))
    data={}
    for seat in ("1","2"):
        data[seat]={}
        for name in STAGES:
            ar,br=e["frames"][seat][name],f["frames"][seat][name]
            a,b=crops(ef,ar),crops(ff,br)
            data[seat][name]=[agreement(x,y) for x,y in zip(a,b,strict=True)]
    write(HERE/"双端拾取画面对照.json",dict(rooms=[e["room"],f["room"]],masks=data,source_hashes={n:e["sha256"][n] for n in ("mifa_shard_pair_check.lua","mifa_shard_popup_capture.lua")}))
    print(json.dumps(data,ensure_ascii=False))

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="action",required=True)
    r=sub.add_parser("archive");r.add_argument("room",type=Path);r.add_argument("photos",type=Path);r.add_argument("out",type=Path)
    v=sub.add_parser("compare");v.add_argument("e",type=Path);v.add_argument("f",type=Path)
    args=ap.parse_args()
    if args.action=="archive":archive(args.room,args.photos,args.out)
    else:compare(args.e,args.f)

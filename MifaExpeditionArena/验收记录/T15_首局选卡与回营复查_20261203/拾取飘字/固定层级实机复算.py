"""Compare three repeated frozen PNGs of the same F module taking the native-create and native-reuse paths."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import runpy
import numpy as np
from PIL import Image

HERE=Path(__file__).resolve().parent
common=runpy.run_path(str(HERE/"核对双端拾取画面.py"))
groups=("clean_same","clean_changed","gem_first","gem_later","button_first","button_later","button_high")
fields=re.compile(rb"\b(\w+)=([^\s]+)")

def channels(a,b):
    delta=np.abs(a.astype(int)-b.astype(int)).max(axis=2)
    def mask(x,target):return np.abs(x.astype(int)-target).sum(axis=2)<33
    m,n=mask(a,[174,255,227]),mask(b,[174,255,227])
    return dict(all_pixels=int(delta.size),exact_rgb_differences=int((delta>0).sum()),changed_more_than_8=int((delta>8).sum()),
                changed_more_than_32=int((delta>32).sum()),worst_channel=int(delta.max()),mint_before=int(m.sum()),
                mint_after=int(n.sum()),mint_common=int((m&n).sum()),mint_differences=int((m^n).sum()))

def visual(folder,frames):
    pics=[]
    for r in frames:
        with Image.open(folder/r["file"]) as im:
            assert im.size==(1280,720)
            pixels=np.asarray(im.convert("RGB"))
        x=round(r["x1"]*1280/r["width"]);y=round(720-r["y1"]*720/r["height"])
        rx,ry=round(99*1280/r["width"]),round(33*720/r["height"])
        box=pixels[y-ry:y+ry+1,x-rx:x+rx+1]
        assert box.shape==(ry*2+1,rx*2+1,3)
        pics.append(box)
    summary=dict(repeat_differences=[channels(pics[0],im) for im in pics[1:]],
                 roi_sha256=[sha256(im.tobytes()).hexdigest() for im in pics],
                 dominant_rgb_top_left=np.median(pics[0][:6,:12],axis=(0,1)).tolist())
    return np.median(np.stack(pics),axis=0).astype(np.uint8),summary

def memo(report):
    seats=report["seats"];room=report["room"]
    guarded=bool(seats["1"]["clean_same"].get("native_bindings",{}).get("policy")=="trailing")
    version="G" if guarded else "F"
    trials=[t for r in seats.values() for g in r.values() for t in g["trials"].values()]
    have=sum(len(t["pixels"]["landed"]) for t in trials)
    max_repeat=max(d["changed_more_than_8"] for t in trials for d in t["pixels"]["repeat_differences"])
    names={"clean_same":"干净背景、复用同额","clean_changed":"干净背景、复用变额","gem_first":"先创建灵屑","gem_later":"后创建灵屑",
           "button_first":"先创建按钮","button_later":"后创建普通按钮","button_high":"后创建显式高层按钮"}
    out=[f"# {version} 双端固定画面的原生层级对照",
         f"同一台设备的两个真实客户端分别使用正式 {version} 模块。每个席位把 17 和 88 两条飘字固定在同一坐标，分别走首次新建和此前已归还标签的分支。固定图层遮住活动场景，每次截图都读取两个真实控件的句柄、绝对坐标、可见性、同父兄弟位置和文字金额。正式玩法的五笔真实拾取仍合计 22，回营归零。",
         f"双端请求 {3*len(trials)} 张固定图，原生截图目录实际写出 {have} 张。每组每席至少有两张实图。读到的重复照片之间，每个 RGB 通道差大于 8 的像素最多 {max_repeat} 个。比较框包含 5,985 个像素，各路径先取重复照片的逐像素中位数。下表列出新建与已预用标签路径之间的差异。",
         "| 场景 | P1 真实复用数 / 两次绑定 | P2 真实复用数 / 两次绑定 | P1 / P2 通道差大于8的像素 | P1 / P2 文字核心差异像素 |",
         "| --- | ---: | ---: | ---: | ---: |"]
    for g in groups:
        a,b=seats["1"][g],seats["2"][g];da,db=a["fresh_vs_warm"],b["fresh_vs_warm"]
        out.append(f"| {names[g]} | {a['actual_calls']['warm']['reused']} / 2 | {b['actual_calls']['warm']['reused']} / 2 | {da['changed_more_than_8']} / {db['changed_more_than_8']} | {da['mint_differences']} / {db['mint_differences']} |")
    if guarded:
        note="G 在借回时读取原生同父子列表。遇到后来创建的其它控件后停止向前查找，只有安全位置的空闲标签能复用。晚插灵屑、普通按钮和显式高层按钮组由新的原生标签显示，其他四组均借回原来的两枚句柄。"
    else:
        note="F 在七组中均借回原来的两枚原生句柄。晚插灵屑和普通按钮组，两个真实客户端都出现持续的文字遮挡。尝试先改深度再恢复，或用另一组已复用句柄调整父节点后挂回，真实图片仍保持原遮挡。换父虽改变 SDK 兄弟列表的位置，两个客户端的像素均未恢复。"
    doc="\n\n".join(out[:3])+"\n\n"+"\n".join(out[3:])+"\n\n"+note
    links=[]
    for g,s in (("gem_later","1"),("button_later","2")):
        for mode,label in (("fresh","新建"),("warm","预用后")):
            name=next(q["file"] for q in seats[s][g]["trials"][mode]["frames"] if q["sha256"])
            links.append(f"[P{s} {names[g]}，{label}]({name})")
    doc+="\n\n"+" · ".join(links)+" · [全量原图指纹、句柄与逐像素结果](固定画面新建与复用.json) · [运行源码指纹](运行版本.json)\n"
    return doc

def analyze(room,images,out):
    common["archive"](room,images,out)
    report=dict(room=room.name,seats={})
    for number in (1,2):
        seat=str(number);log=next(room.glob(f"lua_player0{seat}*.log"))
        stages={};counters={};finished=[];reparents={};bindings={}
        for raw in log.open("rb"):
            if b" event=PICKUP_LAYERS_" not in raw:continue
            d={k.decode():v.decode() for k,v in fields.findall(raw)}
            assert d["run"]==room.name and d["client"]==seat
            if d["event"]=="PICKUP_LAYERS_END":
                finished.append(d);continue
            g,path=d["group"],d["path"];assert g in groups
            if d["event"]=="PICKUP_LAYERS_BINDINGS":
                assert g not in bindings and path=="warm"
                matches=sum(d["bound"+str(i)] in (d["seed1"],d["seed2"]) for i in (1,2))
                assert matches==int(d["matched"])
                bindings[g]={k:d[k] for k in ("policy","matched","equal","seed1","seed2","bound1","bound2")}
                continue
            if d["event"]=="PICKUP_LAYERS_REPARENT":
                assert g in ("gem_later","button_later") and g not in reparents
                reparents[g]={k:v for k,v in d.items() if k in ("ok","before1","before2","after1","after2","reason")}
                continue
            if d["event"]=="PICKUP_LAYERS_CACHE":
                measures={k:int(d[k]) for k in ("created","acquired","reused","rebind_same","rebind_changed","returned","removed","remaining")}
                for k in ("sibling_checks","sibling_fallbacks"):
                    if k in d:measures[k]=int(d[k])
                assert (g,path) not in counters and measures["remaining"]==0 and measures["created"]==measures["removed"]
                assert measures["acquired"]==measures["returned"]==measures["created"]+measures["reused"]
                counters[g,path]=measures
                continue
            assert d["event"]=="PICKUP_LAYERS_FRAME" and d["seat"]==seat and d["amount1"]=="17" and d["amount2"]=="88"
            assert d["visible1"]==d["visible2"]=="1" and d["uid1"]!=d["uid2"]
            row={k:float(d[k]) for k in ("width","height","x1","y1","x2","y2")}
            row.update({k:int(d[k]) for k in ("index1","index2","object_index","photo")})
            row.update({k:d[k] for k in ("uid1","uid2","marker")})
            assert row["index1"]!=row["index2"] and min(row["index1"],row["index2"])>0
            assert row["x1"]==row["x2"] and row["y1"]==row["y2"] and int(d["photo"]) in (1,2,3)
            name=f"popuplayers_{room.name}_p{seat}_{g}_{path}_{d['photo']}.png"
            row["file"]=name
            row["sha256"]=common["copy_verified"](images/name,out/name) if (images/name).is_file() else None
            stages.setdefault((g,path),[]).append(row)
        guarded="sibling_checks" in counters["clean_same","warm"]
        if guarded:assert not reparents and set(bindings)==set(groups)
        else:assert set(reparents)=={"gem_later","button_later"}
        count=sum(r["ok"]=="1" for r in reparents.values())
        base=42 if guarded else 48
        assert len(finished)==1 and finished[0]["groups"]=="7" and int(finished[0]["photos"])==base+3*count and finished[0]["total"]=="4"
        counts={"fresh":7,"warm":7,"object":2}
        if not guarded:counts["reparent"]=2
        assert Counter(path for _,path in counters)==counts
        results={}
        for g in groups:
            paths=["fresh","warm"]+(["depth_control"] if g in reparents else [])
            if g in reparents and reparents[g]["ok"]=="1":paths.append("reparent_control")
            trials={};pictures={}
            for p in paths:
                rows=stages[g,p];assert [r["photo"] for r in rows]==[1,2,3]
                assert len({(r["x1"],r["y1"],r["uid1"],r["uid2"]) for r in rows})==1
                landed=[r for r in rows if r["sha256"]]
                assert len(landed)>=2,(seat,g,p,"insufficient repeated PNGs")
                pic,repeat=visual(out,landed);pictures[p]=pic
                repeat["landed"]=[r["photo"] for r in landed]
                trials[p]=dict(frames=rows,pixels=repeat)
            assert {k:counters[g,"fresh"][k] for k in ("acquired","created","reused")}==dict(acquired=2,created=2,reused=0)
            m=counters[g,"warm"]
            borrow=2 if not guarded or g in ("clean_same","clean_changed","gem_first","button_first") else 0
            assert (m["acquired"],m["created"],m["reused"])==(4,4-borrow,borrow) and m["rebind_same"]+m["rebind_changed"]==borrow
            assert m["rebind_same"]==(borrow if g in ("clean_same","gem_first","button_first","button_high") else 0)
            if guarded:
                assert int(bindings[g]["matched"])==borrow and bindings[g]["policy"]=="trailing"
                assert m["sibling_checks"]==m["reused"]+m["sibling_fallbacks"]
                assert (m["sibling_fallbacks"]==0 if borrow else 1<=m["sibling_fallbacks"]<=2)
            if borrow:
                assert all(trials["fresh"]["frames"][0][key]!=trials["warm"]["frames"][0][key] for key in ("uid1","uid2"))
            if "depth_control" in paths:
                assert all(trials["warm"]["frames"][0][k]==trials["depth_control"]["frames"][0][k] for k in ("uid1","uid2"))
            results[g]=dict(trials=trials,actual_calls={p:counters[g,p] for p in ("fresh","warm")},fresh_vs_warm=channels(pictures["fresh"],pictures["warm"]))
            if g in bindings:results[g]["native_bindings"]=bindings[g]
            if "depth_control" in paths:results[g]["fresh_vs_depth_control"]=channels(pictures["fresh"],pictures["depth_control"])
            if g in reparents:
                assert counters[g,"reparent"]["reused"]==2 and counters[g,"reparent"]["rebind_changed"]==2
                results[g]["reparent_call"]=reparents[g]
            if "reparent_control" in paths:
                results[g]["fresh_vs_reparent_control"]=channels(pictures["fresh"],pictures["reparent_control"])
        assert len(stages)==base//3+count
        report["seats"][seat]=results
    common["write"](out/"固定画面新建与复用.json",report)
    (out/"固定画面与原生层级.md").write_text(memo(report),encoding="utf8")
    for s,res in report["seats"].items():
        print(s,{g:(p["fresh_vs_warm"]["changed_more_than_8"],p.get("fresh_vs_depth_control",{}).get("changed_more_than_8")) for g,p in res.items()})

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("room","photos","out"):ap.add_argument(n,type=Path)
    a=ap.parse_args();analyze(a.room,a.photos,a.out)

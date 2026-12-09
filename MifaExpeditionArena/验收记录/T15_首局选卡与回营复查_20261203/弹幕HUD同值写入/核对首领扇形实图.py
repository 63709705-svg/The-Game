"""Compare the actual boss edge fixture at the same warning, with native damage and HUD-colour masks."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys

import numpy as np
from PIL import Image, ImageFilter

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"playtest_assets"))
from verify_boss import edge_run
from verify_build import events,load,one

COLOURS={"barrage":{"橙色弹道":(255,158,44)},
         "tracking":{"紫色轮廓":(237,117,240),"锁定环":(255,179,251),"锁定文字":(255,184,251)}}


def dump(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


def verified_copy(src,dest):
    digest=sha256(src.read_bytes()).hexdigest()
    if not dest.exists():shutil.copyfile(src,dest)
    assert sha256(dest.read_bytes()).hexdigest()==digest,(src,dest)
    return digest


def archive(room,photos,dest):
    checks=edge_run(room)
    assert checks["run"]==room.name
    log,=room.glob("lua_player*.log")
    rows=load(log,"BOSS_TEST")
    ref=checks["barrage_boundary"]["inside"]; lock=checks["pauses"]["warning"]
    dest.mkdir(exist_ok=True,parents=True)
    digests={log.name:verified_copy(log,dest/log.name)};observations={}
    for mode,key,tag in (("barrage",ref["key"],"BOSS_EDGE_PROBE"),("tracking",lock["key"],"BOSS_PAUSE_PROBE")):
        probe=one(rows,tag,key=key) if mode=="barrage" else one(rows,tag,key=key,point="warning")
        warning=one(rows,"BOSS_WARN",key=key)
        group=[w for w in events(rows,"BOSS_WARN",round=warning["round"],group=warning["group"]) if w["kind"]==mode]
        group.sort(key=lambda w:int(w["id"]))
        geometry=[{k:float(w[k]) for k in ("x","y","dx","dy","span","radius")} for w in group]
        marks=events(rows,"BOSS_EDGE_CAPTURE",key=key) if mode=="barrage" else []
        offsets={"barrage_06":6,"barrage":14,"barrage_22":22}
        if marks:
            assert [m["label"] for m in marks]==list(offsets)
            for m in marks:
                assert int(m["observed"])==int(probe["tick"]) and int(m["elapsed"])==offsets[m["label"]]
                assert int(m["tick"])==int(probe["tick"])+int(m["elapsed"])<int(m["fire_at"])==int(warning["fire_at"])
        repeats={}
        for label,tick in ([(r["label"],int(r["tick"])) for r in marks] if marks else [(mode,int(probe["tick"]))]):
            name=f"boss_{room.name}_{label}.png"
            if (photos/name).is_file():
                sig=verified_copy(photos/name,dest/name);digests[name]=sig
                with Image.open(dest/name) as im:dim=list(im.size)
                masks=colour_masks(dest/name,mode)
                repeats[label]=dict(file=name,sha256=sig,size=dim,tick=tick,
                    core_pixels={kind:int(mask.sum()) for kind,mask in masks.items()})
            else:repeats[label]=dict(file=name,sha256=None,size=None,tick=tick)
        visible_files=[p for p in repeats.values() if p["sha256"]]
        assert visible_files,("no archived capture for",mode,room.name)
        primary=repeats[mode] if repeats[mode]["sha256"] else visible_files[0]
        observations[mode]=dict(kind=mode,stage=warning["stage"],round=int(probe["round"]),probe_tick=int(probe["tick"]),
                                geom=geometry,key=key,repeats=repeats,**primary)
    result=dict(run=room.name,verified=checks,shots=observations,sha256=digests)
    dump(dest/"首领边界原生回执.json",result)
    edge=checks["barrage_boundary"]
    doc=["# 单人首领边界的实际命中与取证画面","",
         f"本房共通过 {checks['fixture_cases']} 项原生检查。内沿距中心线 {edge['inside']['axis_distance_cm']:g} 厘米，实际扣血 {edge['inside']['damage_at_original_position']:g}。外沿距中心线 {edge['outside']['axis_distance_cm']:g} 厘米，弹体经过原位置时扣血 {edge['outside']['damage_at_original_position']:g}。","",
         "| 截图请求 | 战斗拍 | 实际像素尺寸 | 辨识到的主要颜色核心数 |","|---|---:|---:|---|"]
    for mode,z in observations.items():
        for sample,row in z["repeats"].items():
            if row["sha256"]:
                sizes="×".join(map(str,row["size"]));hits="、".join(f"{k} {v}" for k,v in row["core_pixels"].items())
                doc.append(f"| [{sample}]({row['file']}) | {row['tick']} | {sizes} | {hits} |")
            else:doc.append(f"| {sample} | {row['tick']} | 未写出 | — |")
    doc.extend(["","截图异步写出，表中为游戏请求截图的实际战斗拍。某类颜色为零时该图不能证明相应警示可见。","","[原生伤害、阶段、生命周期和原图指纹](首领边界原生回执.json)"])
    (dest/"首领单房画面与命中.md").write_text("\n".join(doc)+"\n",encoding="utf8")
    return result


def colour_masks(file,mode):
    with Image.open(file) as im:a=np.asarray(im.convert("RGB"),dtype=np.int16)
    h,w=a.shape[:2];colours=COLOURS[mode]
    distances=[];accepted=[]
    for rgb in colours.values():
        d=np.abs(a-rgb)
        distances.append(d.sum(axis=2));accepted.append(d.max(axis=2)<=3)
    closest=np.argmin(distances,axis=0)
    # In this fixture the boss, player, and projected lanes occupy the central playfield.
    # The crop excludes the fixed team HUD/minimap and bottom corner resource icons.
    roi=np.zeros((h,w),dtype=bool);roi[round(h*.14):,round(w*.16):round(w*.84)]=True
    return {name:roi & accepted[k] & (closest==k) for k,name in enumerate(colours)}


def bounds(mask):
    y,x=np.nonzero(mask)
    return [int(x.min()),int(y.min()),int(x.max()),int(y.max())] if len(x) else None


def cross_sections(mask):
    out={}
    for ratio in (.57,.71,.85):
        y=min(len(mask)-1,round(len(mask)*ratio))
        xs=np.nonzero(mask[y])[0];parts=np.split(xs, np.nonzero(np.diff(xs)>1)[0]+1)
        out[y]=[[int(z[0]),int(z[-1])] for z in parts if len(z)]
    return out


def dilate(mask):
    im=Image.fromarray(mask.astype(np.uint8)*255)
    return np.asarray(im.filter(ImageFilter.MaxFilter(3)))!=0


def dominant_colours(file,masks):
    with Image.open(file) as im:rgb=np.asarray(im.convert("RGB"))
    colours={}
    for name,mask in masks.items():
        values,counts=np.unique(rgb[mask],axis=0,return_counts=True)
        colours[name]=values[np.argmax(counts)].tolist() if counts.size else None
    return colours


def geometry(a,b):
    compatible=a["kind"]==b["kind"] and a["stage"]==b["stage"] and len(a["geom"])==len(b["geom"])
    delta={k:max(abs(x[k]-y[k]) for x,y in zip(a["geom"],b["geom"])) for k in a["geom"][0]} if compatible else None
    return dict(same_logic_tick=a["round"]==b["round"] and a["tick"]==b["tick"],
                compatible=compatible,max_geometry_delta=delta)


def compare(base,candidate,dest):
    docs=[json.loads((p/"首领边界原生回执.json").read_text(encoding="utf8")) for p in (base,candidate)]
    dest.mkdir(exist_ok=True,parents=True)
    ranges=[d["verified"]["barrage_boundary"] for d in docs]; payload={}
    lines=["# 首领扇形与追踪警示的两次实机对照","",
           "两房均执行单人首领边界专项，在弹幕内沿和暂停的追踪预警处由游戏请求截图。本次候选只修改橙色弹幕的线段属性缓存，主要验收是橙色扇形和内外沿真实伤害。紫色追踪留作旁证。读取每个房间的原生伤害、预警方向和射程，保留两幅未经处理的原图。截图由引擎异步写出，日志记载的是请求所在的逻辑拍。","",
           "| 版本 | 原生通过项 | 内沿偏移 / 半径 / 扣血 | 外沿偏移 / 半径 / 当点扣血 |","|---|---:|---:|---:|"]
    for name,d,rr in zip(("底版","候选"),docs,ranges):
        cells=[f"{rr[s]['axis_distance_cm']:g} / {rr[s]['radius_cm']:g} / {rr[s]['damage_at_original_position']:g}" for s in ("inside","outside")]
        lines.append(f"| {name} | {d['verified']['fixture_cases']} | {cells[0]} | {cells[1]} |")
    for mode,title in (("barrage","橙色扇形弹幕"),("tracking","紫色追踪轮廓与锁定提示")):
        a,b=[d["shots"][mode] for d in docs]; samples={}; chosen=None
        if mode=="barrage" and all("repeats" in z for z in (a,b)):
            # Preselect the first pair with a visible actual fan. Their similarity does not enter selection.
            for label in ("barrage","barrage_22","barrage_06"):
                if not all(label in z["repeats"] for z in (a,b)):continue
                pair=[z["repeats"][label] for z in (a,b)]
                each=[];masks=[]
                for p,r in zip((base,candidate),pair):
                    mask=colour_masks(p/r["file"],mode)["橙色弹道"] if r["sha256"] else None
                    rows=cross_sections(mask) if mask is not None else {}
                    each.append(dict(file=r["file"],tick=r["tick"],sha256=r["sha256"],core_pixels=int(mask.sum()) if mask is not None else None,
                                     discrete_spans=[len(v) for v in rows.values()]))
                    masks.append(mask)
                sampled=all(z["core_pixels"] and any(v>=3 for v in z["discrete_spans"]) for z in each)
                samples[label]=dict(pair=each,visible_fan_both=sampled,
                    xor=int((masks[0]^masks[1]).sum()) if all(v is not None for v in masks) and masks[0].shape==masks[1].shape else None)
                if sampled and chosen is None:chosen=label
            if chosen:
                a={**a,**a["repeats"][chosen]}
                b={**b,**b["repeats"][chosen]}
        geo=geometry(a,b); compare_pixels=a["size"]==b["size"]
        files=[p/r["file"] for p,r in zip((base,candidate),(a,b))]
        for f,r in zip(files,(a,b)):assert sha256(f.read_bytes()).hexdigest()==r["sha256"]
        ma,mb=[colour_masks(f,mode) for f in files]
        ca,cb=[dominant_colours(file,masks) for file,masks in zip(files,(ma,mb))]
        pixels=[]
        if compare_pixels:
            for file in files:
                with Image.open(file) as im:pixels.append(np.asarray(im.convert("RGB"),dtype=np.int16))
        payload[mode]=dict(images=[a,b],geometry=geo,equal_dimensions=compare_pixels,colours={},paired_samples=samples,selected_sample=chosen)
        info=payload[mode]["colours"]
        lines.extend(["",f"## {title}","",f"底版、候选的请求分别在第 {a['tick']}、{b['tick']} 拍，画面 {a['size'][0]}×{a['size'][1]}、{b['size'][0]}×{b['size'][1]}。两房同组各有 {len(a['geom'])}、{len(b['geom'])} 道预警。橙、紫两种轮廓及锁定环、文字各按源码规定的 RGB，在中心战区选取每通道误差至多 3 的核心像素。重叠颜色按实际 RGB 距离分配。","",
                     "| 项目 | 底版 / 候选核心像素 | 底版 / 候选包围框 | 同坐标异或像素 | 超过 1 px 的底版独有 / 候选独有 |",
                     "|---|---:|---|---:|---:|"])
        for kind in ma:
            x,y=ma[kind],mb[kind];c=dict(before=int(x.sum()),after=int(y.sum()),before_bbox=bounds(x),after_bbox=bounds(y),rgb=COLOURS[mode][kind],before_dominant_rgb=ca[kind],after_dominant_rgb=cb[kind]);info[kind]=c
            if mode=="barrage":c.update(before_rows=cross_sections(x),after_rows=cross_sections(y))
            if compare_pixels:
                c.update(xor=int((x^y).sum()),before_far=int((x&~dilate(y)).sum()),after_far=int((y&~dilate(x)).sum()))
                common=x&y
                diff=np.abs(pixels[0][common]-pixels[1][common])
                c.update(common_colour_disagreements=int(np.any(diff!=0,axis=1).sum()),common_colour_max_channel=int(diff.max()) if diff.size else None)
            far=f"{c['before_far']} / {c['after_far']}" if compare_pixels else "尺寸不同"
            lines.append(f"| {kind} | {c['before']} / {c['after']} | {c['before_bbox']} / {c['after_bbox']} | {c.get('xor','—')} | {far} |")
        full=all(v["before"]>0 and v["after"]>0 for v in info.values())
        payload[mode]["both_captures_show_all_target_colours"]=full
        if not full:
            lines.extend(["","有截图缺少指定警示色。该项画面未完整取到，同房原生机制断言另列。"])
        elif compare_pixels and all(v["xor"]==0 for v in info.values()):
            lines.extend(["","两次截图在原坐标的所有目标核心色像素完全重合。"])
        else:
            lines.extend(["","两次画面的同坐标核心色存在差异或尺寸不一致。需结合各自请求拍、世界投影和橙色截线位置判断变化。"])
        paths=[Path(os.path.relpath(f,dest)).as_posix() for f in files]
        if mode=="barrage":
            item=info["橙色弹道"]
            if samples:
                lines.extend(["", "同一预警有多个请求时，优先比较 +14 拍图，缺少可见扇形才依次查看 +22、+6 拍。选择只依据两图是否可见及横切线上能否识别至少三段线。各请求的原坐标差异全部列出。","",
                              "| 请求 | 底版 / 候选请求拍 | 底版 / 候选橙色核心数 | 同坐标异或 |","|---|---:|---:|---:|"])
                for label,s in samples.items():
                    x,y=s["pair"];counts=" / ".join("未写出" if t["core_pixels"] is None else str(t["core_pixels"]) for t in (x,y))
                    lines.append(f"| {label} | {x['tick']} / {y['tick']} | {counts} | {s['xor'] if s['xor'] is not None else '—'} |")
            col=f"两图共同橙线核心内，有 {item['common_colour_disagreements']} 个像素颜色不同，单通道最大差 {item['common_colour_max_channel']}。" if compare_pixels and item.get("common_colour_max_channel") is not None else ""
            lines.extend(["",f"橙线核心的实测主色 RGB 依次为 {item['before_dominant_rgb']}、{item['after_dominant_rgb']}。{col}下列横切线取画面高度的 57%、71%、85%，列出连续橙色线段的中心横坐标，单位为像素。","",
                          "| 行位置（底版 / 候选） | 底版各线中心 x | 候选各线中心 x |","|---|---|---|"])
            for (ya,ra),(yb,rb) in zip(item["before_rows"].items(),item["after_rows"].items()):
                centres=lambda parts:"、".join(f"{(lo+hi)/2:g}" for lo,hi in parts) or "未取到"
                lines.append(f"| {ya} / {yb} | {centres(ra)} | {centres(rb)} |")
        lines.extend(["",f"[底版{title}原图]({paths[0]}) · [候选{title}原图]({paths[1]})"])
    payload["rooms"]=[d["run"] for d in docs]
    dump(dest/"两房警示图像与几何.json",payload)
    checks=[Path(os.path.relpath(p/"首领边界原生回执.json",dest)).as_posix() for p in (base,candidate)]
    lines.extend(["","每房还复核了选择暂停、飞弹恢复转向、复活时追踪失效和结算清退。世界坐标、方向、半径与射程的最大差值均已保存在逐项结果中。图片的比较范围限于上述指定色像素，背景、角色模型与实时特效未纳入。","",
                  f"[两房逐项图形和采样行](两房警示图像与几何.json) · [底版原生校验]({checks[0]}) · [候选原生校验]({checks[1]})"])
    (dest/"两房首领警示与命中.md").write_text("\n".join(lines)+"\n",encoding="utf8")
    return payload


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="operation",required=True)
    first=sub.add_parser("archive");first.add_argument("room",type=Path);first.add_argument("photos",type=Path);first.add_argument("out",type=Path)
    second=sub.add_parser("compare");second.add_argument("baseline",type=Path);second.add_argument("candidate",type=Path);second.add_argument("out",type=Path)
    a=parser.parse_args()
    if a.operation=="archive":archive(a.room,a.photos,a.out)
    else:compare(a.baseline,a.candidate,a.out)

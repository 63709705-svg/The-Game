"""Compare held siblings, forced original-label reuse, guarded reuse, two fresh creations, and whole-view cleanup."""
from pathlib import Path
import argparse
import json
import runpy
HERE=Path(__file__).resolve().parent
old=runpy.run_path(str(HERE/"固定层级实机复算.py"))
common=old["common"];fields=old["fields"]
cross=("gem_later","button_later")
def memo(data):
    names={"clean_same":"干净背景、同额","clean_changed":"干净背景、变额","gem_first":"先创建灵屑","gem_later":"后创建灵屑","button_first":"先创建普通按钮","button_later":"后创建普通按钮","button_high":"后创建高层按钮"}
    trials=[t for r in data["seats"].values() for g in r.values() for t in g["trials"].values()]
    landed=sum(len(t["pixels"]["landed"]) for t in trials)
    drift=max(z["changed_more_than_8"] for t in trials for z in t["pixels"]["repeat_differences"])
    out=["# 保持父节点时的拾取文字、灵屑与按钮层级","两个真实客户端在同一固定位置显示 17 和 88。首轮主对照保留全部控件，只隐藏上一对文字。晚插灵屑和按钮组还使用原来的两枚已归还句柄作对照，取得同额或变额的项目原生路径均经实际计数和句柄核对。之后才重置一个独立参考视图，再作全新建对照。"]
    out.append(f"固定画面双端申请 156 张，实际写出 {landed} 张。每项比较取相同坐标的 5,985 个像素。每组自身重复截图的逐通道差超过 8 的像素最多 {drift} 个。下列差异计数均以同场首次新建作为基准。")
    out.append("| 条件 | P1 / P2 正式路径实际复用数 | P1 / P2 正式路径差异像素 | P1 / P2 强制借回老句柄的差异像素 |")
    out.append("| --- | ---: | ---: | ---: |")
    for g in old["groups"]:
        a,b=[data["seats"][s][g] for s in "12"]
        formal=[z["comparisons"]["fresh_vs_warm"]["changed_more_than_8"] for z in (a,b)]
        forced=" / ".join(str(z["comparisons"]["fresh_vs_forced"]["changed_more_than_8"]) for z in (a,b)) if g in cross else "—"
        out.append(f"| {names[g]} | {a['actual_calls']['warm']['reused']} / {b['actual_calls']['warm']['reused']} | {formal[0]} / {formal[1]} | {forced} |")
    text="\n\n".join(out[:3])+"\n\n"+"\n".join(out[3:])
    text+="\n\n| 晚插条件 | P1 / P2 连续两次新建差异 | P1 / P2 整个参考视图重置后再新建的差异 | P1 / P2 重置前后标记底图的差异 |\n| --- | ---: | ---: | ---: |"
    for g in cross:
        both=[data["seats"][s][g]["comparisons"] for s in "12"]
        cols=[" / ".join(str(z[key]["changed_more_than_8"]) for z in both) for key in ("fresh_vs_new_control","fresh_vs_after_reset_new","marker_before_reset_vs_marker_after_reset")]
        text+="\n| "+names[g]+" | "+" | ".join(cols)+" |"
    all_clean=sum(v["comparisons"]["fresh_vs_warm"]["exact_rgb_differences"]==0 for groups in data["seats"].values() for v in groups.values())
    text+=f"\n\n两席七种条件中有 {all_clean}/14 组的正式路径与新建参考框内每个 RGB 通道完全一致。只看浅绿文字核心像素，晚插灵屑和普通按钮时，P1 / P2 借回旧句柄造成的核心像素差分别为 "
    text+="、".join(" / ".join(str(data["seats"][s][g]["comparisons"]["fresh_vs_forced"]["mint_differences"]) for s in "12") for g in cross)+"。两席均通过 14 项真实成长检查，五笔共享经验合计 22，回到下一局时归零。[双端真实成长回执](双端实机回执.json)"
    anchors=[]
    for g,s in (("gem_later","1"),("button_later","2")):
        for p,label in (("forced","原句柄"),("warm","正式路径"),("fresh","新建")):
            f=next(r["file"] for r in data["seats"][s][g]["trials"][p]["frames"] if r["sha256"])
            anchors.append(f"[P{s} {names[g]}，{label}]({f})")
    return text+"\n\n"+" · ".join(anchors)+" · [全部句柄、原图指纹与逐像素对照](保持父节点的层级交叉对照.json) · [源码指纹](运行版本.json)\n"
def run(room,photos,out):
    common["archive"](room,photos,out)
    data={"room":room.name,"seats":{}}
    for s in "12":
        stages={};counters={};bindings={};begun=False;end=None
        for line in next(room.glob(f"lua_player0{s}*.log")).open("rb"):
            if b" event=PICKUP_LAYERS_" not in line:continue
            d={k.decode():v.decode() for k,v in fields.findall(line)}
            assert d["run"]==room.name and d["client"]==s
            if d["event"]=="PICKUP_LAYERS_SEQUENCE":
                assert not begun and d["protocol"]=="2" and d["rule"]=="hold_children_until_cross"
                begun=True;continue
            assert begun
            if d["event"]=="PICKUP_LAYERS_END":
                assert not end and d["groups"]=="7" and d["photos"]=="78" and d["total"]=="4"
                end=d;continue
            g,p=d["group"],d["path"]
            assert g in old["groups"]
            if d["event"]=="PICKUP_LAYERS_CACHE":
                row={k:int(d[k]) for k in ("acquired","created","reused","rebind_same","rebind_changed","returned","removed","remaining")}
                row.update({k:int(d[k]) for k in ("sibling_checks","sibling_fallbacks") if k in d})
                assert (g,p) not in counters and row["remaining"]==0 and row["created"]==row["removed"]
                assert row["acquired"]==row["returned"]==row["created"]+row["reused"]
                counters[g,p]=row;continue
            if d["event"]=="PICKUP_LAYERS_BINDINGS":
                assert g not in bindings and p=="warm"
                matched=sum(d[f"bound{i}"] in [d["seed1"],d["seed2"]] for i in (1,2))
                assert matched==int(d["matched"]);bindings[g]={k:d[k] for k in ("policy","matched","equal","seed1","seed2","bound1","bound2")}
                continue
            assert d["seat"]==s
            row=dict(photo=int(d["photo"]),width=float(d["width"]),height=float(d["height"]),marker=d["marker"],object_index=int(d["object_index"]))
            if d["event"]=="PICKUP_LAYERS_MARKER":
                assert d["visible"]=="1" and g in cross
                row.update(x1=float(d["cx"]),y1=float(d["cy"]),marker_uid=d["uid"],marker_x=float(d["sx"]),marker_y=float(d["sy"]))
            else:
                assert d["event"]=="PICKUP_LAYERS_FRAME" and d["amount1"]=="17" and d["amount2"]=="88"
                assert d["visible1"]==d["visible2"]=="1" and d["uid1"]!=d["uid2"] and d["x1"]==d["x2"] and d["y1"]==d["y2"]
                row.update(x1=float(d["x1"]),y1=float(d["y1"]),uid1=d["uid1"],uid2=d["uid2"],index1=int(d["index1"]),index2=int(d["index2"]))
                assert min(row["index1"],row["index2"])>0
            name=f"popuplayers_{room.name}_p{s}_{g}_{p}_{d['photo']}.png"
            row["file"]=name;row["sha256"]=common["copy_verified"](photos/name,out/name) if (photos/name).is_file() else None
            stages.setdefault((g,p),[]).append(row)
        assert end and len(counters)==22 and len(stages)==26 and set(bindings)==set(old["groups"])
        seat_data={}
        for g in old["groups"]:
            paths=["warm","fresh"]+(["forced","new_control","after_reset_new","marker_start","marker_before_reset","marker_after_reset"] if g in cross else [])
            pictures={};trials={}
            for p in paths:
                rows=stages[g,p];assert [r["photo"] for r in rows]==[1,2,3];landed=[r for r in rows if r["sha256"]]
                assert len(landed)>=2,(s,g,p,"fewer than two saved PNGs")
                pic,rpt=old["visual"](out,landed);pictures[p]=pic;rpt["landed"]=[r["photo"] for r in landed]
                trials[p]=dict(frames=rows,pixels=rpt)
            m=counters[g,"warm"];reference=counters[g,"fresh"]
            assert reference["created"]==reference["acquired"]==2 and reference["reused"]==0
            assert int(bindings[g]["matched"])==m["reused"] and int(bindings[g]["equal"])==m["rebind_same"]
            pairs=[("fresh","warm")]
            if g in cross:
                for q in ("new_control","after_reset_new"):assert counters[g,q]["created"]==2 and counters[g,q]["reused"]==0
                assert counters[g,"forced"]["created"]==2 and counters[g,"forced"]["reused"]==2
                marks=[r for p in ("marker_start","marker_before_reset","marker_after_reset") for r in stages[g,p]]
                assert len({(r["marker_uid"],r["marker_x"],r["marker_y"]) for r in marks})==1
                pairs+=[("fresh","forced"),("fresh","new_control"),("fresh","after_reset_new"),("marker_start","marker_before_reset"),("marker_before_reset","marker_after_reset")]
            actual={p:r for (grp,p),r in counters.items() if grp==g}
            seat_data[g]=dict(trials=trials,actual_calls=actual,native_bindings=bindings[g],
                              comparisons={f"{a}_vs_{b}":old["channels"](pictures[a],pictures[b]) for a,b in pairs})
        data["seats"][s]=seat_data
    common["write"](out/"保持父节点的层级交叉对照.json",data)
    (out/"固定画面与原生层级.md").write_text(memo(data),encoding="utf8")
    for s,gr in data["seats"].items():
        for g in cross:
            print(s,g,{label:a["changed_more_than_8"] for label,a in gr[g]["comparisons"].items()})
    return data

def earlier_pair(first,second,dest):
    records=[]
    for archive in (first,second):
        report=json.loads((archive/"固定画面新建与复用.json").read_text(encoding="utf8"))
        assert report["room"]==archive.name
        records.append(report)
    comparisons={}
    for seat in "12":
        comparisons[seat]={}
        for group in old["groups"]:
            images={};geometries=set()
            for report,archive in zip(records,(first,second)):
                for trial in ("fresh","warm"):
                    frames=[x for x in report["seats"][seat][group]["trials"][trial]["frames"] if x["sha256"]]
                    assert len(frames)>=2
                    geometries.update((x["x1"],x["y1"],x["width"],x["height"]) for x in frames)
                    images[archive.name,trial]=old["visual"](archive,frames)[0]
            assert len(geometries)==1
            pairs={f"F_{a}_vs_G_{b}":old["channels"](images[first.name,a],images[second.name,b])
                   for a in ("fresh","warm") for b in ("fresh","warm")}
            comparisons[seat][group]=dict(geometry=next(iter(geometries)),pairs=pairs)
    common["write"](dest,{"first":first.name,"second":second.name,"seats":comparisons})

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for x in ("room","photos","out"):ap.add_argument(x,type=Path)
    ap.add_argument("--archived-pair",action="store_true",help="compare two existing fixed-run archives and write their matched-step JSON")
    a=ap.parse_args()
    (earlier_pair if a.archived_pair else run)(a.room,a.photos,a.out)

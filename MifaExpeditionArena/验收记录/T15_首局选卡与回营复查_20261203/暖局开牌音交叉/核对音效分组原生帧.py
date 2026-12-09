"""Join four-seat native card windows to the P1 sound study's actual keyed receipts."""
import argparse
from collections import defaultdict
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def stats(items):
    valid = [w for w in items if w["frames"] and not w["diagnostic_overlap"]]
    peak = max(valid, key=lambda w: w["max_ms"], default=None)
    return dict(
        seen=len(items), valid=len(valid), zero_frames=sum(not w["frames"] for w in items),
        probe_overlap=sum(w["diagnostic_overlap"] for w in items),
        frames=sum(w["frames"] for w in valid),
        long_frames=sum(w["over_150"] for w in valid),
        long_windows=sum(w["over_150"]>0 for w in valid),
        edge_long=sum(len(w["edge_over_150"]) for w in valid),
        peak_ms=peak["max_ms"] if peak else None,
        peak_event={k:peak[k] for k in ("seat","batch","reward")} if peak else None,
    )


def analyze(folder):
    raw=read(folder/"逐局逐席原生帧时.json")
    audio=read(folder/"实际开牌音交叉.json")
    match=read(folder/"逐席营地与游戏回执.json")
    assert raw["room"]==match["room"]==audio["run"]==folder.name
    assert audio["all_selected_menu_receipts_valid"] and not audio["receipt_issues"]
    assert match["native_seats"]["1"]["pid"]==audio["pid"]
    assert set(match["native_seats"])==set("1234")
    assigned={}
    for c in audio["cases"]:
        cycle,batch,reward=c["token"].split("/")
        key=(int(cycle),batch,reward)
        assert int(cycle)==c["cycle"] and c["level"]>=16 and c["cycle"]>=2
        assert key not in assigned and c["native_play_2d_ok"]
        assigned[key]=c
    groups=defaultdict(list)
    individual=[]
    encountered=set()
    field=[]
    for c in raw["cycles"]:
        cycle=c["cycle"]
        assert set(c["round_seats"])==set("1234")
        for seat,report in c["round_seats"].items():
            v=report["outside_open_menus"]
            field.append(dict(cycle=cycle,seat=seat,frames=v["frames"],over_150=v["over_150"],max_ms=v["max_ms"]))
        for w in c["local_windows"]:
            key=(cycle,w["batch"],w["reward"])
            study=assigned.get(key) if w["seat"]=="1" else None
            if study:
                assert key not in encountered
                encountered.add(key)
                label="p1_"+study["arm"]
                individual.append(dict(cycle=cycle,level=study["level"],arm=study["arm"],seat=w["seat"],
                    batch=w["batch"],reward=w["reward"],visible_qpc_s=w["begin"],touch_qpc_s=w["end"],
                    native_audio_return_qpc_s=study["actual_native_end_ns"]/1e9,
                    rebuild_to_native_end_ms=study["rebuild_to_native_end_ms"],frames=w["frames"],max_ms=w["max_ms"],
                    over_150=w["over_150"],edge_over_150=w["edge_over_150"],diagnostic_overlap=w["diagnostic_overlap"]))
            else:
                label="cold_all" if cycle==1 else ("warm_p1_other" if w["seat"]=="1" else "warm_p2_p4")
            groups[label].append(w)
    assert encountered==set(assigned)
    assert all(len(groups["p1_"+arm])==audio["eligible_counts"][arm] for arm in ("normal","delayed"))
    order=[("cold_all","首局四席原时序"),("p1_normal","暖局 P1 指定即时"),("p1_delayed","暖局 P1 指定延时"),
           ("warm_p1_other","暖局 P1 其他菜单"),("warm_p2_p4","暖局 P2–P4 原时序")]
    summ={key:stats(groups[key]) for key,_ in order}
    assert sum(v["seen"] for v in summ.values())==sum(len(c["local_windows"]) for c in raw["cycles"])
    doc=dict(room=folder.name,assigned=individual,groups=summ,combat_outside_open_menus=field)
    (folder/"暖局音效分组与原生帧.json").write_text(json.dumps(doc,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    lines=["# 暖局开牌音效专项的原生帧时", "",
        "本房的实际音效回执按本席、局次、卡牌批次和实际奖励逐一匹配原生 DXGI 窗口。每席取卡牌可选至实际触摸之间完整的呈现间隔，另计跨边界慢帧。表中分母只含至少有一个完整间隔且未与已标记专项扫描重叠的席窗。", "",
        "| 分组 | 实际席窗 / 纳入 | 完整呈现间隔 | 有长帧席窗 | 完整 >150 ms | 跨界 >150 ms | 最慢 ms |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for key,name in order:
        z=summ[key];peak="—" if z["peak_ms"] is None else f"{z['peak_ms']:.4f}"
        lines.append(f"| {name} | {z['seen']} / {z['valid']} | {z['frames']} | {z['long_windows']} | {z['long_frames']} | {z['edge_long']} | {peak} |")
    lines.extend(["", "## 战斗中没有菜单打开的区间", "",
                  "| 局 | P1 / P2 / P3 / P4 完整帧数 | 四席 >150 ms 完整间隔数 | 四席中最慢 ms |", "|---:|---|---:|---:|"])
    for cycle in sorted({r["cycle"] for r in field}):
        four=sorted((r for r in field if r["cycle"]==cycle),key=lambda x:x["seat"])
        valid=[r["max_ms"] for r in four if r["frames"]]
        peak=f"{max(valid):.4f}" if valid else "—"
        lines.append(f"| {cycle} | "+" / ".join(str(r["frames"]) for r in four)+f" | {sum(r['over_150'] for r in four)} | {peak} |")
    lines.extend(["", "暖局 P1 的分组按实际被分配的开牌而定，席位、等级和战斗局势可能不同。各分组的帧数与峰值用于描述本次运行。",
                  "", "[每次开牌与原生帧](暖局音效分组与原生帧.json) · [全部席窗](逐局逐席原生帧时.json) · [实际声画时序](实际开牌音交叉.json) · [四席结算与回营](四席结算与回营读数.md)"])
    (folder/"暖局音效分组与原生帧.md").write_text("\n".join(lines)+"\n",encoding="utf8")
    print({k:(z["long_windows"],z["valid"],z["peak_ms"]) for k,z in summ.items()})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    analyze(parser.parse_args().folder)

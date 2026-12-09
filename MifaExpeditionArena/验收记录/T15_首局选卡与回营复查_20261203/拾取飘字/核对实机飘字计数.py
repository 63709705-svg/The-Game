"""Verify counts from the actual viewer-local popup creation and destruction path."""
import argparse,json,re
from pathlib import Path
from collections import Counter
from math import ceil
def read(path):return json.loads(path.read_text(encoding="utf-8-sig"))
def run(room,out,partial=False):
    owners=read(room/"performance/seat_processes.json")
    launched=read(room/"supervised_gameplay_launch.json")
    assert launched["run"]==room.name
    options=set(launched["gameplay_options"])
    has_soak="lua_mifa_party_soak@yes" in options
    measure_spans=has_soak and "lua_mifa_party_warm_sources@yes" in options
    exits=read(room/"performance/seat_exits.json")
    clean=all(v["code_before_job_cleanup"]==v["code_after_job_cleanup"]==0 for v in exits["seats"].values())
    assert partial!=clean,("expected partial failure" if partial else "room did not finish normally")
    assert owners["run"]==room.name and set(owners["seats"])==set("1234")
    totals={};rows=[];spans=[]
    for seat,owner in owners["seats"].items():
        log=room/owner["log"];entries={};results=[];soak=False;actions=Counter()
        for raw in log.open("rb"):
            if not any(token in raw for token in (b" event=PICKUP_LABEL_CACHE ",b" event=NATURAL_RESULT ",b" event=PARTY_SOAK_BEGIN ",b" event=PICKUP_LABEL_NATIVE_SPAN ")):continue
            d={k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",raw)}
            assert d["run"]==room.name and d["client"]==seat
            if d["event"]=="PARTY_SOAK_BEGIN":
                assert not soak
                soak=True
                continue
            if d["event"]=="PICKUP_LABEL_NATIVE_SPAN":
                assert soak and measure_spans and seat=="1" and d["action"] in ("create","set_text")
                span={k:int(d[k]) for k in ("start_ns","end_ns","cycle","effect_tick","born_tick","player","amount")}
                assert span["cycle"]==int(d["round"])>1 and span["effect_tick"]==int(d["tick"])
                assert 0<=span["born_tick"]<=span["effect_tick"] and 0<span["start_ns"]<=span["end_ns"]
                assert not spans or spans[-1]["end_ns"]<=span["start_ns"]
                actions[span["cycle"],d["action"]]+=1
                spans.append(dict(action=d["action"],**span))
                continue
            if d["event"]=="NATURAL_RESULT":
                assert d["seat"]==seat;results.append(int(d["round"]));continue
            n=int(d["cycle"]);assert n not in entries
            values={k:int(d[k]) for k in ["acquired","created","reused","rebind_same","rebind_changed","returned","removed","peak_idle","peak_bound","remaining","limit"]}
            for k in ("sibling_checks","sibling_fallbacks"):
                if k in d:values[k]=int(d[k])
            assert values["limit"]==16 and values["remaining"]==0 and values["created"]==values["removed"]
            assert values["acquired"]==values["returned"]==values["created"]+values["reused"]
            assert values["reused"]==values["rebind_same"]+values["rebind_changed"]
            if "sibling_checks" in values:
                assert values["sibling_checks"]==values["reused"]+values["sibling_fallbacks"]
                assert 0<=values["sibling_fallbacks"]<=values["created"]
            assert 0<=values["peak_idle"]<=values["limit"] and 0<=values["peak_bound"]<=values["acquired"]
            entries[n]=values
        assert results and sorted(entries)==results==list(range(1,len(results)+1))
        assert soak==has_soak
        if seat=="1" and measure_spans:
            for n,v in entries.items():
                assert actions[n,"create"]==(v["created"] if n>1 else 0)
                assert actions[n,"set_text"]==(v["rebind_changed"] if n>1 else 0)
        for n,v in entries.items():rows.append(dict(seat=seat,pid=owner["pid"],cycle=n,**v))
        totals[seat]={k:sum(v[k] for v in entries.values()) for k in ["acquired","created","reused","rebind_same","rebind_changed","returned","removed"]}
        if any("sibling_checks" in v for v in entries.values()):
            for key in ("sibling_checks","sibling_fallbacks"):totals[seat][key]=sum(v[key] for v in entries.values())
    assert len({sum(r["seat"]==s for r in rows) for s in totals})==1
    total={k:sum(v[k] for v in totals.values()) for k in totals["1"]}
    completed=max(r["cycle"] for r in rows)
    unclosed=[s for s in spans if s["cycle"]>completed]
    if not partial:assert not unclosed
    spans=[s for s in spans if s["cycle"]<=completed]
    durations={}
    for action in ("create","set_text"):
        elapsed=sorted((s["end_ns"]-s["start_ns"])/1000 for s in spans if s["action"]==action)
        if elapsed:
            durations[action]={"count":len(elapsed),"median_us":elapsed[ceil(len(elapsed)*.5)-1],
                               "p95_us":elapsed[ceil(len(elapsed)*.95)-1],"max_us":elapsed[-1],"total_ms":sum(elapsed)/1000}
    payload=dict(room=room.name,seats=totals,total=total,seat_rounds=rows,p1_native_spans=spans,p1_span_durations=durations,
                 interrupted=partial,fully_credited_rounds=completed,unfinished_round_p1_spans=unclosed)
    out.mkdir(exist_ok=True,parents=True)
    (out/"拾取飘字原生创建与归还.json").write_text(json.dumps(payload,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    m=["# 拾取飘字的四席原生计数","本席首次实际绘制一条飘字时计一次取得。日志分别记录控件的创建、复用、归还和删除。同拍同玩家的后续拾取继续累加到原飘字，复用时按最后一次显示金额核对是否需要重写。","| 局 | 席 | 取得 | 新建 | 复用 | 同额跳过 | 变额重写 | 归还 | 删除 | 空闲峰值 | 绑定峰值 | 清后剩余 |","| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    if partial:
        m[1]=f"本房在第 {completed+1} 局中断。下表只计完整结算并有清退回执的 {completed} 局。未完成局另收到 {len(unclosed)} 条 P1 调用跨度，原件随 JSON 保存。\n\n"+m[1]
    for r in sorted(rows,key=lambda x:(x["cycle"],x["seat"])):
        m.append("| "+" | ".join(str(r[k]) for k in ["cycle","seat","acquired","created","reused","rebind_same","rebind_changed","returned","removed","peak_idle","peak_bound","remaining"])+" |")
    m.append(f"四席累计取得 {total['acquired']:,} 次，原生新建和最终删除各 {total['created']:,} 个，复用 {total['reused']:,} 次。其中同额跳过文字重写 {total['rebind_same']:,} 次，金额变化后重写 {total['rebind_changed']:,} 次。所有席局清理后均剩 0 个标签。[逐次回执](拾取飘字原生创建与归还.json)")
    if "sibling_checks" in total:
        m[-1]+=f"\n\n四席共 {total['sibling_checks']:,} 次在借回前检查兄弟控件顺序，{total['sibling_fallbacks']:,} 次因没有安全位置而按原流程新建。P1 至 P4 的层级回退次数分别为 "+ "、".join(str(totals[s]["sibling_fallbacks"]) for s in "1234")+"。"
    if spans:
        counts=Counter(s["action"] for s in spans)
        m[-1]+=f"\n\n从第二局起，P1 的创建组合和变额写字分别有 {counts['create']} 和 {counts['set_text']} 个原生调用时间窗，与逐局计数一致。时间窗截止于接口返回，后续异步绘制可能延后。首局及另三席此项时钟与日志均关闭。"
        for key,name in (("create","创建组合"),("set_text","写字")):
            if key in durations:
                z=durations[key];m[-1]+=f"{name}的同步耗时中位数 {z['median_us']:.1f} 微秒，P95 为 {z['p95_us']:.1f} 微秒，最大 {z['max_us']:.1f} 微秒。"
    (out/"拾取飘字原生计数.md").write_text("\n\n".join(m[:2])+"\n\n"+"\n".join(m[2:-1])+"\n\n"+m[-1]+"\n",encoding="utf8")
    print(room.name,total)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("room",type=Path);p.add_argument("out",type=Path);p.add_argument("--partial",action="store_true");a=p.parse_args();run(a.room,a.out,a.partial)

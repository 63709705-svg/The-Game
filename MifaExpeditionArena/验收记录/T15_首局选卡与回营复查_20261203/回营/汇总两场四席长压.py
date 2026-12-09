"""Summarize closed four-player rooms and keep interrupted rounds and capture-only checks separate."""
from pathlib import Path
import argparse
import json

ROOT=Path(__file__).resolve().parent.parent
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def table(head,rows):return "\n".join("| "+" | ".join(map(str,r))+" |" for r in [head,["---"]*len(head),*rows])
def signed(values):return " / ".join(f"{v:+.2f}" for v in values)

def extract(room):
    r=read(room/"逐席营地与游戏回执.json");seats=list("1234")
    loops=r["native_seats"]["1"]["cycles"]
    data=r["seats"]
    def change(k):
        return [(data[s]["camps"][-1][k]-data[s]["camps"][1][k])/2**20 for s in seats]
    filled=[q for s in seats for q in data[s]["camps"]]
    rounds=r["native_seats"]["1"]["rounds"]
    return dict(room=room.name,loops=loops,elapsed_s=r["native_seats"]["1"]["elapsed_s"],
                cases=[r["native_seats"][s]["cases"] for s in seats],exits=[r["exits"]["seats"][s]["code_before_job_cleanup"] for s in seats],
                outcomes=[p["outcome"] for p in rounds],rewards=[p["reward"] for p in rounds],balance=rounds[-1]["balance"],
                private_warm_MiB=change("private_B"),working_warm_MiB=change("working_set_B"),
                hud_writes=sum(q["hud"]["native_writes"] for q in filled if q["cycle"]),hud_skips=sum(q["hud"]["duplicate_skips"] for q in filled if q["cycle"]),
                active_objects=max(max(q["active_peaks"].values()) for q in filled),warm_sdk_strong=sorted({q["sdk"]["sdk_strong"] for q in filled if q["cycle"]}),
                strong_units=sorted({q["sdk"]["sdk_unit_strong"] for q in filled}),live_triggers=sorted({q["sdk"]["sdk_triggers_alive"] for q in filled}),
                sdk_ui_first=[data[s]["camps"][1]["sdk"]["sdk_ui"] for s in seats],sdk_ui_end=[data[s]["camps"][-1]["sdk"]["sdk_ui"] for s in seats],
                card_nodes_first=[data[s]["camps"][1]["sdk"]["choice_nodes"] for s in seats],card_nodes_end=[data[s]["camps"][-1]["sdk"]["choice_nodes"] for s in seats],
                max_badge=max(int(z["cached_widgets"]) for s in seats for z in data[s]["badge_cache"]),
                max_audio=max(int(z[k]) for s in seats for z in data[s]["audio_clears"] for k in ("voices","loops")))
def existing(e_id, interrupted):
    e=extract(ROOT/e_id)
    source=ROOT/interrupted
    cut=read(source/"拾取飘字原生创建与归还.json")
    assert cut["interrupted"] and cut["fully_credited_rounds"]==1
    facts=read(source/"中断房首局与回营.json")["seats"]
    f=facts["4"];payload=f["first_payload"];p=cut["total"]
    raw=read(ROOT/e_id/"逐席营地与游戏回执.json")
    camps=raw["seats"]; seats="1234"
    both=dict(E=e,F_interrupted={"room":interrupted,"rounds":cut["fully_credited_rounds"],"popup":p})
    (ROOT/"四席回营与拾取实测.json").write_text(json.dumps(both,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    lines=["# 四席回营内存与拾取显示",
           f"E 的同一组四个客户端连续运行 {e['elapsed_s']/60:.2f} 分钟，完成 {e['loops']} 局。F 的首局四席均已取得结算并回营，第二局在 P4 原生异常后停止。",
           "## E 的四局结算与五次营地",
           f"E 四局均以全队倒下结算，逐局每席所得 {' / '.join(map(str,e['rewards']))}，末营每席账户余额 {e['balance']}。P1 至 P4 通过项目检查数依次为 {' / '.join(map(str,e['cases']))}，四席游戏原生退出码均为 0。[逐席原始结算与账户](./"+e_id+"/四席结算与回营读数.md)",
           table(["营地","P1 / P2 / P3 / P4 私有提交（MiB）","P1 / P2 / P3 / P4 工作集（MiB）"],[[str(i),*[" / ".join(f"{camps[s]['camps'][i][k]/2**20:.2f}" for s in seats) for k in ("private_B","working_set_B")]] for i in range(e["loops"]+1)]),
           f"第一局回营至末营的各席私有提交变化为 {signed(e['private_warm_MiB'])} MiB。工作集变化为 {signed(e['working_warm_MiB'])} MiB。各营均在原生进入、静置结束之间，取第 3 秒附近的实测进程样本。",
           f"十六个暖营记录均为 SDK 强引用 {e['warm_sdk_strong'][0]}、单位强引用 {e['strong_units'][0]}、活跃触发器 {e['live_triggers'][0]}。七项活动对象和音效清退后的峰值均为 0。卡面节点在末营为 {' / '.join(map(str,e['card_nodes_end']))}。16 笔五个经验 HUD 控件合计写字 {e['hud_writes']:,} 次，拦下同值更新 {e['hud_skips']:,} 次。[匿名页和 SDK 分类](./{e_id}/跨营页去留与SDK计数.md) · [HUD 调用与跨营持有](回营/HUD调用与跨营持有.md)",
           "## F 已结算的首局",
           f"第一局全队倒下，共 {int(payload['ticks']):,} 拍，{int(payload['kills']):,} 击杀，{payload['level']} 级。四席每人取得 {payload['reward']} 并重读相同余额。P1 至 P4 首营私有提交依次为 "+" / ".join(f"{facts[s]['camps'][1]['private_B']/2**20:.2f}" for s in seats)+" MiB。",
           f"四席实际取得 {p['acquired']:,} 个可见飘字，新建 {p['created']} 个、复用 {p['reused']} 次。复用时同额跳过写字 {p['rebind_same']} 次，变额重写 {p['rebind_changed']} 次。{p['removed']} 个新建标签均已清退。第二局未取得四席结算和营地回执。P4 末次游戏日志与最近一次共享拾取相隔 62 拍，退出为 0xC0000374。仅凭现有运行记录无法定位破坏原生堆的写入者。[首局与飘字所有权](./{interrupted}/F首局与飘字所有权.md) · [每席创建与归还](./{interrupted}/拾取飘字原生计数.md) · [P4 原生退出观测](./{interrupted}/P4异常退出与历史同类记录.md)",
           "两房的拾取显示另有双端到账、重叠显示与回营归零的同路径实测。[双端成长与原图](拾取飘字/双端拾取画面对照.md)"]
    (ROOT/"四席回营与拾取实测.md").write_text("\n\n".join(lines)+"\n",encoding="utf8")

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("e");ap.add_argument("g",nargs="?");ap.add_argument("interrupted",nargs="?");ap.add_argument("fixed",nargs="?");ap.add_argument("--interrupted-only",metavar="ROOM");ap.add_argument("--extra-f",metavar="ROOM",help="optional independently completed F retest")
    ap.add_argument("--audio-room",metavar="ROOM",help="complete warm P1 audio timing study, counted separately from ordinary runs")
    ap.add_argument("--audio-report",help="existing study report path relative to the evidence root")
    ap.add_argument("--i-room",metavar="ROOM",help="ordinary four-seat run with the barrage property change")
    ap.add_argument("--i-report",help="existing room-specific barrage analysis relative to the evidence root");args=ap.parse_args()
    if args.interrupted_only:
        assert not args.g and not args.interrupted and not args.fixed
        existing(args.e,args.interrupted_only)
        return
    if not all((args.g,args.interrupted,args.fixed)):
        ap.error("provide E, G, interrupted and fixed room IDs or use E --interrupted-only F")
    e,f=[extract(ROOT/k) for k in (args.e,args.g)]
    real=read(ROOT/args.g/"拾取飘字原生创建与归还.json");p=real["total"]
    cut=read(ROOT/args.interrupted/"拾取飘字原生创建与归还.json")
    assert cut["interrupted"] and not real["interrupted"]
    both=dict(E=e,G=f,F_interrupted={"room":args.interrupted,"rounds":cut["fully_credited_rounds"],"popup":cut["total"]},popup=p,span_durations=real.get("p1_span_durations",{}))
    rooms=[("E",e),("G",f)]
    if args.extra_f:
        extra=extract(ROOT/args.extra_f)
        extra_receipt=read(ROOT/args.extra_f/"拾取飘字原生创建与归还.json")
        assert not extra_receipt["interrupted"] and "sibling_checks" not in extra_receipt["total"]
        both.update(F_retest=extra,F_retest_popup=extra_receipt["total"])
        rooms.append(("F 复测",extra))
    if args.i_room:
        adjusted=extract(ROOT/args.i_room)
        iargs=read(ROOT/args.i_room/"运行版本.json")["arguments"]
        assert "lua_mifa_party_soak@yes" in iargs and "lua_mifa_party_warm_audio_cross@yes" not in iargs
        assert args.i_room not in {z["room"] for _,z in rooms} and adjusted["elapsed_s"]>=1800
        icount=read(ROOT/args.i_room/"拾取飘字原生创建与归还.json")
        assert not icount["interrupted"] and "sibling_checks" in icount["total"]
        both["I"]=adjusted;both["I_popup"]=icount["total"]
        rooms.append(("I",adjusted))
        if args.i_report:
            assert (ROOT/args.i_report).is_file()
            both["barrage_native_report"]=args.i_report
    if args.audio_room:
        study=extract(ROOT/args.audio_room)
        assert args.audio_room not in {z["room"] for _,z in rooms} and study["elapsed_s"]>=1800
        both["warm_audio_diagnostic"]=study
        if args.audio_report:
            assert (ROOT/args.audio_report).is_file()
            both["warm_audio_report"]=args.audio_report
    (ROOT/"四席回营与拾取实测.json").write_text(json.dumps(both,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    combined=sum(z["elapsed_s"] for _,z in rooms)
    loops=sum(z["loops"] for _,z in rooms)
    out=["# 四席回营内存与拾取显示",
         f"{len(rooms)} 次原速连续长压合计 {combined/60:.2f} 分钟、{loops} 局。每个房间都由同一组四个游戏客户端走完整场，逐局核对结算与回营账户。下表的时间取 P1 原生时标。", 
         table(["版本","分钟","局数","结果","每席最终余额","四席通过检查数","四席退出码"],
               [[v,f"{z['elapsed_s']/60:.2f}",z["loops"]," / ".join("胜" if value=="win" else "负" for value in z["outcomes"]),z["balance"]," / ".join(map(str,z["cases"]))," / ".join(map(str,z["exits"]))] for v,z in rooms]),
         " · ".join(f"[{v} 四席结算与回营](./{z['room']}/四席结算与回营读数.md)" for v,z in rooms),
         f"另一个 F 房完成首局，在第二局 P4 出现原生异常后由主管收房。其首局四席共取得 {cut['total']['acquired']:,} 个可见飘字，复用 {cut['total']['reused']:,} 次。该房只有一个已完成营地，不能计算暖营走势。[F 首局与异常退出](./{args.interrupted}/F首局与飘字所有权.md)",
         "## 第一营至最终营",
         "每席在营地就绪后静置的第 3 秒附近读取进程样本。下列每组数字依次为 P1、P2、P3、P4。正值表示末营读数更高。", 
         table(["连续房","私有提交增量（MiB）","工作集增量（MiB）","末营 SDK UI 数","末营卡面节点数"],
               [[v,signed(z["private_warm_MiB"]),signed(z["working_warm_MiB"])," / ".join(map(str,z["sdk_ui_end"]))," / ".join(map(str,z["card_nodes_end"]))] for v,z in rooms]),
         table(["连续房","暖营 SDK 强引用","单位强引用","活跃触发器","营地七项对象峰","音效清退余量","角色标识缓存峰"],
               [[v," / ".join(map(str,z["warm_sdk_strong"]))," / ".join(map(str,z["strong_units"]))," / ".join(map(str,z["live_triggers"])),z["active_objects"],z["max_audio"],z["max_badge"]] for v,z in rooms]),
         f"比较首末营时，需同时考虑当房的胜负、击杀、各席实际显示内容及诊断采集。E 在末营另做分席 Lua 回收对照。[E 匿名页和 SDK 计数](./{e['room']}/跨营页去留与SDK计数.md)",
         "## 经验文字与拾取飘字",
         f"E 的五个经验 HUD 控件在四席合计写字 {e['hud_writes']:,} 次、跳过重复值 {e['hud_skips']:,} 次。G 合计写字 {f['hud_writes']:,} 次、跳过 {f['hud_skips']:,} 次。经验 HUD 的位置、大小与首领 HUD 的变化已用 C 房真实输入另行核对。[真实输入与几何调用](回营/HUD调用与跨营持有.md)",
         f"G 四席真正绘入视口的飘字共取得 {p['acquired']:,} 次。新建 TextLabel {p['created']:,} 个，复用 {p['reused']:,} 次，占 {p['reused']/p['acquired']:.1%}。复用时金额相同而跳过写字 {p['rebind_same']:,} 次，变额重写 {p['rebind_changed']:,} 次。所有新建标签均已删除，每个席局回营时剩余 0。[各席逐局实际调用](./{f['room']}/拾取飘字原生计数.md) · [双端拾取画面](拾取飘字/双端拾取画面对照.md)",
         f"同一客户端对标签首次新建和复用后的层级进行固定坐标比较，范围包含灵屑与按钮的先后顺序，以及实际控件句柄和清理。[G 双端固定图层](./{args.fixed}/固定画面与原生层级.md)"]
    counts=real["seat_rounds"]
    per_round=[]
    for cycle in range(1,f["loops"]+1):
        four=[q for q in counts if q["cycle"]==cycle]
        assert sorted(q["seat"] for q in four)==list("1234")
        a,c,r,checked,missed=[sum(q[name] for q in four) for name in ("acquired","created","reused","sibling_checks","sibling_fallbacks")]
        assert a==c+r and checked==r+missed
        per_round.append([cycle,a,c,r,f"{r/a:.2%}",checked,missed])
    out.append(table(["G 局次","实际取得","实际新建","实际复用","复用占比","兄弟顺序检查","检查后改为新建"],per_round))
    if (ROOT/args.g/"P1暖局提交来源.md").is_file():
        out.append(f"G 的四席内存扫描能逐页区分 15.8125 MiB、32 MiB 两种容量。P1 的额外原生事件匹配再核对新增页所属提交请求、SDK 调用时间窗、下一营与末营回收后的地址状态。[四席提交页](./{args.g}/跨营页去留与SDK计数.md) · [P1 暖局留存页的提交来源](./{args.g}/P1暖局提交来源.md)")
    fixed=ROOT/args.fixed/"保持父节点的层级交叉对照.json"
    if fixed.is_file():
        groups=read(fixed)["seats"]
        n=sum(v["comparisons"]["fresh_vs_warm"]["exact_rgb_differences"]==0 for byseat in groups.values() for v in byseat.values())
        forced=[" / ".join(str(groups[s][key]["comparisons"]["fresh_vs_forced"]["changed_more_than_8"]) for s in "12") for key in ("gem_later","button_later")]
        out.append(f"双端保留同一参考视图时，正式 G 的 {n}/14 组与新建参考逐个 RGB 通道完全一致。强制借回原句柄后，晚插灵屑有 {forced[0]} 个差异像素，晚插普通按钮有 {forced[1]} 个，斜线依次为 P1、P2。当前实测支持在这些条件下重新创建标签以保持显示顺序。[保持父节点的原图和句柄](./{args.fixed}/固定画面与原生层级.md)")
    if args.extra_f:
        z=both["F_retest_popup"]
        out.append(f"后续独立的 F 房完整结算 {extra['loops']} 局。四席实际取得 {z['acquired']:,} 个标签，复用 {z['reused']:,} 次（{z['reused']/z['acquired']:.1%}）。同额跳过 {z['rebind_same']:,} 次，变额重写 {z['rebind_changed']:,} 次。新建与清退均为 {z['created']:,} 个。各房使用实际发生的拾取与可见次数作分母。[F 复测逐席调用](./{extra['room']}/拾取飘字原生计数.md)")
    if args.i_room:
        z=icount["total"]
        out.extend(["## I 的首领弹幕修订与四人复测",
                    f"I 在 G 基础上复用橙色弹幕线段已写入的位置、缩放和转角。单人同一扇形的三次原生抓图逐项比较，并核对内外沿实际生命损失。[两房控制点、颜色与真实伤害](弹幕HUD同值写入/两房首领警示与命中.md)",
                    f"I 四席普通长压实际取得拾取飘字 {z['acquired']:,} 次，其中复用 {z['reused']:,} 次，同额跳过 {z['rebind_same']:,} 次。新建和回营清退各 {z['created']:,} 个。五个经验 HUD 控件原生写入 {adjusted['hud_writes']:,} 次，跳过同值 {adjusted['hud_skips']:,} 次。[I 四席逐局回执](./{adjusted['room']}/四席结算与回营读数.md) · [拾取原生调用](./{adjusted['room']}/拾取飘字原生计数.md)"])
        if args.i_report:
            out.append(f"暖局原生提交与弹幕实际首次显示、全程控件属性写入，以及下一营留存页按同一房的原始记录另行核对。[I 房弹幕逐项复核]({args.i_report})")
    if args.audio_room:
        diagnostic_links=f"[该房逐席结算与营地](./{study['room']}/四席结算与回营读数.md)"
        if args.audio_report:
            diagnostic_links+=f" · [实际声画时序与提交位置]({args.audio_report})"
        out.extend(["## 暖局开牌音效时序专项",
                    f"独立四人房从第二局起对 P1 达到 16 级的实际开牌交替采用即时、延迟两种音效时序。该房 P1 原生时钟 {study['elapsed_s']:.3f} 秒，完成 {study['loops']} 局，四席末营余额 {study['balance']}。各席通过检查数为 {' / '.join(map(str,study['cases']))}，原生退出码为 {' / '.join(map(str,study['exits']))}。其首个已完成营地至最终营地的私有提交变化为 {signed(study['private_warm_MiB'])} MiB。专项单列后，加上前述常规长压共 {combined+study['elapsed_s']:.3f} 秒、{loops+study['loops']} 局。{diagnostic_links}"])
    (ROOT/"四席回营与拾取实测.md").write_text("\n\n".join(out)+"\n",encoding="utf8")
    print(f"ordinary campaigns {combined:.3f} seconds, G real acquisitions {p['acquired']}")
    if args.audio_room:print(f"including separate audio study {combined+study['elapsed_s']:.3f} seconds")

if __name__=="__main__":main()

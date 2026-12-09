"""Check each seat's round result, camp sample, SDK counts and badge/HUD receipts against the supervisor data."""
import argparse
import csv
import json
from pathlib import Path
import re

FIELDS=re.compile(rb"\b(\w+)=([^\s]+)")
OBJECTS=("enemies","projectiles","particles","hero_shots","spit_shots","boss_shots","areas")
EVENTS=("PARTY_SOAK_CAMP_ENTER","PARTY_SOAK_CAMP","PARTY_SOAK_CAMP_HANDLES","FEEDBACK_BADGE_CACHE","FEEDBACK_CLEAR",
        "PARTY_SOAK_HUD_TEXT","NATURAL_RESULT","NATURAL_ACCOUNT","NATURAL_END","PERF_OBJECTS")
TOKENS=[(" event="+e+" ").encode() for e in EVENTS]

def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def timestamp(row):return int(row["counter_ns"])/1e9
def table(head,rows):return "\n".join("| "+" | ".join(map(str,r))+" |" for r in [head,["---"]*len(head),*rows])

def render(report, baseline, baseline_label):
    seats=report['seats']; original=report['native_seats']; keys=list('1234')
    ref=read(baseline/'performance/party_soak.json')
    cycles=original['1']['cycles']
    rounds=original['1']['rounds']
    case_counts=[int(original[s]['cases']) for s in keys]
    checks=f"四席各通过 {case_counts[0]} 项检查" if len(set(case_counts))==1 else "P1 至 P4 通过的检查数分别为 "+"、".join(map(str,case_counts))
    for s in keys:
        assert [{k:r[k] for k in ['cycle','match','reward','balance','outcome','reason','kills','level','ticks']} for r in original[s]['rounds']]==[{k:r[k] for k in ['cycle','match','reward','balance','outcome','reason','kills','level','ticks']} for r in rounds]
    out=['# 四席连续长压的结算、跨营内存与 SDK 对象',
         f"同一组四个真实游戏进程连续完成 {cycles} 局。P1 原生时标共 {original['1']['elapsed_s']:.3f} 秒，各席的比赛编号、结果、奖励和回营到账逐一核对。{checks}，四个进程均在主管回收前正常退出。",
         table(['局','结果','结算原因','战斗拍','总击杀','等级','每席奖励','回营余额'],[[r['cycle'],r['outcome'],r['reason'],r['ticks'],r['kills'],r['level'],r['reward'],r['balance']] for r in rounds]),
         '[四席原始总回执](performance/party_soak.json) · [逐席核对和原始计数](逐席营地与游戏回执.json) · [进程退场](performance/seat_exits.json)',
         '## 按同一营地点核对内存',
         '每席在营地就绪后静置120拍，取开始后第3秒附近、落在静置窗内的进程样本。单位为 MiB，每格依次为私有提交与工作集。SDK 计数和 Lua 堆来自同一次静置末段，均取当时自然读数。私有提交表示进程已提交的私有内存，工作集表示当时驻留的物理页。',
         table(['营地','P1 私有 / 工作集','P2 私有 / 工作集','P3 私有 / 工作集','P4 私有 / 工作集'],[[n,*[f"{seats[s]['camps'][n]['private_B']/2**20:.2f} / {seats[s]['camps'][n]['working_set_B']/2**20:.2f}" for s in keys]] for n in range(cycles+1)]),
         table(['第1营至末营','P1 MiB','P2 MiB','P3 MiB','P4 MiB'],[[name,*[f"{(data[s]['camps'][-1][f]-data[s]['camps'][1][f])/2**20:+.2f}" for s in keys]] for name,data,f in [(baseline_label+' 私有',ref['seats'],'private_B'),('本房私有',seats,'private_B'),(baseline_label+' 工作集',ref['seats'],'working_set_B'),('本房工作集',seats,'working_set_B')]]),
         '## 同一点的包装对象、计时器与卡面模板',
         '每格按 P1、P2、P3、P4 排列。SDK 弱引用和失效但尚未由 Lua 垃圾回收的包装器会随自然回收时点波动。triggers_alive 及各类 timer_alive 均取 SDK 当时实际可运行的数量。',
         table(['营地','Lua MiB','SDK 强引用','单位强引用','SDK 弱引用','UI 缓存','卡面模板 / 节点'],[[n,' / '.join(f"{seats[s]['camps'][n]['lua_kib']/1024:.3f}" for s in keys),*[' / '.join(str(seats[s]['camps'][n]['sdk'][field]) for s in keys) for field in ['sdk_strong','sdk_unit_strong','sdk_weak','sdk_ui']],', '.join(f"{seats[s]['camps'][n]['sdk']['choice_panels']}/{seats[s]['camps'][n]['sdk']['choice_nodes']}" for s in keys)] for n in range(cycles+1)]),
         table(['营地','触发器总数','活跃触发器','活跃 timer','活跃 ctimer','活跃 ltimer','七项活动对象峰值'],[[n,*[' / '.join(str(seats[s]['camps'][n]['sdk'][field]) for s in keys) for field in ['sdk_triggers','sdk_triggers_alive','sdk_timer_alive','sdk_ctimer_alive','sdk_ltimer_alive']],max(max(seats[s]['camps'][n]['active_peaks'].values()) for s in keys)] for n in range(cycles+1)]),
         '## 四席文字更新与玩家标识',
         table(['局','五个经验 HUD 控件原生 set_text 合计','跳过同值 set_text','四席各次清退后的缓存控件数','清退时解除的角色绑定数'],[[n,sum(seats[s]['camps'][n]['hud']['native_writes'] for s in keys),sum(seats[s]['camps'][n]['hud']['duplicate_skips'] for s in keys),', '.join(str(v) for v in sorted({int(z['cached_widgets']) for s in keys for z in seats[s]['badge_cache'] if int(z['round'])==n})),sum(int(z['released_bindings']) for s in keys for z in seats[s]['badge_cache'] if int(z['round'])==n)] for n in range(1,cycles+1)]),
         '各席各局结算及重置时，活跃音效数和循环音效数均为 0。标识控件可在房内复用，清退时解除角色绑定并隐藏。经验和首领 HUD 的几何调用减少量另由 C 房真实输入的离线差分记录。[几何调用与对象寿命](../回营/HUD调用与跨营持有.md)']
    return '\n\n'.join(out)+'\n'
def load_rows(room,seat,owner):
    rows={e:[] for e in EVENTS}
    for line in (room/owner["log"]).open("rb"):
        if not any(t in line for t in TOKENS):continue
        d={k.decode():v.decode() for k,v in FIELDS.findall(line)}
        assert d["run"]==room.name and d["client"]==seat
        if d["event"]=="PERF_OBJECTS" and d["phase"]!="prepare":continue
        rows[d["event"]].append(d)
    return rows

def by_cycle(rows):
    result={int(r["cycle"]):r for r in rows}
    assert len(result)==len(rows)
    return result

def seat_report(room,seat,owner,native):
    records=load_rows(room,seat,owner)
    begin=by_cycle(records["PARTY_SOAK_CAMP_ENTER"]);end=by_cycle(records["PARTY_SOAK_CAMP"])
    sdk=by_cycle(records["PARTY_SOAK_CAMP_HANDLES"]);hud=by_cycle(records["PARTY_SOAK_HUD_TEXT"])
    seq=list(range(native["cycles"]+1))
    assert sorted(begin)==sorted(end)==sorted(sdk)==seq and sorted(hud)==seq[1:]
    medals=records["FEEDBACK_BADGE_CACHE"]
    assert medals and all(r["viewer"]==seat for r in medals)
    assert all(0<=int(r["cached_widgets"])<=11 and 0<=int(r["released_bindings"])<=4 for r in medals)
    clear=records["FEEDBACK_CLEAR"]
    assert clear and all(r["viewer"]==seat and r["voices"]==r["loops"]=="0" for r in clear)
    for n in seq[1:]:
        reasons={r["reason"] for r in clear if int(r["round"])==n}
        assert {"round_ended","reset"}<=reasons
    assert len(records["NATURAL_RESULT"])==len(records["NATURAL_ACCOUNT"])==len(seq)-1
    assert records["NATURAL_END"][-1]["failures"]=="0"
    assert int(records["NATURAL_END"][-1]["cases"])==native["cases"]
    with (room/"performance"/("P"+seat)/"process.csv").open(encoding="utf-8-sig",newline="") as f:
        samples=list(csv.DictReader(f))
    assert all(int(q["pid"])==owner["pid"] for q in samples)
    points=[]
    for n,cp in enumerate(native["camps"]):
        assert n==cp["cycle"] and abs(timestamp(begin[n])-cp["enter_qpc"])<1e-6 and abs(timestamp(end[n])-cp["leave_qpc"])<1e-6
        gap=timestamp(sdk[n])-timestamp(end[n]);assert 0<=gap<2
        matches=[q for q in samples if abs(float(q["qpc_s"])-cp["sample_qpc"])<1e-6]
        assert len(matches)==1 and cp["enter_qpc"]<=cp["sample_qpc"]<=cp["leave_qpc"]
        assert all(int(matches[0][k])==cp[k] for k in ("private_B","working_set_B"))
        obs=[r for r in records["PERF_OBJECTS"] if cp["enter_qpc"]+2<=timestamp(r)<=cp["leave_qpc"]]
        assert obs
        counts={k:int(v) for k,v in sdk[n].items() if k.startswith(("sdk_","choice_"))}
        for kind in ("strong","weak"):
            assert counts["sdk_"+kind]==sum(v for k,v in counts.items() if k.endswith("_"+kind) and k!="sdk_"+kind)
        point=dict(cycle=n,private_B=cp["private_B"],working_set_B=cp["working_set_B"],qpc=cp["sample_qpc"],
                   lua_kib=float(end[n]["lua_kib"]),sdk=counts,sdk_delay_after_lua_s=gap,
                   active_peaks={k:max(int(r[k]) for r in obs) for k in OBJECTS})
        if n:
            row=native["rounds"][n-1]
            res=records["NATURAL_RESULT"][n-1];acc=records["NATURAL_ACCOUNT"][n-1]
            for key in ["match","balance","reward"]:
                assert res[key]==acc[key]==str(row[key])
            assert res["outcome"]==row["outcome"] and res["reason"]==row["reason"]
            assert int(res["round"])==n and int(acc["round"])==n+1 and res["seat"]==acc["seat"]==seat
            point["hud"]={k:int(v) for k,v in hud[n].items() if k.endswith(("_init","_writes","_skips")) or k=="native_writes"}
            assert point["hud"]["native_writes"]==sum(v for k,v in point["hud"].items() if k.endswith(("_writes","_init")) and k!="native_writes")
            assert point["hud"]["duplicate_skips"]==sum(v for k,v in point["hud"].items() if k.endswith("_skips") and k!="duplicate_skips")
        points.append(point)
    return dict(camps=points,badge_cache=[{k:r[k] for k in ["round","tick","reason","released_bindings","cached_widgets"]} for r in medals],
                audio_clears=[{k:r[k] for k in ["round","tick","reason","voices","loops"]} for r in clear])

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("room",type=Path);ap.add_argument("out",type=Path);ap.add_argument("--baseline",type=Path)
    ap.add_argument("--baseline-label",default="C")
    args=ap.parse_args();room,out=args.room,args.out
    perf=room/"performance";native=read(perf/"party_soak.json");owners=read(perf/"seat_processes.json")
    assert native["room"]==owners["run"]==room.name and set(native["seats"])==set(owners["seats"])==set("1234")
    report={"room":room.name,"native_seats":native["seats"],"exits":native["exits"],"seats":{}}
    for seat,owner in owners["seats"].items():
        assert owner["pid"]==native["seats"][seat]["pid"]
        ended=native['exits']['seats'][seat]
        assert ended['pid']==owner['pid'] and ended['process_start_filetime']==owner['process_start_filetime']
        assert ended['code_before_job_cleanup']==ended['code_after_job_cleanup']==0
        report["seats"][seat]=seat_report(room,seat,owner,native["seats"][seat])
    out.mkdir(parents=True,exist_ok=True)
    (out/"逐席营地与游戏回执.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    if args.baseline:
        (out/"四席结算与回营读数.md").write_text(render(report,args.baseline,args.baseline_label),encoding="utf8")
    print(room.name,"cycles",native["cycles"],"seats",list(report["seats"]))
if __name__=="__main__":main()

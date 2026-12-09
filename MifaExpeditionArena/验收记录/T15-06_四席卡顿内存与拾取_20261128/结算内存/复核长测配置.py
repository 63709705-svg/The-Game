"""比较两次 verify_soak30 完整远征结果中的配置、负载、窗口和结算。"""
import argparse
import json
from pathlib import Path


def compare(paths):
    outputs = []
    configs = []
    for report in paths:
        root = json.loads(report.read_text(encoding="utf-8-sig"))
        result = root["native"]["完整远征回归"]
        memory = root["memory_sampling"]
        config = {
            **result["实测配置"],
            "有效客户区": sorted(memory["observed_viewport_samples"]),
            "采帧提供方": root["frame_source"]["source"],
        }
        configs.append(config)
        if memory["minimized_samples"] or memory["window_unobserved_samples"]:
            raise ValueError("存在未识别或最小化的窗口")
        gc = result["回收后内存"]
        rewards = result["伤害与奖励"]["rounds"]
        rounds = []
        if not len(gc["各局结算"]) == len(result["逐局"]) == len(rewards):
            raise ValueError("结算或奖励记录与局数不符")
        for rr, mem, reward in zip(result["逐局"], gc["各局结算"], rewards):
            if not rr["局次"] == mem["round"] == reward["round"]:
                raise ValueError("结算局次不一致")
            phases = rr["四段"]
            rounds.append({
                "局次": rr["局次"], "结果": rr["结算结果"], "时长_战斗秒": rr["普通战斗秒"],
                "自然生成": sum(r["自然生成只数"] for r in phases),
                "击杀": sum(r["击杀只数"] for r in phases),
                "灵屑账本": rr["灵屑"],
                **{k:rr[k] for k in ("普通怪建模路径","普通怪派生模板","灵屑显示控件") if k in rr},
                "末段活怪峰值": phases[-1]["全图活怪峰值"] if phases[-1]["起止战斗秒"][0]==360 else None,
                "实际命中": reward["unique_hits"], "奖励": reward["reward"],
                "私有内存_MiB": round(mem["window"]["process_private_B"]["median"]/2**20, 3),
                "原生私有区域提交_MiB": round(mem["native_private_commit_B"]/2**20, 3),
                "Lua堆_KiB": mem["lua_post_gc_KiB"],
            })
        pbs = [r["window"]["process_private_B"]["median"] for r in gc["各局结算"]]
        outputs.append({
            "运行": root["run"], "实际战斗秒": result["原速普通战斗总秒"],
            "PID":root["process"]["pid"],"进程创建时间":root["process"]["creation_filetime"],
            "工程输入":result["工程输入"],"专项对照":result.get("专项对照"),
            "6至8分钟战斗秒": result["原速6至8分钟段累计秒"], "完整稳定窗": gc["完整采样窗数"],
            "原始提交间隔P95_ms": root["frames"]["p95_ms"], "最大_ms": root["frames"]["max_ms"],
            "采帧覆盖率": root["frames"]["coverage_pct"], "前台采样": memory["foreground_samples"],
            "累计私有内存增量_MiB": round((pbs[-1]-pbs[0])/2**20,3),
            "逐局私有内存差_MiB": [round((b-a)/2**20,3) for a,b in zip(pbs,pbs[1:])],
            "结算后原生分配区构成":gc["结算后首末与逐局变化"]["private_commit_allocation_components"],
            "逐局": rounds,
        })
    if configs[0] != configs[1]:
        raise ValueError(f"配置差异：{configs}")
    notes="每个结算窗使用完整 Lua 回收后的 4 秒进程私有内存中位数，逐局列出实际战斗负载。"
    arms=[r["专项对照"] for r in outputs]
    if all(arms):
        if (arms[0]["随机种子"]!=arms[1]["随机种子"] or outputs[0]["工程输入"]["SHA256"]!=outputs[1]["工程输入"]["SHA256"]
                or {(a["单位建模"],a["灵屑控件"]) for a in arms}!={("swap","create"),("direct","reuse")}
                or outputs[0]["进程创建时间"]==outputs[1]["进程创建时间"]):
            raise ValueError("两场同配置独立进程对照的种子、工程指纹、开关或进程身份不匹配")
        configs[0]["固定引擎种子"]=arms[0]["随机种子"]
        notes+="两场使用同一份运行输入，只有普通单位建模和灵屑控件复用的专项开关不同。"
    else:
        notes+="历史运行的随机出招、拾取半径和局长均可能影响累计工作量。"
    return {"共同配置": configs[0], "实测": outputs,"口径":notes}


if __name__=="__main__":
    command = argparse.ArgumentParser(description=__doc__)
    command.add_argument("reports", type=Path, nargs=2)
    command.add_argument("--out",type=Path)
    args=command.parse_args()
    content=json.dumps(compare(args.reports),ensure_ascii=False,indent=2)
    if args.out: args.out.write_text(content+"\n",encoding="utf-8")
    print(content)

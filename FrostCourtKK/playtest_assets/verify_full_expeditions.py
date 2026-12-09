"""Audit the four full-field rounds used to measure the calibrated horde and pickup workload."""
from collections import Counter
import hashlib
import json

from summarize_present import percentile, summarize
from verify_choices import events, one, require
from verify_horde_pace import audit_round
from verify_memory_attribution import points, trend
from verify_soak_rules import check_rules


def clock(row):
    return int(row["counter_ns"])/1e9


def xp_ledger(rows):
    drops = {r["id"]:int(r["amount"]) for r in events(rows,"XP_ORB_DROP")}
    require(len(drops)==len(events(rows,"XP_ORB_DROP")), "Repeated native XP drop ID")
    pickups, credits = events(rows,"XP_PICKUP"), events(rows,"XP_TEAM")
    require(len(pickups)==len(credits) and len({r["id"] for r in credits})==len(credits),
            "XP credits are duplicated or missing")
    total = 0
    for take, paid in zip(pickups,credits):
        amount = drops[take["id"]]
        total += amount
        require(take["id"]==paid["id"] and take["player"]==paid["player"]=="1" and take["_index"]<paid["_index"]
                and amount==int(take["amount"])==int(paid["gained"]) and total==int(paid["total"]),
                "XP drop, collector or team balance differs")
    require(total==int(one(rows,"TRAINING_PAYLOAD",player=1)["total_xp"]), "Wrong XP at settlement")
    return {"掉落":len(drops),"入账":len(credits),"团队总经验":total}


def presentation_allocations(rows):
    result={}
    enemies=events(rows,"ENEMY_CREATED")
    if any("model_path" in r for r in enemies):
        models={"EN_001":"203042","EN_005":"101479","EN_012":"101479"}
        paths=Counter()
        definitions={}
        model_by_template={}
        for r in enemies:
            key,path=r["template"],r["model_path"]
            require(r["model"]==models.get(r["kind"]) and path in {"direct","swap","fallback"},
                    "Enemy runtime model or construction path differs")
            if path=="direct":
                require(key!="201339863" and definitions.setdefault(r["kind"],key)==key,
                        "Dedicated enemy template changed in the same expedition")
                require(model_by_template.setdefault(key,r["model"])==r["model"],
                        "Two enemy models use the same derived template")
            paths[path]+=1
        result["普通怪建模路径"]=dict(paths)
        result["普通怪派生模板"]=definitions
    draws=events(rows,"SHARD_LABEL_CLEAR")
    if draws:
        totals=Counter()
        for r in draws:
            uses,made,released,discarded,peak=[int(r[k]) for k in ("taken","made","returned","destroyed","peak")]
            require(uses==released and made==discarded and 0<peak<=made<=uses and
                    ((r["mode"]=="reuse" and r["limit"]=="32") or
                     (r["mode"]=="create" and r["limit"]=="0" and made==uses)),
                    "Shard display or teardown totals do not reconcile")
            totals.update({"展示对次":uses,"新建控件对":made,"复用对次":uses-made,"已移除控件对":discarded})
            totals["同时展示峰值对数"]=max(totals["同时展示峰值对数"],peak)
        modes={r["mode"] for r in draws}
        require(len(modes)==1,"Shard control mode changed within an expedition")
        result["灵屑显示控件"]={**totals,"模式":modes.pop()}
    return result


def memory_windows(rows, perf, identity, rounds):
    native={k:events(rows,k) for k in ("MEMDIAG_POINT","MEMDIAG_POINT_END")}
    stages=("prepare","result_pre_gc","result_post_gc")
    records=points(native,perf,identity,stages)
    expected=[("prepare",0,1)]
    for n in range(1,rounds+1):
        expected.extend([("result_pre_gc",n,n),("result_post_gc",n,n),("prepare",n,n+1)])
    require([(r["stage"],r["cycle"],r["round"]) for r in records]==expected and
            all(r["native"]["sink"]=="default" and r["window_samples"]>=2 for r in records),
            "Incomplete or mixed-logging GC/camp observations")
    post=[r for r in records if r["stage"]=="result_post_gc"]
    by_round=[]
    for r in post:
        row=r["native"]
        require(all(int(row[k])==0 for k in ("probe_units","probe_particles","probe_timers")),
                "Old tracked game resource at the post-GC baseline")
        by_round.append({"round":r["round"],"point":r["point"],"window":r["window_memory"],
                         "native_private_commit_B":r["values"]["private_commit_B"],
                         "lua_pre_gc_KiB":float(row["gc_before_kib"]),"lua_post_gc_KiB":float(row["gc_after_kib"])})
    return {"完整采样窗数":len(records),"各局结算":by_round,"结算后首末与逐局变化":trend(post)}


def verify(log, rows, frames, samples, perf, identity, state_at):
    begin=one(rows,"SOAK30_BEGIN")
    rounds=int(one(rows,"SOAK30_FINISH")["rounds"])
    natural=begin.get("required_field_ticks")=="36000"
    require(rounds>=4 and not events(rows,"SOAK30_CYCLE_DEFEAT") and
            ((natural and begin["minimum_rounds"]=="4" and begin["required_late_ticks"]=="2400") or
             (not natural and rounds==4 and begin["required_rounds"]=="4")),
            "Missing native settlements or a scripted defeat in the measured workload")
    rules,_=check_rules(log,rows)
    require(len(rules["rounds"])==rounds, "Missing an independently audited game outcome")
    manifest=json.loads((perf/"expedition-inputs.json").read_text(encoding="utf-8"))
    files=manifest["files_sha256"]
    require(manifest["run"]==identity["run"] and manifest["game"].lower()==identity["image"].lower() and
            manifest["changed_during_test"]==[] and
            all("script/"+name+".lua" in files for name in ("main","mifa_expedition","mifa_progression","mifa_soak_check")),
            "Missing or changing build inputs during the four-round test")
    reference_config={}
    stage_configs={}
    campaigns=[]
    host_fields=0
    field_total=late_total=handoffs=0
    for number in range(1,rounds+1):
        rr=[r for r in rows if r["round"]==str(number)]
        stage_marks=events(rr,"SOAK30_FIELD_STAGE")
        bosses=events(rr,"EXPEDITION_BOSS_ENTER")
        payload=one(rr,"TRAINING_PAYLOAD",player=1)
        if bosses:
            boss=one(rr,"EXPEDITION_BOSS_ENTER",tick=9600)
            require(boss["match"]==payload["match"]==f'{identity["run"]}.r{number}',"Boss handoff mismatch")
            field_ticks,defeat,closing=9600,None,"boss"
            handoffs+=1
        else:
            defeat=one(rr,"TRAINING_PHASE",phase="confirm")
            field_ticks=int(defeat["tick"])
            require(natural and payload["reason"]=="all_down" and payload["outcome"]=="loss" and
                    int(payload["ticks"])==field_ticks and events(rr,"UNIT_DIED",team="hero",tick=field_ticks),
                    "Partial field lacks a native player death and matching loss")
            closing="defeat"
        field_total+=field_ticks
        late_total+=max(0,field_ticks-7200)
        edges=list(range(0,field_ticks,2400))
        require(stage_marks and stage_marks[-1]["stage"]==closing and int(stage_marks[-1]["tick"])==field_ticks,
                f"Wrong terminal field marker in round {number}")
        stage_marks=[r for r in stage_marks[:-1] if int(r["tick"])<field_ticks]+[stage_marks[-1]]
        require([r["stage"] for r in stage_marks[:-1]]==[str(i+1) for i in range(len(edges))] and
                [int(r["tick"]) for r in stage_marks[:-1]]==edges, f"Missing ordinary stage in round {number}")
        case_name="natural_field_end" if natural else "eight_minute_field"
        checks=[r for r in events(rr,"SOAK30_CASE") if r.get("name")==case_name]
        require(len(checks)==1 and checks[0]["pass"]=="1" and (not natural or
                (int(checks[0]["field_ticks"])==field_ticks and int(checks[0]["at_boss"])==int(bool(bosses)))),
                "Native field-end receipt differs from game events")
        pace=audit_round(rr,field_defeat=defeat)
        stages=pace["分段"]
        config={"操作策略":pace["操作策略"],"配置":pace["配置"],"普通战斗速度":int(one(rr,"PACE_RUN")["speed"])}
        for stage,(s,mark,after) in enumerate(zip(stages,stage_marks,stage_marks[1:]),1):
            projected=s.get("镜头投影",{})
            duration_ticks=int(after["tick"])-int(mark["tick"])
            require(duration_ticks<20 or projected.get("样本数",0)>0,"Missing in-game viewport observations")
            decisions=events(rr,"EXPEDITION_SPAWN",stage=stage)
            keys=("interval","cap","floor","pack","ranged","melee","ranged_cap")
            active_config={tuple(int(d[k]) for k in keys) for d in decisions}
            require((len(active_config)==1 or (not decisions and duration_ticks<20)) and
                    all(d["online"]==d["living"]=="1" for d in decisions),
                    f"Ordinary director configuration changed in round {number}, stage {stage}")
            if active_config:
                value=dict(zip(keys,active_config.pop()))
                require(stage_configs.setdefault(stage,value)==value,"Director parameters changed between rounds")
            left,right=clock(mark),clock(after)
            host_fields+=right-left
            stage_frames=[(t,ms) for t,ms in frames if left<=t-ms/1000 and t<=right and ms>0]
            result=summarize(stage_frames,left,right)
            active=sorted(ms for t,ms in stage_frames if state_at(t)[0] in ("field","seal")
                          and state_at(t-ms/1000)[0] in ("field","seal"))
            readings=[r for r in samples if r["round"]==str(number) and left<=clock(r)<right]
            require(duration_ticks<20 or (result["count"]>0 and active and readings),"Missing stage frame or object observations")
            s["墙钟秒"]=round(right-left,3)
            s["全部帧间隔"]=result
            s["剔除选卡的近似帧时间"]={"样本数":len(active),**({k:percentile(active,q) for k,q in
                (("p50_ms",.50),("p95_ms",.95),("p99_ms",.99),("max_ms",1))} if active else {})}
            s["原生阶段采样"]=dict(Counter(r["phase"] for r in readings))
            s["对象采样峰值"]={k:max((int(r[k]) for r in readings),default=None) for k in
                ("peak_enemies","peak_projectiles","peak_particles","orbs","areas","audio","tracked_units")}
        if not reference_config:
            reference_config=config
        require(config==reference_config, "Different gameplay profile, input policy or stage parameters between rounds")
        campaigns.append({"局次":number,"普通战斗秒":field_ticks/20,"抵达首领":bool(bosses),"四段":stages,
                          "灵屑":xp_ledger(rr),"结算结果":payload["outcome"],**presentation_allocations(rr)})
    require(field_total>=36000 and late_total>=2400 and host_fields>=1800,
            "Missing thirty minutes of ordinary field combat or a representative late workload")
    if natural:
        cases=[r for r in events(rows,"SOAK30_CASE") if r.get("name")=="measured_field_workload"]
        require(len(cases)==1 and cases[0]["pass"]=="1" and int(cases[0]["field_ticks"])==field_total and
                int(cases[0]["late_ticks"])==late_total and int(cases[0]["settlements"])==rounds,
                "Independent field-time totals differ from the native log")
    reference_config["调度"]=[stage_configs[s] for s in sorted(stage_configs)]
    comparison={}
    if events(rows,"SOAK30_COMPARISON"):
        raw=one(rows,"SOAK30_COMPARISON")
        require(raw["enemy_models"] in ("swap","direct") and raw["shard_labels"] in ("create","reuse")
                and 0<int(raw["seed"])<=2147483647,"Invalid seeded comparison settings")
        for rr in campaigns:
            paths=rr["普通怪建模路径"]
            require(set(paths)=={raw["enemy_models"]} and paths[raw["enemy_models"]]>0 and
                    rr["灵屑显示控件"]["模式"]==raw["shard_labels"],"An expedition did not exercise the requested paths")
        comparison={"专项对照":{"随机种子":int(raw["seed"]),"单位建模":raw["enemy_models"],"灵屑控件":raw["shard_labels"]}}
    return {"完整局数":rounds,"自然抵达首领局数":handoffs,"原速普通战斗总秒":field_total/20,
            "原速6至8分钟段累计秒":late_total/20,"普通战斗段墙钟总秒":round(host_fields,3),
            "实测配置":reference_config,"工程输入": {"文件数":len(files),"文件":"expedition-inputs.json",
                "SHA256":hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()},
            "逐局":campaigns,"伤害与奖励":rules,"回收后内存":memory_windows(rows,perf,identity,rounds),**comparison,
            "取样说明":"投影按战斗秒采集普通活怪脚下中心，遮挡和HUD会影响画面可辨数。截图只取该局实到的早、中、末采样时刻。"
                      "阶段帧耗按原始QPC切分，段内含选卡。剔除选卡的分位数使用最近的原生阶段标记。"
                      "所有局采用相同的默认日志输出。各局使用同一进程、独立局号和正常存档。"}

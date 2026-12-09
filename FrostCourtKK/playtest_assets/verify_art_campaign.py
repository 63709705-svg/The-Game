"""Cross-reference real campaign events and index the renderer/audio recording for review."""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import datetime
import json
from pathlib import Path
import re
from statistics import median
import subprocess


def read_campaign(log, captures):
    by_event = defaultdict(list)
    stamps, offsets = [], []
    first_picture = None
    year = datetime.fromtimestamp(log.stat().st_mtime).year
    for line in log.read_text(encoding="utf-8",errors="replace").splitlines():
        if "[MIFA]" not in line:
            continue
        values = dict(re.findall(r"(\w+)=([^\s]+)",line.split("[MIFA]",1)[1]))
        if "event" not in values or values.get("run") != log.parent.name:
            continue
        values["time"] = datetime.strptime(f'{year}-{line[1:line.index("]")]}',"%Y-%m-%d %H:%M:%S.%f").timestamp()
        values["tick"] = int(values["tick"])
        by_event[values["event"]].append(values)
        if values["event"] == "ART_FRAME":
            f = captures/f'art_{values["run"]}_f{int(values["frame"]):05d}.png'
            if f.exists():
                birth = f.stat().st_birthtime
                if first_picture is None:
                    first_picture = birth
                stamps.append(values["time"])
                offsets.append(birth-values["time"])

    def video_time(event):
        t = event["time"]
        i = bisect_left(stamps,t)
        adjustment = median(offsets[max(0,i-4):min(len(stamps),i+4)])
        return round(max(0,t+adjustment-first_picture),2)
    return by_event,video_time


def verify(log, captures, out, video):
    e, video_time = read_campaign(log,captures)
    receipt = e["ART_TEST_END"][-1]
    assert receipt["failures"] == "0" and receipt["owners"] == "1"
    assert e["PACE_RUN"][0]["speed"] == "1"
    actions = {a["key"]:a for a in e["UNIT_ACTION"] if a["action"].startswith("cast_")}
    casts = {r["key"]:r for r in e["CAST_COMMITTED"] if r.get("generation")=="0"}
    areas = {"r1.a"+r["id"]:r for r in e["AREA_CAST"]}
    for key,r in {**casts,**areas}.items():
        assert actions[key]["tick"]==r["tick"] and actions[key]["socket"]=="right_hand_effect", key
    damage = {r["key"]:r for r in e["DAMAGE_APPLIED"]}
    pulses = {(r["id"],r["tick"]) for r in e["AREA_PULSE"]}
    warnings = {(r["group"],r["kind"],r["tick"]) for r in e["BOSS_WARN"]}
    checked = Counter()
    for a in e["FEEDBACK_AUDIO"]:
        assert a["native"]=="1",a
        kind,token,tick=a["kind"],a["token"],a["tick"]
        if kind=="orb_cast":
            assert casts[token]["tick"]==tick
        elif kind in ("hit","hurt"):
            assert damage[token]["tick"]==tick
        elif kind=="mark_cast":
            assert areas[token.replace(".area.",".a")]["tick"]==tick
        elif kind=="mark_fire":
            assert (token.split(".")[-1],tick) in pulses
        elif kind in ("barrage","tracking"):
            assert (token.split(".")[-1],kind,tick) in warnings
        else:
            continue
        checked[kind]+=1
    assert checked["orb_cast"] and checked["hit"] and checked["mark_fire"] and checked["barrage"]
    assert [r["to"] for r in e["BOSS_PHASE"]]==["2","3"] and e["BOSS_DEATH"]
    def first(name,**terms):
        return next((v for v in e[name] if all(v.get(k)==val for k,val in terms.items())),None)
    moments=[]
    def chapter(label,event,before,after):
        if event:
            t=video_time(event)
            moments.append(dict(label=label,position=t,tick=event["tick"],start=max(0,round(t-before,2)),seconds=before+after))
    chapter("闻烛行走发珠",first("UNIT_ACTION",action="cast_moving"),.5,4.5)
    chapter("伏燃印起手与触发",first("AREA_CAST",spell="SP_007"),.7,4.3)
    chapter("蚀光涡与命中",first("AREA_CAST",spell="SP_013"),.6,4.4)
    chapter("蚀液喷兽抬头与吐射",first("SPIT_FIRE"),1.4,3.6)
    chapter("封像受损与碎裂",first("SEAL_BREAK"),2,3)
    chapter("灼相调律",first("PACE_CHOICE",kind="attune"),1.4,2.6)
    chapter("首领扇形弹幕预警",first("BOSS_WARN",kind="barrage"),.6,4.4)
    chapter("首领追踪预警",first("BOSS_WARN",kind="tracking"),.6,4.4)
    chapter("第三阶段",first("BOSS_PHASE",to="3"),.8,3.2)
    chapter("首领死亡与结算",first("BOSS_DEATH"),1,5)
    moments.sort(key=lambda m:m["position"])
    report=dict(run=log.parent.name,result=receipt,field_ticks=e["BOSS_SPAWN"][0]["tick"],
        phase_changes=[dict(stage=r["to"],tick=r["tick"]) for r in e["BOSS_PHASE"]],
        skills=dict(Counter(r["spell"] for r in [*casts.values(),*areas.values()])),
        release_action_same_tick={"orb":len(casts),"area":len(areas)},
        audible_api_calls=dict(Counter(a["kind"] for a in e["FEEDBACK_AUDIO"])),
        mechanical_event_and_audio_call_same_tick=dict(checked),maximum_ordinary=max(int(a["ordinary"]) for a in e["FEEDBACK_AUDIO"]),
        maximum_loop=max(int(a["loops"]) for a in e["FEEDBACK_AUDIO"]),seal_result=[v["outcome"] for v in e["SEAL_END"]],
        chapters=moments,notes="普通音效按并发和优先级限流。此处同拍指游戏调用，输出设备之后的实测延时另见波形对时报告。")
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    if video:
        command=["ffmpeg","-hide_banner","-loglevel","error","-y","-filter_complex_threads","2"]
        filters=[]
        for i,m in enumerate(moments):
            command.extend(["-threads","2","-ss",str(m["start"]),"-t",str(m["seconds"]),"-i",str(video)])
            filters.extend([f"[{i}:v]setpts=PTS-STARTPTS[v{i}]",f"[{i}:a]asetpts=PTS-STARTPTS[a{i}]"])
        streams="".join(f"[v{i}][a{i}]" for i in range(len(moments)))
        filters.append(f"{streams}concat=n={len(moments)}:v=1:a=1[v][a]")
        # One AAC encode keeps encoder priming out of the individual cut points.
        command.extend(["-filter_complex",";".join(filters),"-map","[v]","-map","[a]","-c:v","libx264",
            "-preset","veryfast","-crf","20","-threads","6","-c:a","aac","-b:a","160k","-movflags","+faststart",
            str(out.with_name("音画重点回放.mp4"))])
        subprocess.run(command,check=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log",type=Path)
    parser.add_argument("captures",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--video",type=Path)
    a=parser.parse_args()
    verify(a.log,a.captures,a.out,a.video)

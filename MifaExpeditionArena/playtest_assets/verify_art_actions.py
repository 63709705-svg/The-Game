"""Cross-check native four-seat movement, cast origins, emission/hit clocks and boss animations."""
import argparse
import json
from pathlib import Path

from verify_build import events, load, one, require


def four(folder):
    logs=sorted(folder.glob("lua_player*_*.log"))
    require(len(logs)==4,"Four native client logs required")
    baseline=None
    peers=set()
    result={}
    for path in logs:
        rows=load(path,"ART_TEST")
        peer=int(rows[0]["client"])
        require(rows[0]["run"]==folder.name and peer not in peers,"Duplicate or stale client")
        peers.add(peer)
        begin=one(rows,"ACTION_CHECK_BEGIN")
        end=one(rows,"ACTION_CHECK_END",seats=4)
        rows=[r for r in rows if begin["_index"]<=r["_index"]<=end["_index"]]
        tracks=events(rows,"ACTION_TRACK")
        require({int(r["actor"]) for r in tracks}=={1,2,3,4} and len(tracks)==4,"Missing motion samples")
        detail=[]
        for r in tracks:
            h,key=r["actor"],r["key"]
            shot=one(rows,"CAST_COMMITTED",source=h,key=key,moving=1,spell="SP_003",generation=0)
            anim=one(rows,"UNIT_ACTION",actor=h,key=key,kind="CH_001",action="cast_moving",socket="right_hand_effect",clip="walk")
            require(anim["tick"]==shot["tick"] and int(anim["fx"])>0,"Moving cast did not coincide with native release")
            b=float(r["x1"])-float(r["x0"]);a=float(r["x2"])-float(r["x1"])
            require(r["frames"]=="6" and r["moving"]=="1" and min(b,a)>20 and .65<a/b<1.45,"Motion interrupted")
            detail.append({"席位":int(h),"弹体":key,"施法拍":int(shot["tick"]),"前6拍厘米":round(b,2),"后6拍厘米":round(a,2)})
        require(len({v["施法拍"] for v in detail})==1,"Players did not cast simultaneously")
        still=one(rows,"UNIT_ACTION",actor=1,action="cast_still",clip="ability_1",socket="right_hand_effect")
        one(rows,"CAST_COMMITTED",key=still["key"],moving=0,tick=still["tick"])
        crawler=end["crawler"];spitter=end["spitter"]
        bite=events(rows,"UNIT_ACTION",actor=crawler,kind="EN_001",action="melee",clip="attack1")[0]
        one(rows,"DAMAGE_APPLIED",key=bite["key"],source=crawler,kind="melee",tick=bite["tick"])
        launch=events(rows,"SPIT_FIRE",source=spitter)[0]
        charge=one(rows,"SPIT_WARN",key=launch["key"])
        one(rows,"UNIT_ACTION",actor=spitter,action="windup",clip="attack_prepare",key=charge["key"],tick=charge["tick"])
        one(rows,"UNIT_ACTION",actor=spitter,action="spit",clip="attack1",socket="fx_03",key=launch["key"],tick=launch["tick"])
        require(int(launch["tick"])-int(charge["tick"])==20 and launch["tick"]==charge["fire_at"],"Spit released off schedule")
        for a in (crawler,spitter,"4"):
            dead=one(rows,"UNIT_DIED",target=a)
            one(rows,"UNIT_ACTION",actor=a,action="death",clip="die",tick=dead["tick"],life=dead["life"])
        resurrect=one(rows,"HERO_REVIVED",player=4)
        one(rows,"UNIT_ACTION",actor=4,action="revive",life=resurrect["life"],tick=resurrect["tick"])
        signature=[(r["event"],r["tick"],r.get("action"),r.get("kind"),r.get("actor"),r.get("key"),r.get("x0"),r.get("x1"),r.get("x2"))
                   for r in rows if r["event"] in {"UNIT_ACTION","ACTION_TRACK","CAST_COMMITTED","SPIT_WARN","SPIT_FIRE","UNIT_DIED"}]
        if baseline is not None: require(signature==baseline,"Client action timeline diverged")
        baseline=signature
        result={"运行":folder.name,"动作前后路径":detail,"一致事件数":len(signature),"喷兽预备拍":int(charge["tick"]),
                "喷兽口部发射拍":int(launch["tick"]),"爬兽近击命中拍":int(bite["tick"]),"P4复活生命序号":int(resurrect["life"])}
    require(peers=={1,2,3,4},"Missing independent clients")
    return result


def boss(folder):
    path,=folder.glob("lua_player01_*.log")
    rows=load(path,"ART_TEST")
    require(rows[0]["run"]==folder.name,"Wrong expedition")
    defeated=one(rows,"BOSS_DEATH")
    death=one(rows,"BOSS_ANIM",action="death",clip="die",tick=defeated["tick"])
    require(abs(float(death["rate"])-3.166/(23/20))<.0001,"Boss death take exceeds its display window")
    dies=one(rows,"UNIT_ACTION",kind="BS_001",action="boss_death",tick=defeated["tick"])
    require(dies["actor"]==defeated["target"],"Boss death animation on wrong body")
    warnings=events(rows,"BOSS_WARN")
    fired={r["key"]:r for r in events(rows,"BOSS_FIRE")}
    cancelled={r["key"] for r in events(rows,"BOSS_WARN_CANCEL")}
    require({w["key"] for w in warnings}==set(fired)|cancelled and len(warnings)==len(fired)+len(cancelled)
            and not (set(fired)&cancelled),"Unreconciled boss warnings")
    phases=set(); totals={}
    for w in warnings:
        phase=int(w["stage"]);kind=w["kind"]; group=w["group"]
        phases.add(phase)
        group_warnings=[r for r in warnings if r["group"]==group]
        action="barrage" if any(r["kind"]=="barrage" for r in group_warnings) else "tracking"
        anim=one(rows,"BOSS_ANIM",action=action,tick=w["tick"],phase=phase)
        require(anim["clip"]==("attack1" if action=="barrage" else "ability_20001"),"Wrong boss take")
        rate=1.066/1.4 if action=="barrage" else 2.2/1.8
        require(abs(float(anim["rate"])-rate)<.0001,"Wrong attack playback rate")
        if w["key"] in fired:
            fire=fired[w["key"]]
            require(fire["tick"]==w["fire_at"] and int(fire["tick"])-int(w["tick"])==(28 if kind=="barrage" else 36),
                    "Misaligned release")
            one(rows,"BOSS_RELEASE_SOCKET",key=w["key"],source=w["source"],native=1,tick=fire["tick"],
                socket="attack1" if kind=="barrage" else "attack2")
            totals[kind]=totals.get(kind,0)+1
    require(phases=={1,2,3} and set(totals)=={"barrage","tracking"},"Incomplete attack coverage")
    hits=[]
    for r in events(rows,"DAMAGE_APPLIED",source=defeated["target"],kind="ranged"):
        f=fired[r["key"]]
        require(int(f["tick"])<int(r["tick"])<int(f["expires"]) and float(r["actual"])<float(r["before"]),
                "Damage outside real flight interval")
        hits.append({"弹号":r["key"],"发射拍":int(f["tick"]),"命中拍":int(r["tick"]),"掉血":float(r["amount"])})
    return {"运行":folder.name,"主体":int(dies["model"]),"经历阶段":sorted(phases),"完成发射":totals,
            "取消预警":len(cancelled),"实际命中":hits,"死亡拍":int(defeated["tick"]),
            "死亡原片秒":3.166,"死亡播放速率":float(death["rate"]),"死亡播放时间秒":round(3.166/float(death["rate"]),3)}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--four",type=Path,required=True);p.add_argument("--full",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    args.out.write_text(json.dumps({"四席动作":four(args.four),"单人实战首领":boss(args.full)},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")

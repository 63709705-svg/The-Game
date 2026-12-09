"""Reconcile two single-player native expedition runs and their 8-minute pacing."""
import argparse
import bisect
from collections import Counter
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import subprocess

from verify_build import events, load, one, ordered, require


def tick(row):
    return int(row["tick"])


def index_unique(rows, key):
    result = {row[key]: row for row in rows}
    require(len(result) == len(rows), f"Duplicate {key} in {rows[0]['event'] if rows else 'records'}")
    return result


def native_growth(rows, profile):
    pace = one(rows, "XP_PACE", profile=profile, seats=1)
    first, step, cap = (int(pace[key]) for key in ("first", "step", "cap"))
    late_from, late_step = int(pace.get("late_from",14)), int(pace.get("late_step",0))
    require(first > 0 and step >= 0 and cap >= first, "Invalid XP curve")
    if "late_step" in pace:
        require(late_from == 14 and late_step == (8 if profile == "tuned" else 0), "Unexpected late growth curve")
    def required(level):
        return min(cap, first + (level-1)*step) + max(0,level-late_from)*late_step

    spawns = index_unique(events(rows, "ENEMY_SPAWN", reason="ok"), "target")
    deaths = index_unique(events(rows, "UNIT_DIED", team="enemy"), "target")
    damage = {(r["key"],r["target"]): r for r in events(rows,"DAMAGE_APPLIED")}
    for actor, death in deaths.items():
        hit = damage.get((death["key"], actor))
        require(actor in spawns and hit and death["source"]=="1" and hit["source"]=="1"
                and tick(hit)==tick(death) and float(hit["before"])>0 and float(hit["actual"])<=.01,
                f"Enemy {actor} did not die from recorded player combat")
    drops = index_unique(events(rows,"XP_ORB_DROP"), "id")
    require(len({r["source"] for r in drops.values()})==len(drops), "Duplicate drops from one enemy life")
    for drop in drops.values():
        source = drop["source"]
        require(source in deaths and spawns[source]["kind"]==drop["kind"] and
                tick(deaths[source])==tick(drop) and int(drop["amount"])=={"EN_001":4,"EN_005":6,"EN_012":6}[drop["kind"]],
                f"Drop {drop['id']} has no matching enemy death or payout")
    pickups = events(rows,"XP_PICKUP")
    totals = index_unique(events(rows,"XP_TEAM"), "id")
    require(len(pickups)==len(totals)==len({r["id"] for r in pickups}) and
            set(totals)=={r["id"] for r in pickups}, "Duplicate/mismatched XP credits")
    level, xp, total = 1, 0, 0
    milestones = []
    for pickup in pickups:
        orb = pickup["id"]
        drop, team = drops[orb], totals[orb]
        amount = int(drop["amount"])
        require(pickup["player"]==team["player"]=="1" and
                int(pickup["amount"])==int(team["gained"])==amount, "Credit owner or amount mismatch")
        ordered(drop,pickup,team)
        xp += amount
        total += amount
        while xp>=required(level):
            xp -= required(level)
            level += 1
            milestones.append((str(level),tick(pickup)))
        require((int(team["level"]),int(team["xp"]),int(team["total"]),int(team["threshold"]))==
                (level,xp,total,required(level)), f"Ledger mismatch after {orb}")
    require(milestones==[(r["level"],tick(r)) for r in events(rows,"XP_LEVEL")],
            "Level-ups were not produced by recorded pickups")
    return {"first":first,"step":step,"cap":cap,"late_from":late_from,"late_step":late_step,"team_level":level,"xp":xp,"total":total,
            "deaths":len(deaths),"drops":len(drops),"pickups":len(pickups)}, milestones


def player_choices(rows):
    ranks = {"SP_003":1,"SP_007":0,"SP_013":0}
    levels, nodes, imprint, pauses = [], {}, None, []
    applied = events(rows,"CHOICE_APPLIED")
    picks = index_unique(events(rows,"PACE_CHOICE",seat=1),"reward")
    require(len(picks)==len(applied),"Every scripted choice must reach the normal native button")
    for award in applied:
        reward, batch, option = award["reward"],award["batch"],award["option"]
        pick = picks[reward]
        offer = one(rows,"CHOICE_OFFER",player=1,reward=reward,batch=batch)
        opened = one(rows,"CHOICE_OPEN",batch=batch)
        closed = one(rows,"CHOICE_CLOSE",batch=batch)
        sent = one(rows,"CHOICE_INPUT_SENT",source=1,reward=reward,batch=batch,option=option,origin="ui")
        sync = one(rows,"CHOICE_INPUT_SYNC",source=1,reward=reward,batch=batch,option=option,
                   origin="ui",accepted=1,reason="applied")
        probes = [r for r in events(rows,"CHOICE_NATIVE_PROBE",source=1,touch=0)
                  if offer["_index"]<r["_index"]<sent["_index"]]
        require(award["origin"]=="ui" and pick["option"]==option and pick["batch"]==batch and
                option in offer["options"].split(",") and len(probes)==1 and
                probes[0]["button"]==probes[0]["resolved"] and probes[0]["resolved"] not in {"nil","0"},
                f"Unconfirmed native input for {reward}")
        ordered(offer,opened,probes[0],sent,award,sync)
        require(tick(opened)==tick(closed)==tick(award) and int(closed["clock"])>int(opened["clock"]),
                f"Missing frozen battle interval or unadvanced choice clock during {reward}")
        pauses.append(int(closed["clock"])-int(opened["clock"]))
        if option in ranks:
            require(int(float(award["before"]))==ranks[option] and
                    int(float(award["after"]))==ranks[option]+1, f"Injected spell rank on {option}")
            ranks[option] += 1
        if ".level" in batch:
            levels.append((int(opened["level"]),tick(opened)))
        elif ".attune" in batch:
            tune=one(rows,"ATTUNE_APPLIED",player=1,reward=reward,batch=batch,element=option)
            node,spell=int(tune["node"]),tune["spell"]
            require(ranks[spell]==node and (spell,node) not in nodes,"Unearned/duplicate attunement")
            nodes[(spell,node)]={"spell":spell,"node":node,"element":option,"tick":tick(award)}
        elif ".EV_002" in batch:
            require(imprint is None and option.startswith("AU_"), "Duplicate or invalid seal award")
            imprint={"id":option,"tick":tick(award)}
    return {"levels":levels,"spell_levels":ranks,"attunements":list(nodes.values()),"imprint":imprint,
            "native_choices":len(applied),"paused_control_ticks":sum(pauses)}


def minutes(rows, samples):
    deaths = events(rows,"UNIT_DIED",team="enemy")
    damage = [r for r in events(rows,"DAMAGE_APPLIED",target=1) if float(r["amount"])>0]
    times = [tick(r) for r in samples]
    windows = []
    for phase in range(4):
        start, end = phase*2400,(phase+1)*2400
        within = lambda r: start<=tick(r)<end
        observed = [r for r in samples if within(r)]
        require(observed, f"No native samples for stage {phase+1}")
        phase_deaths = [r for r in deaths if within(r)]
        def spans(test):
            groups=[]
            for row in observed:
                if not test(row): continue
                if not groups or tick(row)-tick(groups[-1][-1])>20:
                    groups.append([])
                groups[-1].append(row)
            return groups
        def describe(group):
            a,b=group[0],group[-1]
            return {"start":tick(a),"end":tick(b),"sampled_seconds":len(group),
                    "displacement_cm":round(math.hypot(float(b["x"])-float(a["x"]),float(b["y"])-float(a["y"])),1),
                    "kills":sum(tick(a)<=tick(k)<=tick(b) for k in phase_deaths)}
        threat_spans=spans(lambda r: int(r["warnings"])+int(r["projectiles"])>0)
        def stationary(row):
            i=bisect.bisect_left(times,tick(row))
            if i==0 or tick(row)-times[i-1]>20: return False
            prev=samples[i-1]
            return row["moving"]=="0" and prev["moving"]=="0" and math.hypot(
                float(row["x"])-float(prev["x"]),float(row["y"])-float(prev["y"]))<=10
        still_spans=[describe(group) for group in spans(stationary)]
        idle_kills = 0
        for kill in phase_deaths:
            at = bisect.bisect_right(times,tick(kill))-1
            if 0<at and tick(kill)-times[at]<=20 and times[at]-times[at-1]<=20:
                last,prior=samples[at],samples[at-1]
                if last["moving"]=="0" and prior["moving"]=="0" and math.hypot(
                        float(last["x"])-float(prior["x"]),float(last["y"])-float(prior["y"]))<=10:
                    idle_kills+=1
        threatened = [r for r in observed if int(r["warnings"])+int(r["projectiles"])>0]
        angles = [r for r in damage if within(r)]
        windows.append({"stage":phase+1,"sampled_seconds":len(observed),"kills":len(phase_deaths),
                        "kills_with_two_stationary_samples":idle_kills,
                        "ranged_warnings":sum(within(r) for r in events(rows,"SPIT_WARN")),
                        "ranged_shots":sum(within(r) for r in events(rows,"SPIT_FIRE")),
                        "seconds_with_warning_or_projectile":len(threatened),
                        "first_threat_tick":tick(threatened[0]) if threatened else None,
                        "longest_observed_ranged_pressure":describe(max(threat_spans,key=len)) if threat_spans else None,
                        "stationary_kill_window":max((sp for sp in still_spans if sp["kills"]),
                            key=lambda sp:(sp["kills"],sp["sampled_seconds"]),default=None),
                        "hero_hits":len(angles),"minimum_sampled_hp":min(float(r["hp"]) for r in observed),
                        "incoming_kinds":dict(Counter(r["kind"] for r in angles))})
    return windows, damage


def run(path, profile):
    rows=load(path,"PACE")
    require(rows[0]["client"]=="1","Supply the single player's engine log")
    entry=one(rows,"PACE_RUN",players=1,profile=profile)
    terminal=one(rows,"PACE_END",failures=0,owners=1)
    ready=events(rows,"READY")
    require(ready and all(r["players"]==r["roster"]=="1" for r in ready),"Wrong roster")
    battle=[r for r in rows if r["round"]==entry["round"] and r["_index"]<=terminal["_index"]]
    boss=one(battle,"EXPEDITION_BOSS_ENTER",tick=9600)
    ordinary=[r for r in battle if r["_index"]<boss["_index"]]
    growth,milestones=native_growth(ordinary,profile)
    choices=player_choices(ordinary)
    require([(str(level),at) for level,at in choices["levels"]]==milestones,"Level/choice batch mismatch")
    require([(n["node"],n["element"]) for n in choices["attunements"] if n["spell"]=="SP_003"]==
            [(7,"EL_1"),(14,"EL_4")],
            "The repeated focused route did not earn both attunements")
    phases=events(battle,"EXPEDITION_STAGE")
    require([int(r["stage"]) for r in phases]==[1,2,3,4] and
            [int(r["from"]) for r in phases]==[0,2400,4800,7200] and
            [int(r["until_tick"]) for r in phases]==[2400,4800,7200,9600],
            "Four 120-second windows not completed")
    one(battle,"PACE_FINISH",phase="boss")
    samples=events(battle,"PACE_SAMPLE",player=1)
    require(samples and all(tick(a)<=tick(b) for a,b in zip(samples,samples[1:])),"Unordered samples")
    require(all(float(r["native_level"])==1 and float(r["native_xp"])==0 and
                abs(float(r["max_hp"])-100)<=.01 and 0<float(r["hp"])<=100.01 for r in samples),
            "Template hero gained native XP, a level or unearned HP during natural progression")
    windows,damages=minutes(ordinary,samples)
    require(damages, "No incoming native HP damage was observed in this representative route")
    frames=events(battle,"PACE_FRAME")
    require(frames and all(int(b["frame"])==int(a["frame"])+1 for a,b in zip(frames,frames[1:])),
            "Missing native capture frame counters")
    require(int(frames[0]["battle"])<=40 and int(frames[-1]["battle"])>=9580,
            "Recorded sequence did not span the whole expedition")
    seal=one(battle,"SEAL_OPEN")
    seal_end=one(battle,"SEAL_END")
    imprint=choices["imprint"]
    require(seal_end["outcome"]=="success" and imprint and tick(seal)<=tick(seal_end)<=imprint["tick"],
            "Missing completed seal and personal reward")
    major=min(damages,key=lambda r:float(r["actual"])) if damages else None
    moments={"first_level":milestones[0][1],
                "seal_open":tick(seal),"seal_cleared":tick(seal_end),"imprint":imprint["tick"],
                "first_injury":tick(damages[0]) if damages else None,
                "lowest_hp_hit":{"tick":tick(major),"hp":float(major["actual"]),"kind":major["kind"]} if major else None,
                "boss_entry":tick(boss)}
    capture_times={name:at for name,at in moments.items() if isinstance(at,int)}
    capture_times.update({f"{n['spell']}_node{n['node']}":n['tick'] for n in choices['attunements']})
    for window in windows:
        for name in ("longest_observed_ranged_pressure","stationary_kill_window"):
            interval=window[name]
            if interval:
                for edge in ("start","end"):
                    capture_times[f"stage{window['stage']}_{name}_{edge}"]=interval[edge]
    if major: capture_times["lowest_hp_hit"]=tick(major)
    anchors={}
    for name,at in capture_times.items():
        frame=min(frames,key=lambda r:abs(int(r["battle"])-at))
        anchors[name]={"frame":int(frame["frame"]),"battle_tick":int(frame["battle"])}
    return {"run":entry["run"],"profile":profile,"policy":entry["policy"],"speed":entry["speed"],
            "native_fixture_cases":int(terminal["cases"]),
            "growth":growth,"choices":choices,"milestone_ticks":moments,"phases":windows,
            "native_hero":{"samples":len(samples),"level":1,"experience":0,"max_hp":100},
            "sampled_hp_range":[min(float(r["hp"]) for r in samples),max(float(r["hp"]) for r in samples)],
            "recording":{"frames":len(frames),"first":int(frames[0]["frame"]),"last":int(frames[-1]["frame"]),
                         "nearest_frames":anchors}}


def verify_replay(report, folder):
    manifests=[(file,json.loads(file.read_text(encoding="utf-8-sig"))) for file in folder.glob("*回放索引.json")]
    matches=[(file,meta) for file,meta in manifests if meta["run"]==report["run"]]
    require(len(matches)==1,"Expected one encoded replay manifest for the native run")
    file,meta=matches[0]
    video=folder/meta["video"]
    proc=subprocess.run(["ffprobe","-v","error","-select_streams","v:0","-count_frames","-show_entries",
                         "stream=width,height,avg_frame_rate,nb_read_frames,duration","-of","json",str(video)],
                        capture_output=True,text=True,check=True)
    stream=json.loads(proc.stdout)["streams"][0]
    recorded=report["recording"]
    samples,encoded_frames=recorded["frames"],int(stream["nb_read_frames"])
    fps=Fraction(stream["avg_frame_rate"])
    require(samples==meta["expected_samples"] and fps>=8 and encoded_frames==samples*fps/8 and
            abs(float(stream["duration"])-samples/8)<.01 and meta["playback_multiplier"]==4
            and meta["sampled_control_seconds"]==.5, "Encoded video timing/frames do not match the native clock")
    held=meta["held_previous_frame"]
    require(len(set(held))==len(held) and all(recorded["first"]<n<=recorded["last"] for n in held),
            "Invalid held-frame indices")
    with video.open("rb") as source:
        digest=hashlib.file_digest(source,"sha256").hexdigest()
    recorded.update({"manifest":file.name,"video":video.name,"sha256":digest,"width":stream["width"],
                     "height":stream["height"],"encoded_fps":float(fps),"encoded_frames":encoded_frames,
                     "seconds":float(stream["duration"]),"unique_capture_slots":samples-len(held),
                     "held_previous_frame":held})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline",type=Path)
    parser.add_argument("--tuned",type=Path)
    parser.add_argument("--replays",type=Path,help="Verify rendered MP4s and sample manifests with ffprobe")
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    require(args.baseline or args.tuned,"Provide at least one log")
    runs=[run(path,profile) for profile,path in (("baseline",args.baseline),("tuned",args.tuned)) if path]
    if args.replays:
        for r in runs: verify_replay(r,args.replays)
    result={"passed":True,"tick_hz":20,"runs":runs}
    if len(runs)==2:
        before,after=runs
        require(before["policy"]==after["policy"] and before["speed"]==after["speed"] and
                before["run"]!=after["run"],"Controls or playback speed changed between runs")
        for report,expected_first in ((before,10),(after,22)):
            curve=report["growth"]
            require(curve["first"]==expected_first and curve["step"]==2 and
                    curve["cap"]==curve["first"]+8*curve["step"],
                    "The tested curves differ from the single-parameter calibration")
        def tune_time(report,node):
            return next((x["tick"] for x in report["choices"]["attunements"]
                         if x["spell"]=="SP_003" and x["node"]==node),None)
        def longest_wait(report):
            points=[(1,0)]+report["choices"]["levels"]
            a,b=max(zip(points,points[1:]),key=lambda pair:pair[1][1]-pair[0][1])
            return {"from_level":a[0],"to_level":b[0],"start_tick":a[1],"end_tick":b[1],"seconds":(b[1]-a[1])/20}
        result["comparison"]={"first_level_seconds":[r["milestone_ticks"]["first_level"]/20 for r in runs],
            "first_attunement_seconds":[None if tune_time(r,7) is None else tune_time(r,7)/20 for r in runs],
            "second_attunement_seconds":[None if tune_time(r,14) is None else tune_time(r,14)/20 for r in runs],
            "total_xp":[r["growth"]["total"] for r in runs],
            "longest_completed_level_waits":[longest_wait(r) for r in runs]}
    body=json.dumps(result,ensure_ascii=False,indent=2)+"\n"
    if args.output:args.output.write_text(body,encoding="utf-8")
    else:print(body,end="")


if __name__=="__main__":
    main()

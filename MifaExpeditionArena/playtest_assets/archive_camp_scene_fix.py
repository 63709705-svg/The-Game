"""Archive the final camp run and compare the fifth field, four late camps and natural combat receipts."""
import argparse
from bisect import bisect_right
from collections import Counter
import csv
import json
from math import hypot
from pathlib import Path

from archive_camp_comparison import LABELS, archive, combine, read, verify_camps, verify_regions, write_json
from compare_natural_receipts import compare as compare_receipts


MIB = 1048576
PLACED_XY = -3398.425, 2403.240
FINAL_LABEL = "复用、宿主修正与预放单位禁普攻"
STUDY_RANGE = 7290, 7360


def scene_and_combat(folder, fixed):
    log, = folder.glob("lua_player01_*.log")
    counts = {i: Counter() for i in range(1,11)}
    stamps, settings = [], []
    kinds = {b"SCENE_PLACED_ATTACK", b"CAST_COMMITTED", b"DAMAGE_APPLIED", b"UNIT_DIED",
             b"XP_ORB_DROP", b"XP_PICKUP", b"SOAK30_SAMPLE", b"ENEMY_SPAWN", b"PACE_SAMPLE"}
    with log.open("rb") as stream:
        for line in stream:
            if b"[MIFA] " not in line or b" event=" not in line:
                continue
            message = line.partition(b"[MIFA] ")[2]
            kind = message.partition(b" event=")[2].partition(b" ")[0]
            if kind not in kinds:
                continue
            raw = dict(item.split(b"=",1) for item in message.split() if b"=" in item)
            cycle, tick = int(raw[b"round"]), int(raw[b"tick"])
            if kind == b"SCENE_PLACED_ATTACK":
                settings.append({k.decode(): v.decode() for k,v in raw.items()})
                continue
            if cycle not in counts or not tick:
                continue
            c = counts[cycle]
            if kind == b"SOAK30_SAMPLE" and cycle == 5:
                stamps.append((int(raw[b"counter_ns"])/1e9, tick, raw[b"phase"].decode()))
            elif kind == b"CAST_COMMITTED" and raw[b"source"] == b"1":
                c["hero_casts"] += 1
            elif kind == b"DAMAGE_APPLIED" and raw[b"source"] == b"1":
                c["hero_damage_events"] += 1
            elif kind == b"XP_PICKUP":
                c["picked_xp"] += int(raw[b"amount"])
            elif kind == b"UNIT_DIED" and raw.get(b"team") == b"enemy" and raw.get(b"source") == b"0" and raw.get(b"kind") == b"native":
                c["native_source_zero_deaths"] += 1
                if raw[b"hits"] == b"0":
                    c["native_source_zero_no_hit_deaths"] += 1
            elif kind in (b"XP_ORB_DROP", b"ENEMY_SPAWN", b"PACE_SAMPLE"):
                x, y = (b"death_x",b"death_y") if kind == b"XP_ORB_DROP" else (b"x",b"y")
                if x in raw and y in raw and hypot(float(raw[x])-PLACED_XY[0],float(raw[y])-PLACED_XY[1]) <= 1000:
                    key = {b"XP_ORB_DROP":"ordinary_death_positions_within_1000_cm",
                           b"ENEMY_SPAWN":"ordinary_spawns_within_1000_cm",
                           b"PACE_SAMPLE":"hero_position_samples_within_1000_cm"}[kind]
                    c[key] += 1
    expected = {"placement":"1", "native":"1", "template":"134218426", "owner":"1", "attack_banned":"1"}
    if fixed and (len(settings) != 1 or any(settings[0].get(k) != v for k,v in expected.items())):
        raise ValueError(f"Missing native editor-placed unit identity or attack-state readback: {settings}")
    if not all(c["hero_casts"] and c["hero_damage_events"] and c["picked_xp"] for c in counts.values()):
        raise ValueError("A natural round did not exercise hero spells, damage and collected experience")
    return {"placement_receipts":settings,"rounds":counts}, stamps


def field_steps(folder, stamps):
    clocks = [mark[0] for mark in stamps]
    def field_tick(qpc):
        i = bisect_right(clocks,qpc) - 1
        if not 0 <= i < len(stamps)-1:
            return None
        a, b = stamps[i:i+2]
        if a[2] != "field" or b[2] != "field" or b[0]-a[0] > 2.5 or b[1] < a[1]:
            return None
        return a[1]+(qpc-a[0])*(b[1]-a[1])/(b[0]-a[0])
    with (folder/"performance"/"process.csv").open(encoding="utf-8",newline="") as stream:
        process = [r for r in csv.DictReader(stream) if clocks[0] <= float(r["qpc_s"]) <= clocks[-1]]
    steps = []
    for first, last in zip(process,process[1:]):
        a, b = float(first["qpc_s"]), float(last["qpc_s"])
        lo, hi = field_tick(a), field_tick(b)
        crossed_non_field = any(mark[2] != "field" for mark in stamps[bisect_right(clocks,a):bisect_right(clocks,b)])
        if lo is None or hi is None or hi < lo or b-a > 2.5 or crossed_non_field:
            continue
        steps.append(dict(qpc_start_s=a, qpc_end_s=b, interpolated_tick_start=lo, interpolated_tick_end=hi,
                          private_change_B=int(last["private_B"])-int(first["private_B"]),
                          working_set_change_B=int(last["working_set_B"])-int(first["working_set_B"])))
    nearby = [s for s in steps if s["interpolated_tick_end"] >= STUDY_RANGE[0] and s["interpolated_tick_start"] <= STUDY_RANGE[1]]
    return {"predefined_tick_range":STUDY_RANGE, "nearby_steps":nearby, "eligible_field_steps":len(steps),
            "largest_field_step":max(steps,key=lambda s:s["private_change_B"],default=None),
            "largest_nearby_step":max(nearby,key=lambda s:s["private_change_B"],default=None)}


def region_shapes(folder, eligible, reference_commit_B=None):
    path = folder/"performance"/"camp_regions.jsonl"
    if not path.is_file():
        return {"missing_region_file":True}
    allowed = {r["cycle"] for r in eligible["camps"]}
    data = {r["cycle"]:r["private_allocations"] for r in map(json.loads,path.read_text("utf-8").splitlines())
            if r["status"]=="sampled" and r["cycle"] in allowed}
    if not set(range(4,11)) <= data.keys():
        return {"missing_cycles":sorted(set(range(4,11))-data.keys())}
    def series(key, start, stop):
        return [{"cycle":i, **data[i][key]} for i in range(start,stop+1) if key in data[i]]
    largest = sorted(data[5].keys()-data[4].keys(),key=lambda k:(-data[5][k]["committed_B"],k))
    late = []
    for key in data[7].keys()-data[6].keys():
        history = series(key,7,10)
        commits = [r["committed_B"] for r in history]
        sizes = {r["committed_B"]+r["reserved_uncommitted_B"] for r in history}
        if len(history)==4 and len(sizes)==1 and all(a<b for a,b in zip(commits,commits[1:])):
            late.append({"token":key,"region_capacity_B":sizes.pop(),"series":history})
    late.sort(key=lambda item:-item["series"][-1]["committed_B"])
    result = {"cycle_5_largest_new_bases":[{"token":k,"series":series(k,5,10)} for k in largest[:8]],
              "late_new_constant_capacity_monotonic_commit":late}
    if reference_commit_B is not None:
        result["old_fifth_region_size_B"] = reference_commit_B
        result["matching_full_commit_size_by_camp"] = {
            i: sorted(key for key, v in snapshot.items() if v["committed_B"] == reference_commit_B and not v["reserved_uncommitted_B"])
            for i, snapshot in sorted(data.items())
        }
        result["fifth_matching_full_commit_new_bases"] = [
            key for key in largest if data[5][key]["committed_B"] == reference_commit_B and not data[5][key]["reserved_uncommitted_B"]
        ]
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("source","destination","original","reuse","host"):
        parser.add_argument(name,type=Path)
    opts=parser.parse_args()
    latest=verify_camps(opts.source)
    previous=tuple(read(p) for p in (opts.original,opts.reuse,opts.host))
    folders=(opts.original.parent,opts.reuse.parent,opts.host.parent,opts.source)
    comparison=combine((*previous,latest),folders,(*LABELS,FINAL_LABEL))
    evidence={}
    old_fifth_size = None
    for name,folder,report in (("before",opts.host.parent,previous[-1]),("after",opts.source,latest)):
        launch=json.loads((folder/"performance"/"camp_options.json").read_text("utf-8"))
        if (launch["run"]!=report["run"] or not launch["game_camera"] or launch["players"]!=1 or launch["screenshots"]
                or not launch["camp_regions"] or "lua_mifa_comparison_seed@150628" not in launch["lua_options"]):
            raise ValueError("Expected fixed-seed single-client original camera and optional camp regions")
        effective = {s for s in launch["lua_options"] if not s.startswith(("lua_mifa_run@","lua_mifa_meta_profile@"))}
        if name=="before":
            original_options=effective
        elif effective!=original_options:
            raise ValueError("Final game launch options changed across the scene fix")
        combat,stamps=scene_and_combat(folder,name=="after")
        regions=verify_regions(folder,report)
        shapes=region_shapes(folder,regions,old_fifth_size)
        if name=="before" and shapes.get("cycle_5_largest_new_bases"):
            first=shapes["cycle_5_largest_new_bases"][0]["series"][0]
            if first["reserved_uncommitted_B"]==0:
                old_fifth_size=first["committed_B"]
        evidence[name]={"run":report["run"],"launch":launch,"combat":combat,"fifth_field":field_steps(folder,stamps),
                        "region_shapes":shapes,"camp_regions":regions}
    archive(opts.source,opts.destination)
    write_json(opts.destination/"十局复核.json",latest)
    write_json(opts.destination/"四组同条件对照.json",comparison)
    write_json(opts.destination/"预放单位前后复核.json",evidence)
    logs=[next(f.glob("lua_player01_*.log")) for f in (opts.host.parent,opts.source)]
    write_json(opts.destination/"修正前后玩法分叉.json",compare_receipts(*logs))
    rows=comparison["measurements"]
    with (opts.destination/"四组逐局实测.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0]); writer.writeheader(); writer.writerows(rows)
    print(f"{len(rows)} camp rows. Final late trend: {latest['memory_trends']['last_five']['private']}")


if __name__=="__main__":
    main()

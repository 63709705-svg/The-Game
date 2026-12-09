"""Audit the three fixed-population stages against independent native Y3 seat logs."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path

from verify_orb_mod import read
from verify_choices import events, one, require


TIERS = (20, 50, 100)
KINDS = {"EN_001", "EN_005"}


def lifecycle(rows):
    births = events(rows, "MOBLOAD_BIRTH")
    deaths = events(rows, "MOBLOAD_DEATH")
    born = {r["target"]: r for r in births}
    dead = {r["target"]: r for r in deaths}
    require(len(born) == len(births) and len(dead) == len(deaths), "Duplicate birth or death")
    require(len({r["unit"] for r in births}) == len(births), "Duplicate native unit")
    require(set(dead) <= set(born), "Death without a registered birth")
    native_rows = [r for r in events(rows, "UNIT_DIED", team="enemy") if r["target"] in born]
    native = {r["target"]:r for r in native_rows}
    require(len(native) == len(native_rows), "Duplicate native death")
    require(set(native) == set(dead), "Native deaths and measured deaths disagree")
    damage = {(r["target"],r["key"],r["tick"]):r for r in events(rows,"DAMAGE_APPLIED")}
    for actor, death in dead.items():
        n = native[actor]
        require((death["key"],death["source"],death["tick"]) == (n["key"],n["source"],n["tick"]),
                f"Death does not match native attribution for actor {actor}")
        hit = damage.get((actor, n["key"], n["tick"]))
        require(hit and float(hit["before"]) > 0 and float(hit["actual"]) <= 0,
                f"Missing lethal damage for actor {actor}")
        require(born[actor]["kind"] == death["kind"], f"Enemy type changed for {actor}")
    result = []
    live = {}
    for r in rows:
        event = r["event"]
        if event == "MOBLOAD_SAMPLE":
            kinds = Counter(live.values())
            require((len(live), kinds["EN_001"], kinds["EN_005"]) ==
                    (int(r["live"]), int(r["melee"]), int(r["ranged"])),
                    f"Live sample disagrees with birth/death ledger at tick {r['tick']}")
        if event not in ("MOBLOAD_BIRTH","MOBLOAD_DEATH"):
            continue
        require(r["kind"] in KINDS, f"Unknown enemy kind {r['kind']}")
        if event == "MOBLOAD_BIRTH":
            live[r["target"]] = r["kind"]
        else:
            require(live.pop(r["target"], None) == r["kind"], "Death without a living enemy")
        result.append({field:r.get(field,"") for field in
                       ("event","tier","tick","target","unit","kind","x","y","source","key","measured")})
    return result


def inspect(rows, players):
    one(rows, "MOBLOAD_END", owners=players, failures=0)
    last = one(rows, "MOBLOAD_FINISH", tier=TIERS[-1])
    rows = [r for r in rows if r["_index"] <= last["_index"]]
    trace = lifecycle(rows)
    stages = {}
    samples_by_tier = {}
    for tier in TIERS:
        first = one(rows,"MOBLOAD_BEGIN",tier=tier)
        end = one(rows,"MOBLOAD_FINISH",tier=tier)
        stage = [r for r in rows if first["_index"] < r["_index"] < end["_index"]]
        samples = events(stage,"MOBLOAD_SAMPLE",tier=tier)
        require([int(s["step"]) for s in samples] == list(range(20,601,20)), f"Incomplete tier {tier}")
        require(all(int(s["live"]) == int(s["min_live"]) == int(s["max_live"]) == tier and
                    int(s["melee"])+int(s["ranged"]) == tier and min(int(s["melee"]),int(s["ranged"])) > 0
                    for s in samples), f"Wrong sustained population at tier {tier}")
        samples_by_tier[tier] = [{k:s[k] for k in ("tick","step","live","min_before","min_live","max_live","melee","ranged")}
                                 for s in samples]
        born = Counter(r["kind"] for r in trace if int(r["tier"]) == tier and r["event"] == "MOBLOAD_BIRTH")
        dead = Counter(r["kind"] for r in events(stage,"MOBLOAD_DEATH"))
        require(set(born) == KINDS and sum(dead.values()) == int(end["deaths"]) > 0,
                f"Missing spawn or natural death at tier {tier}")
        require(int(end["tick"])-int(first["tick"]) == 600, f"Interrupted combat clock at tier {tier}")
        stats = {"births_by_kind":dict(born), "deaths_in_window_by_kind":dict(dead),
                 "control_ticks":600, "sample_windows":len(samples),
                 "min_before_refill":min(int(s["min_before"]) for s in samples),
                 "after_refill":tier, "melee_at_samples":[min(int(s["melee"]) for s in samples),max(int(s["melee"]) for s in samples)],
                 "ranged_at_samples":[min(int(s["ranged"]) for s in samples),max(int(s["ranged"]) for s in samples)],
                 "spitter_fires":len(events(stage,"SPIT_FIRE")), "damage_events":len(events(stage,"DAMAGE_APPLIED")),
                 "melee_attacks":len(events(stage,"ENEMY_MELEE")), "casts":len(events(stage,"CAST_COMMITTED"))}
        require(stats["spitter_fires"] == int(end["fires"]) > 0 and stats["melee_attacks"] == int(end["melees"]) > 0
                and stats["casts"] == int(end["casts"]) > 0 and stats["damage_events"] > 0,
                f"Combat evidence mismatch at tier {tier}")
        stages[tier] = stats
    return trace, stages, samples_by_tier


def verify(log_dir, players, output):
    ref = None
    seats = {}
    for path in sorted(log_dir.glob("lua_player*.log")):
        rows = read(path)
        seat = int(rows[0]["client"])
        require(rows[0]["run"] == log_dir.name and seat not in seats, "Wrong run or duplicate seat")
        trace, stages, samples = inspect(rows, players)
        signature = json.dumps(trace,sort_keys=True,separators=(",",":")).encode()
        seats[seat] = {"source":path.name,"lifecycle_sha256":hashlib.sha256(signature).hexdigest(),
                       "file_sha256":hashlib.sha256(path.read_bytes()).hexdigest()}
        if ref is None:
            ref = (trace, stages, samples)
        else:
            require(ref == (trace, stages, samples), f"Seat {seat} disagrees with the first seat")
    require(set(seats) == set(range(1,players+1)), "Expected independent native evidence from each seat")
    trace, stages, samples = ref
    output.mkdir(parents=True,exist_ok=True)
    for name, rows in (("出生死亡序列.csv",trace),("活怪抽样.csv", [dict(tier=tier,**s) for tier in TIERS for s in samples[tier]])):
        with (output/name).open("w",encoding="utf-8-sig",newline="") as f:
            writer = csv.DictWriter(f,fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
    result = {"run":log_dir.name,"players":players,"seats":seats,"stages":stages,
              "lifecycle_events":len(trace),"matched_all_seats":True}
    (output/"刷怪同步复核.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log_dir",type=Path)
    parser.add_argument("players",type=int,choices=(2,4))
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.log_dir,args.players,args.output)["stages"],ensure_ascii=False,indent=2))

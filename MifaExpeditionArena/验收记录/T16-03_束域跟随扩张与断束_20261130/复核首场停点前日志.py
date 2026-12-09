"""Replay the shared prefix of the original blocked-waypoint room from both seats."""
import json
import re
from collections import Counter
from pathlib import Path


def read_seat(path, run):
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if "[MIFA] " not in line:
            continue
        row = dict(re.findall(r"(\w+)=([^\s]+)", line.partition("[MIFA] ")[2]))
        assert row["run"] == run
        if row["event"] in {"BEAMAURA_CASE", "BEAMAURA_STEP", "BEAMAURA_ERROR", "BEAMAURA_SEEK",
                            "CHOICE_OFFER", "CHOICE_APPLIED", "XP_PICKUP", "XP_TEAM", "SEAL_OPEN",
                            "SEAL_END", "BEAM_LOCK", "BEAM_PULSE", "BEAM_END", "AURA_START",
                            "AURA_PULSE", "AURA_END", "DAMAGE_APPLIED", "HIT_RESOLVED"}:
            del row["client"]
            events.append(row)
        if row["event"] == "BEAMAURA_ERROR":
            break
    return events


def verify(room):
    files = sorted(room.glob("lua_player*.log"))
    assert len(files) == 2
    events, other = [read_seat(path, room.name) for path in files]
    assert events == other
    steps = [r for r in events if r["event"] == "BEAMAURA_STEP"]
    pulses = [r for r in events if r["event"] == "AURA_PULSE"]
    damage = [r for r in events if r["event"] == "DAMAGE_APPLIED" and r["spell"] == "SP_001"]
    by_tick = {int(r["tick"]): r for r in steps}
    assert list(by_tick) == list(range(3025, 3148))
    assert events[-1]["event"] == "BEAMAURA_ERROR" and events[-1]["tick"] == "3147"
    assert all(float(r["ref_side_hp"]) == 8000 and r["x"] == r["center_x"] and r["y"] == r["center_y"]
               and float(r["radius"]) == min(180, 60+3*(t-3025)) for t, r in by_tick.items())
    fields = next(r for r in events if r.get("name") == "target_field")
    expected = {(int(p["tick"]), fields[victim]) for p in pulses
                for victim, key in (("old", "old_dist"), ("ahead", "ahead_dist"))
                if float(by_tick[int(p["tick"])][key]) <= float(p["radius"])}
    collateral = [r for r in damage if r.get("tag") == "AU_062"]
    assert {(int(r["tick"]), r["target"]) for r in collateral} == expected and len(collateral) == len(expected)
    assert all(abs(float(r["before"])-float(r["actual"])-36.4) < .035 for r in collateral)
    assert sum(r.get("pass") == "1" for r in events if r["event"] == "BEAMAURA_CASE") == 24
    return {"run": room.name, "seats": 2, "passed_before_stop": 24, "matching_events_to_stop": len(events),
            "first_tick": min(by_tick), "last_tick": max(by_tick), "continuous_positions_and_hp": len(steps),
            "aura_pulses": len(pulses), "beam_damage_receipts": len(damage),
            "bystander_hit_counts": dict(Counter(r["target"] for r in collateral)),
            "end_of_native_evidence": events[-1]}


if __name__ == "__main__":
    base = Path(__file__).resolve().parent
    print(json.dumps(verify(base/"29db09f8aa5c47b586bcdcb82bf8381d"), indent=2, ensure_ascii=False))

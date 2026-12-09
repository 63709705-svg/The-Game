"""Reconcile native ordinary-enemy reuse, damage, drops, retirement and camp cleanup."""
import argparse
import json
from pathlib import Path
from verify_camp_memory import verify_ordinary_lifetimes
from verify_choices import events, one, read_native, require
from verify_soak30 import read_csv


def verify(folder):
    log, = folder.glob("lua_player01_*.log")
    rows = read_native(log)
    done = one(rows, "ENEMYLIFE_END", owners=1, failures=0)
    cases = events(rows, "ENEMYLIFE_CASE", **{"pass": 1})
    require(len(cases) == int(done["cases"]), "Unmatched native case count")
    for name in ("start", "ordinary_unit_reborn", "old_receipts_blocked_and_new_life_moves",
                 "foreign_kv_rejected", "foreign_move_lock_cleared", "pending_bolt_prevents_reuse",
                 "old_bolt_only_charged_once", "return", "camp_clean"):
        require(sum(c["name"] == name for c in cases) == 1, f"Missing case {name}")
    require([int(c["xp"]) for c in cases if c["name"] == "one_death_and_drop"] == [4, 8, 12, 18],
            "Four independent native deaths did not award the expected XP")
    one(rows, "ENEMY_LIFETIME_FALLBACK", reason="kv")
    clears = verify_ordinary_lifetimes(rows)
    require(clears and sum(c["reused"] for c in clears) >= 1 and all(c["round"] == 1 for c in clears),
            "No real reuse and cleanup in first expedition")
    profile = json.loads((folder / "performance" / "target.json").read_text(encoding="utf-8"))
    cleanup = json.loads((folder / "cleanup.json").read_text(encoding="utf-8"))
    samples = read_csv(folder / "performance" / "process.csv")
    require(done["run"] == profile["run"] == cleanup["run"] and profile["pid"] == cleanup["pid"] and
            profile["creation_filetime"] > 0 and profile["image"].lower() == "game_x64h.exe" and
            {int(s["pid"]) for s in samples} == {profile["pid"]} and cleanup["remaining"] == 0 and
            cleanup["verified_after_supervisor_cleanup"], "Process identity or exit evidence does not match")
    return {"run": done["run"], "pid": profile["pid"], "cases": [c["name"] for c in cases],
            "source_actor_ids": [int(c["actor"]) for c in cases if c["name"] == "one_death_and_drop"],
            "fallbacks": [r["reason"] for r in events(rows, "ENEMY_LIFETIME_FALLBACK")],
            "native_cleanup": clears, "exit": cleanup}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.folder)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))

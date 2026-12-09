"""Count observed pickup opportunities on the recorded 1 Hz positions in four old native runs."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path


def main():
    here = Path(__file__).resolve().parent
    archive = here.parents[1]
    source = archive / "怪潮与灵屑体验对标_20261128/T15后期怪潮长测/02_自然结算与完整回收/lua_player01_test_account1.log"
    rounds = defaultdict(lambda: {"drops": {}, "pickups": set(), "samples": []})
    for line in source.read_text(encoding="utf-8-sig").splitlines():
        if "[MIFA]" not in line:
            continue
        header, _, detail = line.split("[MIFA]", 1)[1].partition(" event=")
        event, _, detail = detail.partition(" ")
        if event not in {"BOSS_FIELD_CLEARED", "PACE_SAMPLE", "XP_ORB_DROP", "XP_PICKUP"}:
            continue
        row = dict(token.split("=", 1) for token in (header + " " + detail).split() if "=" in token)
        r = rounds[int(row["round"])]
        if "boss_tick" in r:
            continue
        tick = int(row["tick"])
        if event == "XP_ORB_DROP":
            r["drops"][row["id"]] = (tick, float(row["x"]), float(row["y"]))
        elif event == "XP_PICKUP":
            r["pickups"].add(row["id"])
        elif event == "PACE_SAMPLE" and row["alive"] == "1":
            r["samples"].append((tick, float(row["x"]), float(row["y"])))
        elif event == "BOSS_FIELD_CLEARED":
            r["boss_tick"] = tick
            r["cleared"] = int(row["orbs"])

    radii = (160, 200, 240, 280, 320)
    result = []
    for round_no, r in sorted(rounds.items()):
        if "boss_tick" not in r:
            continue
        missing = r["drops"].keys() - r["pickups"]
        assert len(missing) == r["cleared"], "Field-end receipts do not balance"
        nearest2 = []
        for key in missing:
            dropped, ox, oy = r["drops"][key]
            nearest2.append(min(((x - ox)**2 + (y - oy)**2 for t, x, y in r["samples"]
                                 if dropped < t < r["boss_tick"]), default=float("inf")))
        result.append(dict(round=round_no, boss_tick=r["boss_tick"], drops=len(r["drops"]),
                           picked=len(r["pickups"]), uncollected=len(missing),
                           radius_reaches={str(n): sum(d <= n*n for d in nearest2) for n in radii}))
    summary = dict(source=str(source.relative_to(archive)), sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                   rounds=result, radius_reaches={str(n): sum(r["radius_reaches"][str(n)] for r in result)
                                                  for n in radii})
    (here / "旧局实测路线拾取机会.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    main()

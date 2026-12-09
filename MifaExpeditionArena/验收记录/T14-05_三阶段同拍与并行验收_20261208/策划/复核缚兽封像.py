"""Recheck OB_009 against the two archived native seats and current release logic."""
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
RUN = "129ced41a50746cbb926459716ffd525"
ARCHIVE = PROJECT / "验收记录" / "专属属性_封像放怪_重抽_20261206" / "封像" / RUN
sys.path.insert(0, str(PROJECT / "playtest_assets"))
from verify_piercing import read_native_rows
from verify_sealrelease import verify


def inspect_seat(log):
    rows = read_native_rows(log, RUN)
    def select(event, **fields):
        return [r for r in rows if r["event"] == event and all(r.get(k) == str(v) for k,v in fields.items())]
    def one(event, **fields):
        (entry,) = select(event, **fields)
        return entry
    result = []
    for slot in range(1, 4):
        origin = one("SEAL_SPAWN", object="OB_009", slot=slot)
        seal = origin["actor"]
        damage = select("DAMAGE_APPLIED", relation="objective", target=seal)
        assert [(float(r["before"]),float(r["actual"])) for r in damage] == [(30,20),(20,10),(10,0)]
        broken = one("SEAL_BREAK", slot=slot, actor=seal, left=3-slot)
        mob = one("SEAL_RELEASE", seal=seal, slot=slot, kind="EN_001")
        assert rows.index(damage[-1]) < rows.index(broken) < rows.index(mob)
        assert len(select("SEAL_BREAK", actor=mob["target"])) == 0
        # The archived Y3 fixture places the two casters 84 cm on opposite sides of the prop.
        sx, sy = int(origin["x"]), int(origin["y"])
        mx, my = int(mob["x"]), int(mob["y"])
        distances = [math.hypot(mx-x,my-sy) for x in (sx-84,sx+84)]
        assert min(distances) >= 130
        result.append({"像":seal, "打击拍":[int(r["tick"]) for r in damage], "三次实扣后生命":[20,10,0],
                       "破像后剩余":int(broken["left"]), "释放怪":mob["target"], "出生位置":[mx,my],
                       "距两名施法者摆位厘米":[round(d,2) for d in distances]})
    return result


if __name__ == "__main__":
    summary = verify(ARCHIVE, 2)
    logs = sorted(ARCHIVE.glob("lua_player*.log"))
    seats = [inspect_seat(log) for log in logs]
    assert seats[0] == seats[1]
    runner = PROJECT / "验收记录" / "T16-02_贯烛矢穿透与构筑_20261130" / "离线复跑" / "run_lua54.py"
    result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(runner), str(PROJECT),
                             "test_seal_release_offline", sys.argv[1]], capture_output=True, check=True)
    summary.update({"原生受击与放怪":seats[0], "原件SHA256":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in logs},
                    "当前版封锁退避与重开回归":result.stdout.decode("utf8").splitlines()})
    (HERE / "缚兽封像复核.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2)+"\n",encoding="utf8")
    print("座数",len(seats[0]), "实收经验",summary["team_xp"], "双席最近安全距离", [min(r["距两名施法者摆位厘米"]) for r in seats[0]])

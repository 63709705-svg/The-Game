"""Verify original two-seat Y3 seal, ordinary enemy, pickup and event reward receipts."""
from pathlib import Path

from verify_piercing import read_native_rows, require


def inspect(path, run):
    rows = read_native_rows(path, run)

    def select(event, **match):
        return [r for r in rows if r["event"] == event and
                all(r.get(k) == str(v) for k, v in match.items())]

    def one(event, **match):
        found = select(event, **match)
        require(len(found) == 1, f"{path.name}: expected one {event} {match}, found {len(found)}")
        return found[0]

    end = one("SEALRELEASE_END", owners=2, failures=0)
    require(not select("SEALRELEASE_ERROR"), "Native fixture failed")
    cases = select("SEALRELEASE_CASE")
    require(len(cases) == int(end["cases"]) and all(c["pass"] == "1" for c in cases), "Missing cases")
    session = one("READY", players=2, roster="1,2")["session"]
    one("SEAL_OPEN", start=3000, deadline=4800, tick=3000)
    finish = one("SEAL_END", outcome="success", left=0)
    releases = select("SEAL_RELEASE")
    require(len(releases) == len(select("SEAL_BREAK")) == 3 and len({r["target"] for r in releases}) == 3,
            "Expected three distinct seals and released enemies")
    evidence = []
    for slot in range(1, 4):
        seal = one("SEAL_SPAWN", slot=slot)
        actor = seal["actor"]
        receipt = one("SEAL_BREAK", slot=slot, actor=actor, left=3-slot)
        beast = one("SEAL_RELEASE", slot=slot, seal=actor, ordinal=1, kind="EN_001")
        target = beast["target"]
        created = one("ENEMY_CREATED", target=target, kind="EN_001")
        require(float(created["hp"]) == 30 and actor != target, "Wrong released enemy")
        require(not select("UNIT_DIED", target=actor) and not select("XP_ORB_DROP", source=actor),
                "Seal generated ordinary enemy credit")
        require(rows.index(receipt) < rows.index(beast) and
                (int(beast["x"])-int(seal["x"]))**2+(int(beast["y"])-int(seal["y"]))**2 <= 481**2,
                "Release must follow the break at a nearby site")
        one("SEALRELEASE_CASE", name=f"released_{slot}", seal=actor, target=target)
        one("UNIT_DIED", target=target, team="enemy", deaths=1)
        orb = one("XP_ORB_DROP", source=target, kind="EN_001", amount=4)
        one("XP_PICKUP", id=orb["id"], amount=4)
        one("XP_TEAM", id=orb["id"], base=4, gained=4, total=4*slot)
        evidence.append(dict(slot=slot, seal=actor, enemy=target, position=[int(beast["x"]), int(beast["y"])],
                             orb=orb["id"], xp=4))
    race = one("SEALRELEASE_CASE", name="contested_once")
    winner = one("CAST_COMMITTED", key=race["first"], source=2, target=race["seal"])
    one("CAST_COMMITTED", key=race["second"], source=1, target=race["seal"], tick=winner["tick"])
    one("SHOT_CANCEL", key=race["second"], reason="target_dead")
    require(not select("DAMAGE_APPLIED", key=race["second"]), "Duplicate player damage after destruction")
    awards = select("SEAL_REWARD_QUEUED", tick=finish["tick"])
    require(len(awards) == 2 and {r["player"] for r in awards} == {"1","2"} and
            len({r["reward"] for r in awards}) == 2, "Wrong event awards")
    for award in awards:
        one("CHOICE_APPLIED", reward=award["reward"], player=award["player"], origin="ui")
    one("SEALRELEASE_CASE", name="totals")
    return int(end["client"]), dict(session=session, seals=evidence, event_rewards=len(awards), team_xp=12)


def verify(folder, seats):
    folder = Path(folder)
    logs = sorted(folder.glob("lua_player*.log"))
    require(seats == len(logs) == 2, "Expected two native logs")
    clients = [inspect(path, folder.name) for path in logs]
    require({client for client, _ in clients} == {1,2} and clients[0][1] == clients[1][1],
            "Two native clients disagree")
    return dict(run=folder.name, seats=seats, **clients[0][1])

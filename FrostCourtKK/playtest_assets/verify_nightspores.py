"""Reconcile the two native nightspore logs from initial camp through a fourth expedition."""
from pathlib import Path

from verify_piercing import read_native_rows, require


def nearest(contest):
    # Squared distances use 17 significant digits so the comparison round-trips Lua's numbers.
    return 1 if float(contest["d1sq"]) <= float(contest["d2sq"]) else 2


def inspect(path, run):
    rows = read_native_rows(path, run)

    def select(event, **fields):
        return [row for row in rows if row["event"] == event and
                all(row.get(key) == str(value) for key, value in fields.items())]

    def one(event, **fields):
        matches = select(event, **fields)
        require(len(matches) == 1, f"{path.name}: expected one {event} {fields}, got {len(matches)}")
        return matches[0]

    def check_awards(round_number, tick):
        grants = select("SPORE_REWARD_QUEUED", round=round_number, tick=tick)
        ids = [grant["reward"] for grant in grants]
        require(len(grants) == len(set(ids)) == 2 and {g["player"] for g in grants} == {"1", "2"},
                "Expected one distinct award for each seat")
        for grant in grants:
            one("CHOICE_APPLIED", round=round_number, origin="ui", player=grant["player"], reward=grant["reward"])
        return ids

    end = one("NIGHTSPORES_END", owners=2, failures=0)
    checks = select("NIGHTSPORES_CASE")
    require(len(checks) == int(end["cases"]) and all(r["pass"] == "1" for r in checks), "Scenario assertions")
    ready = [one("READY", round=n, players=2, roster="1,2") for n in range(1, 5)]
    room = ready[0]["session"]
    require(all(row["session"] == room for row in ready), "Rounds must belong to the same room")
    require(not select("SPORE_FIXTURE_REVISIT", round=1), "Natural first opening was skipped")
    clock = [int(r["tick"]) for r in select("SPORE_NATURAL_CLOCK", round=1)]
    require(clock == [1000, 2000, 3000, 4000, 5000], "Missing natural clock samples")

    for round_number in range(1, 5):
        one("SPORE_OPEN", round=round_number, tick=6000, total=8, participants=2, deadline=7800)
        spawns = select("SPORE_SPAWN", round=round_number)
        require(sorted(int(r["slot"]) for r in spawns) == list(range(1, 9)), "Target slot IDs")
    for round_number in (1, 4):
        pickups = select("SPORE_PICKUP", round=round_number)
        require([int(r["collected"]) for r in pickups] == list(range(1, 9)) and
                len({r["slot"] for r in pickups}) == 8, "Eight distinct pickups")

    last = one("SPORE_PICKUP", round=1, collected=8)
    armed = one("NIGHTSPORES_CASE", round=1, name="both_armed")
    race = one("SPORE_CONTEST", round=1, tick=last["tick"], slot=last["slot"], live1=1, live2=1)
    distances = [float(race["p1"]), float(race["p2"])]
    require(max(distances) <= 80 and int(last["tick"]) == int(armed["tick"]) + 1, "Both seats in radius at collection")
    require(int(last["player"]) == nearest(race), "Nearest seat or exact-tie order")
    one("SPORE_END", round=1, outcome="success", tick=last["tick"], collected=8)
    awards = check_awards(1, last["tick"])

    one("SPORE_END", round=2, outcome="timeout", tick=7800, collected=1)
    abandoned = one("SPORE_END", round=3, outcome="round_ended", collected=0)
    edge = one("SPORE_CONTEST", round=4, tick=7800, live1=1, live2=1)
    require(0 < float(edge["p1"]) < float(edge["p2"]) <= 80 and nearest(edge) == 1, "Deadline pickup distances")
    one("SPORE_PICKUP", round=4, tick=7800, collected=8, slot=edge["slot"], player=nearest(edge))
    one("SPORE_END", round=4, tick=7800, collected=8, outcome="success")
    boundary_awards = check_awards(4, 7800)
    require(len(select("SPORE_END")) == 4 and len(select("SPORE_REWARD_QUEUED")) == 4,
            "One outcome per event, no rewards for timeout or early exit")
    for name in ("all_eight_retired", "timeout_retired", "exit_retired", "ghost_cannot_collect",
                 "saved_1", "saved_2", "saved_3", "reopened_empty", "deadline_retired"):
        one("NIGHTSPORES_CASE", name=name, **{"pass": 1})
    seat = end["client"]
    views = {r["stage"]: r for r in select("SPORE_SEAT_HUD", seat=seat)}
    require(set(views) == {"open_map", "last_spore", "success_map", "success_hidden", "timeout_map",
                           "timeout_hidden", "reopened_empty"}, "Local HUD proof missing")
    return {
        "seat": int(seat), "session": room, "cases": len(checks), "ticks": clock,
        "final_slot": int(last["slot"]), "arm_tick": int(armed["tick"]), "pickup_tick": int(last["tick"]),
        "winner": int(last["player"]), "distances_cm": distances, "awards": awards,
        "squared_distances_cm2": [float(race["d1sq"]), float(race["d2sq"])],
        "timeout_tick": 7800, "abandoned": abandoned["outcome"],
        "deadline_distances_cm": [float(edge["p1"]), float(edge["p2"])],
        "deadline_winner": nearest(edge), "deadline_awards": boundary_awards, "hud": views,
    }


def verify(folder):
    folder = Path(folder)
    logs = sorted(folder.glob("lua_player*.log"))
    require(len(logs) == 2, "Two native seat logs required")
    seats = [inspect(log, folder.name) for log in logs]
    require([s["seat"] for s in seats] == [1, 2], "Wrong clients")
    shared = [{key: value for key, value in seat.items() if key not in ("seat", "hud")} for seat in seats]
    require(shared[0] == shared[1], "Native clients disagree")
    return {"run": folder.name, "seats": seats}

"""Verify the two original native logs from the tuned expedition projectile scenario."""
import re
from pathlib import Path
from verify_spell_upgrades import include_native_input_counts, base_choices_for_room

FIELDS = re.compile(r"(\w+)=([^\s]+)")
PICKS = {1: ["UG_008", "SP_006", "UG_008", "SP_006", "SP_011", "SP_011"],
         2: ["UG_008", "SP_006", "UG_008", "SP_003", "SP_003", "SP_007"]}


def require(value, message):
    if not value:
        raise ValueError(message)


def read_native_rows(path, run):
    events = []
    for line in path.read_text("utf-8-sig", errors="replace").splitlines():
        require("stack traceback:" not in line and "[error]" not in line.lower(), f"Native error in {path.name}")
        if "[MIFA] " in line:
            row = dict(FIELDS.findall(line.partition("[MIFA] ")[2]))
            require(row["run"] == run, "Mixed runs")
            events.append(row)
    return events


def read_expansion_rows(path, run):
    return base_choices_for_room(path, run, read_native_rows(path, run), read_native_rows)


def read_client(path, run):
    events = read_expansion_rows(path, run)
    def select(kind, **values):
        return [r for r in events if r["event"] == kind and all(r.get(k) == str(v) for k, v in values.items())]
    endings = select("PIERCING_END")
    require(len(endings) == 1 and endings[0]["failures"] == "0" and endings[0]["owners"] == "2", "Incomplete room")
    events = events[:events.index(endings[0]) + 1]
    require(not select("TRAINING_SAVE_REQUEST") and not select("ACCOUNT_SAVE"), "Unexpected settlement or account access in the field fixture")
    require(len({r["client"] for r in events}) == 1, "Mixed clients")
    client = int(endings[0]["client"])
    ready = select("READY", players=2, roster="1,2")
    require(ready and len({r["session"] for r in ready}) == 1, "Missing matching native session")
    cases = select("PIERCING_CASE", **{"pass": 1})
    expected_cases = {"prepare", "start", "owner_hud_1", "owner_hud_2", "piercing_line_1", "piercing_line_2", "finished"}
    expected_cases.update(f"expansion_level_{n}" for n in range(2, 8))
    require({r["name"] for r in cases} == expected_cases and len(cases) == int(endings[0]["cases"]) == len(expected_cases), "Incomplete cases")
    require(all(r.get("owners") == "2" for r in cases if not r["name"].startswith("piercing_line")), "Missing owner acknowledgement")
    for seat, expected in PICKS.items():
        applied = select("CHOICE_APPLIED", player=seat)
        require([r["option"] for r in applied] == expected and all(r.get("origin") == "ui" for r in applied), "Unexpected choice or owner")
    clicks = select("CHOICE_NATIVE_PROBE", source=client)
    require(len(clicks) == 6 and all(r["button"] == r["resolved"] and r["touch"] == "0" for r in clicks), "Missing rendered native button input")
    require(len(select("XP_PICKUP")) > 0, "Missing real shards")
    casts = select("CAST_COMMITTED", spell="SP_011")
    require(len(casts) == 2 and all(r["source"] == "1" for r in casts), "Unexpected missile or owner")
    for rank, (cast, damage, before) in enumerate(zip(casts, (140, 154), (800, 660)), 1):
        case = next(r for r in cases if r["name"] == f"piercing_line_{rank}")
        key = cast["key"]
        require(cast["level"] == str(rank) and key == case["key"] and abs(float(cast["damage"]) - damage) < .001, "Unexpected launch snapshot")
        ids = [case["near"], case["middle"], case["far"]]
        require(len(set(ids + [case["off"]])) == 4 and abs(float(case["range"]) - 900) < .01, "Wrong layout or range")
        hits = [r for r in select("DAMAGE_APPLIED", cast=cast["cast"], spell="SP_011") if r["key"].startswith(key + ".t")]
        resolved = select("HIT_RESOLVED", cast=cast["cast"], spell="SP_011")
        require([r["target"] for r in hits] == ids == [r["target"] for r in resolved], "Duplicate, missing or out-of-order contact")
        for hit in hits:
            require(hit["key"] == key + ".t" + hit["target"] and hit["source"] == "1" and hit["relation"] == "enemy"
                    and abs(float(hit["before"]) - before) < .02 and abs(float(hit["actual"]) - (before - damage)) < .02,
                    "Wrong target or native HP")
        require(len(select("SHOT_CANCEL", key=key, reason="range")) == 1, "Missing final range release")
    tracked = {"CAST_COMMITTED", "HIT_RESOLVED", "DAMAGE_APPLIED", "SHOT_CANCEL", "SPELL_CONTACT", "PIERCING_CASE",
               "CHOICE_APPLIED", "CHOICE_OFFER", "XP_PICKUP", "XP_TEAM"}
    events = [tuple(sorted((k, v) for k, v in r.items() if k != "client")) for r in events if r["event"] in tracked]
    return client, ready[0]["session"], events, len(cases)


@include_native_input_counts
def verify(folder, seats):
    folder = Path(folder)
    paths = sorted(folder.glob("lua_player*.log"))
    require(seats == len(paths) == 2, "Expected two native client logs")
    result = [read_client(p, folder.name) for p in paths]
    require({r[0] for r in result} == {1, 2} and result[0][1:] == result[1][1:], "Different room, event order, tick or HP between clients")
    return {"run": folder.name, "seats": seats, "cases_per_client": result[0][3], "equal_events_per_client": len(result[0][2]),
            "missiles_per_client": 2, "unique_target_hits_per_client": 6, "level_one_damage": 140, "level_two_damage": 154}

"""Validate continuous four-seat expeditions and compare process memory at equivalent camp points."""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
import re

from natural_party_performance import verify_renderer_exits


TARGET_NS = 1800 * 10**9
FIELD = re.compile(rb"\b(\w+)=([^\s]+)")
EVENT = re.compile(rb" event=(PARTY_SOAK_\w+|NATURAL_CASE|NATURAL_END|NATURAL_INPUT|NATURAL_ACCOUNT|NATURAL_RESULT|NATURAL_MARK|PACE_RUN) ")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def markers(path, room, seat):
    events = defaultdict(list)
    with path.open("rb") as src:
        for line in src:
            match = EVENT.search(line)
            if not match or b"[MIFA] " not in line:
                continue
            r = {k.decode(): v.decode("utf-8", "replace") for k, v in FIELD.findall(line)}
            require(r["run"] == room and r["client"] == seat, f"Wrong producer in {path}")
            events[r["event"]].append(r)
    return events


def unique(items, context):
    require(len(items) == 1, f"{context}: expected one record, found {len(items)}")
    return items[0]


def camp_points(events, process_csv, pid, cycles):
    with process_csv.open(encoding="utf-8-sig", newline="") as src:
        samples = list(csv.DictReader(src))
    require(samples and all(int(r["pid"]) == pid for r in samples), f"Process identity in {process_csv}")
    enter = events["PARTY_SOAK_CAMP_ENTER"]
    leave = events["PARTY_SOAK_CAMP"]
    for stages in (enter, leave):
        require([int(e["cycle"]) for e in stages] == list(range(cycles + 1)), "Camp cycle sequence")
        require(all(e["phase"] == "prepare" for e in stages), "Camp phase")
    result = []
    for a, b in zip(enter, leave):
        start, end = int(a["counter_ns"])/1e9, int(b["counter_ns"])/1e9
        desired = start + 3.0
        require(start < desired < end, f"Camp checkpoint {a['cycle']} duration {end - start:.2f}s")
        inner = [r for r in samples if start <= float(r["qpc_s"]) <= end]
        require(inner, f"No process measurement in camp checkpoint {a['cycle']}")
        best = min(inner, key=lambda r: abs(float(r["qpc_s"]) - desired))
        stamp = float(best["qpc_s"])
        result.append(dict(cycle=int(a["cycle"]), enter_qpc=start, leave_qpc=end, sample_qpc=stamp,
                           sample_after_enter_s=round(stamp-start, 6), samples_inside=len(inner),
                           private_B=int(best["private_B"]), working_set_B=int(best["working_set_B"])))
    return result


def check_seat(room, seat, owner):
    events = markers(room / owner["log"], room.name, seat)
    first = unique(events["PARTY_SOAK_BEGIN"], "start")
    finish = unique(events["PARTY_SOAK_FINISH"], "finish")
    cycles = int(finish["cycles"])
    elapsed = int(finish["elapsed_ns"])/1e9
    wall_s = (int(finish["counter_ns"]) - int(first["counter_ns"]))/1e9
    require(int(first["target_ns"]) == TARGET_NS and elapsed >= 1800 and cycles >= 2,
            f"P{seat} short/incomplete trial: {cycles} cycles, elapsed={elapsed}")
    require(wall_s >= 1799 and abs(wall_s-elapsed) < 30, "Elapsed and QPC start/finish disagree")
    end = unique(events["NATURAL_END"], "native check end")
    checks = events["NATURAL_CASE"]
    require(int(end["cases"]) == len(checks) and checks and int(end["failures"]) == 0 and end["owners"] == "4"
            and all(c["pass"] == "1" for c in checks), f"P{seat} native check failures")
    camps = camp_points(events, room / "performance" / f"P{seat}" / "process.csv", owner["pid"], cycles)
    rounds = []
    balance = 0
    for cycle in range(1, cycles + 1):
        def select(name, n=cycle):
            return [r for r in events[name] if int(r["round"]) == n]
        marks = select("NATURAL_MARK")
        battle = unique([r for r in marks if r["source_event"] == "TRAINING_PHASE" and r["phase"] == "battle"], "battle")
        lock = unique([r for r in marks if r["source_event"] == "TRAINING_LOCK"], "settlement")
        local_result = unique(select("NATURAL_RESULT"), "result")
        account = unique(select("NATURAL_ACCOUNT", cycle + 1), "camp account")
        match = f"{room.name}.r{cycle}"
        require(all(r["match"] == match for r in (battle, lock, local_result, account)), "Wrong match id")
        require(local_result["seat"] == account["seat"] == seat, "Wrong account holder")
        require(all(lock[k] == local_result[k] for k in ("outcome", "reason")), "Settlement differs")
        balance += int(local_result["reward"])
        require(balance == int(account["balance"]) == int(local_result["balance"])
                and account["reward"] == local_result["reward"], "Account reward/readback differs")
        options = select("NATURAL_INPUT")
        require(any(r.get("pool") == "expanded" and r.get("size") == "25" and r.get("account") == "room_memory"
                    for r in options) and any(r.get("movement") == "independent" for r in options),
                "Missing natural expanded-pool inputs")
        require(any(r["speed"] == "1" and r["players"] == "4" for r in select("PACE_RUN")), "Natural pace missing")
        begin_s, lock_s = int(battle["counter_ns"])/1e9, int(lock["counter_ns"])/1e9
        require(camps[cycle-1]["leave_qpc"] <= begin_s < lock_s <= camps[cycle]["enter_qpc"],
                "Round QPCs do not fit between consecutive camps")
        rounds.append(dict(cycle=cycle, match=match, battle_qpc=begin_s, settle_qpc=lock_s,
                           outcome=lock["outcome"], reason=lock["reason"], ticks=int(lock["ticks"]),
                           kills=int(lock["kills"]), level=int(lock["level"]), reward=int(account["reward"]),
                           balance=balance))
    return dict(pid=owner["pid"], process_start_filetime=owner["process_start_filetime"],
                cycles=cycles, elapsed_s=elapsed, wall_qpc_s=wall_s, cases=len(checks), rounds=rounds,
                camps=camps)


def verify(room):
    room = Path(room)
    folder = room / "performance"
    mapping = read(folder / "seat_processes.json")
    verify_renderer_exits(room, folder, mapping)
    seats = {s: check_seat(room, s, o) for s, o in sorted(mapping["seats"].items())}
    keys = ("cycle", "match", "outcome", "reason", "ticks", "kills", "level")
    common = [[r[k] for k in keys] for r in seats["1"]["rounds"]]
    for seat, data in seats.items():
        require([[r[k] for k in keys] for r in data["rounds"]] == common, f"Outcome mismatch P{seat}")
    trace = read(folder / "seat-present.json")
    require(set(trace["pids"]) == {s["pid"] for s in seats.values()} and trace["run"] == room.name,
            "DXGI identity differs")
    result = dict(room=room.name, cycles=len(common), seats=seats, exits=read(folder / "seat_exits.json"),
                  presentation_capture={k: trace[k] for k in ("events_lost", "log_buffers_lost",
                                                            "started_qpc_s", "stopped_qpc_s")})
    path = folder / "party_soak.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("room", type=Path)
    print("Complete expeditions in this process group:", verify(cli.parse_args().room)["cycles"])

"""Read native map logs and associate each local screenshot with its capture call."""
import argparse
import hashlib
import json
import re
import struct
from pathlib import Path


CHECKS = {
    "thorn_1", "thorn_2", "thorn_3", "thorn_4", "bush_disappears",
    "ice_keyboard_press_release", "ice_exit_clears_velocity",
    "spring_inside_player_and_enemy", "spring_one_cm_outside",
    "tongue_dodge_enter", "whirl_dodge_enter", "active_whirl_cleared_on_choice",
    "boss_immune_to_spring", "active_whirl_cleared_on_phase",
    "active_whirl_cleared_on_death", "no_old_frost_or_warnings",
}
KEY_EVENTS = {
    "FROST_TRAMPLE", "FROST_SPRING_FIRE", "FROST_SPRING_HIT", "FROST_SPRING_IMMUNE",
    "INPUT", "FROST_FIXTURE_SEEK", "BROOD_WARN", "BROOD_FIRE", "BROOD_HIT",
    "WHIRL_END", "BOSS_PHASE", "BOSS_DEATH", "FROST_ERROR", "FROST_END",
}
LINE = re.compile(r"\[MIFA\] client=(\d+) round=(\d+) mode=\w+ tick=(\d+) event=(\w+) (.*?) run=([0-9a-f]+)\s*$")


def inspect(folder, captures, seat):
    log, = folder.glob(f"lua_player{seat:02d}_*.log")
    checks, events, images, runs = {}, [], {}, set()
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        match = LINE.search(line)
        if not match:
            continue
        viewer, rnd, tick, event, detail, run = match.groups()
        if int(viewer) != seat:
            raise ValueError(f"Mixed local seats in {log.name}")
        runs.add(run)
        fields = dict(re.findall(r"(\w+)=([^\s]+)", detail))
        if event == "FROST_MECH_CHECK":
            checks[fields["name"]] = {"tick": int(tick), **fields}
        if event in KEY_EVENTS:
            events.append({"round": int(rnd), "tick": int(tick), "event": event, **fields})
        if event == "FROST_MECH_CAPTURE":
            label = fields["label"]
            name = f"frost_{run}_p{seat}_{label}.png"
            if fields["file"] != name or int(fields["viewer"]) != seat:
                raise ValueError(f"Capture owner mismatch in {log.name}")
            path = captures / name
            item = {"tick": int(tick), "file": name, "present": path.is_file()}
            if item["present"]:
                raw = path.read_bytes()
                if raw[:8] != b"\x89PNG\r\n\x1a\n" or b"IEND" not in raw[-12:]:
                    raise ValueError(f"Incomplete PNG {name}")
                item.update(size=list(struct.unpack(">II", raw[16:24])), sha256=hashlib.sha256(raw).hexdigest())
            images[label] = item
    run, = runs
    end = next((event for event in reversed(events) if event["event"] == "FROST_END"), {})
    valid = all(checks.get(key, {}).get("pass") == "1" for key in CHECKS) and end.get("failures") == "0"
    return {"run": run, "log": log.name, "checks": checks, "events": events, "captures": images, "mechanics_pass": valid}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    parser.add_argument("captures", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--players", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    seats = [inspect(args.logs, args.captures, seat) for seat in range(1, args.players + 1)]
    if len({s["run"] for s in seats}) != 1:
        raise ValueError("Expected all seat logs from one room")
    agreed = all(s["checks"] == seats[0]["checks"] for s in seats)
    result = {"players": args.players, "same_native_results": agreed if args.players > 1 else None,
              "mechanics_pass": agreed and all(s["mechanics_pass"] for s in seats), "seats": seats}
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(seats)} native seat log(s) checked. Mechanism pass={result['mechanics_pass']}")

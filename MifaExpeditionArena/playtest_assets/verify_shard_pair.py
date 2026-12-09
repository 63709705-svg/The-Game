"""Reconcile one moving experience shard against two native Y3 client logs and their screenshots."""
import argparse
import hashlib
import json
from math import dist, isfinite
from pathlib import Path
import re

from PIL import Image

from verify_orb_mod import read
from verify_choices import events, one, require


CAPTURES = ("ground", "flight1", "flight2", "arrival")
MAIN = ("ground", "lock", "flight1", "flight2", "arrival")
CASES = {"two_real_owners", "start", "native_seats", "outside_ground", "locked_in_flight",
         "moving_arrival_once", "choice_holds_flight", "both_choose", "resume_one_credit",
         "ghost_tracks_avatar", "reassign_at_current_position", "result_clears_flight",
         "return_to_camp", "new_round_empty"}


def audit_receipts(rows, seat, shard):
    credits = events(rows, "XP_TEAM")
    expected = [(1, 4, 4), (2, 6, 10), (1, 4, 14), (1, 4, 18), (2, 4, 22)]
    require([(int(r["player"]), int(r["gained"]), int(r["total"])) for r in credits] == expected,
            "Unexpected per-shard team ledger")
    ids = [r["id"] for r in credits]
    require(ids[0] == shard and len(set(ids)) == 5 and len(events(rows, "XP_PICKUP")) == 5,
            "Five independent payouts were expected")
    for credit in credits:
        pickup = one(rows, "XP_PICKUP", id=credit["id"], player=credit["player"], amount=credit["gained"])
        require(pickup["_index"] < credit["_index"], "Missing pickup before a credit")

    paused, resumed, relayed, cleaned = [one(rows, "SHARDPAIR_FRAME", stage=s, seat=seat)
                                       for s in ("paused", "resume", "relayed", "cleanup")]
    require(paused["id"] == resumed["id"] == ids[2] and
            credits[1]["_index"] <= paused["_index"] < resumed["_index"] < credits[2]["_index"] and
            paused["total"] == resumed["total"] == "10", "Flight credited during a choice")
    claim_a, claim_b = (one(rows, "XP_ATTRACT", id=ids[4], player=p) for p in (1, 2))
    lost = one(rows, "XP_ATTRACT_LOST", id=ids[4], player=1)
    require(claim_a["_index"] < lost["_index"] < claim_b["_index"] <= relayed["_index"] < credits[4]["_index"]
            and relayed["id"] == ids[4] and relayed["collector"] == "2" and
            dist(coords(lost), coords(claim_b)) <= 0.01, "Orphaned flight did not resume from its current position")
    orphan = cleaned["id"]
    require(orphan not in ids and one(rows, "XP_ATTRACT", id=orphan, player=2)["_index"] < cleaned["_index"]
            and cleaned["visible"] == "0" and cleaned["total"] == "22", "Pending shard survived settlement")
    return [{k: r[k] for k in ("id", "player", "gained", "total")} for r in credits]


def coords(row, prefix=""):
    point = tuple(float(row[prefix + axis]) for axis in ("x", "y"))
    require(all(isfinite(value) for value in point), f"Invalid {prefix}position in {row['event']}")
    return point


def curve_metrics(rows, seat):
    if not events(rows, "SHARDPAIR_FRAME", stage="step1", seat=seat):
        return None  # Older rooms took one trajectory sample every other battle tick.
    stages = ("lock", "step1", "flight1", "step3", "flight2", "step5", "arrival")
    frames = [one(rows, "SHARDPAIR_FRAME", stage=stage, seat=seat) for stage in stages]
    steps, offsets = [], []
    start = coords(frames[0])
    previous = start
    for i, frame in enumerate(frames):
        require(frame["id"] == frames[0]["id"] and int(frame["tick"]) == int(frames[0]["tick"]) + i,
                "Incomplete six-step trajectory")
        x, y = coords(frame)
        target = coords(frame, "target_")
        dx, dy = target[0] - start[0], target[1] - start[1]
        offsets.append(((x - start[0]) * dy - (y - start[1]) * dx) / dist(start, target))
        if i:
            steps.append(dist((x, y), previous))
        previous = x, y
    peak = max(steps)
    require(max(abs(x) for x in offsets) > 15 and abs(offsets[-1]) < .05,
            "Shard must visibly bow away from the direct chord and meet its moving collector")
    require(steps[0] < steps[1] and steps[-1] < steps[-2] and peak > 1.5 * max(steps[0], steps[-1]),
            "Expected a slower departure and arrival than mid-flight")
    return {"step_cm": steps, "offset_from_current_chord_cm": offsets,
            "samples": [{k: row[k] for k in ("tick", "x", "y", "target_x", "target_y", "total")} for row in frames]}


def verify_client(path, photos):
    rows = read(path)
    run, seat = rows[0]["run"], int(rows[0]["client"])
    require(re.fullmatch(r"[0-9a-f]{32}", run) and seat in (1, 2), "Unexpected game or client")
    one(rows, "SHARDPAIR_END", failures=0, owners=2, cases=len(CASES))
    cases = events(rows, "SHARDPAIR_CASE")
    require(len(cases) == len(CASES) and {r["name"] for r in cases} == CASES and
            all(row["pass"] == "1" for row in cases), "Missing or failed native scenario assertion")
    for name in ("two_real_owners", "start", "both_choose", "return_to_camp"):
        one([r for r in cases if r["name"] == name], "SHARDPAIR_CASE", owners=2)
    frames = [one(rows, "SHARDPAIR_FRAME", stage=stage, seat=seat) for stage in MAIN]
    ground, locked, first, second, arrived = frames
    shard = ground["id"]
    require(all(row["id"] == shard for row in frames) and
            all(a["_index"] < b["_index"] for a, b in zip(frames, frames[1:])),
            "Stages refer to different shards or are out of order")
    claim = one(rows, "XP_ATTRACT", id=shard)
    configured = {int(row.get("pickup_radius", 160)) for row in events(rows, "XP_RESET")}
    require(len(configured) == 1, "Pickup radius changed between rounds")
    radius, = configured
    ground_distance = dist(coords(ground), coords(ground, "target_"))
    lock_distance = dist(coords(claim), coords(claim, "target_"))
    # The old fixture left the first shard grounded at exactly 210 cm.
    expected = {160: (210, 150), 240: (241, 210)}
    require(radius in expected, "No reviewed boundary case for this radius")
    expected_ground, expected_lock = expected[radius]
    require(ground["collector"] == "0" and abs(ground_distance - expected_ground) < .01 and
            abs(lock_distance - expected_lock) < .01, "First shard did not exercise the tested distances")
    award = one(rows, "XP_PICKUP", id=shard)
    ledger = one(rows, "XP_TEAM", id=shard)
    require(claim["contenders"] == "1,2" and int(claim["count"]) == 2 and
            claim["player"] == award["player"] == ledger["player"] == "1",
            "Two-seat tie was not retained by P1")
    require(ground["_index"] < claim["_index"] <= locked["_index"] < first["_index"] <
            second["_index"] < award["_index"] < ledger["_index"] <= arrived["_index"],
            "Claim, in-flight frames and team receipt are not in causal order")
    initial = int(ground["total"])
    gain = int(award["amount"])
    require(gain > 0 and all(int(row["total"]) == initial for row in frames[:-1]) and
            int(ledger["gained"]) == gain and int(ledger["total"]) == int(arrived["total"]) == initial + gain,
            "A client credited the shard before arrival or added the wrong amount")
    require(all(int(row["collector"]) == 1 for row in (locked, first, second)),
            "The locked collector changed during flight")
    for row in (ground, first, second):
        require(row["visible"] == "1", "Shard was not visible in a recorded flight stage")
    require(dist(coords(first), coords(second)) > 1 and
            dist(coords(locked, "target_"), coords(second, "target_")) > 1,
            "Shard or collector did not move in world space")
    require(dist(coords(first, "screen_"), coords(second, "screen_")) > 1,
            "Rendered gem did not move on this client's screen")
    require(dist(coords(arrived), coords(arrived, "target_")) <= 2,
            "Arrival did not reach the collector")
    require(arrived["visible"] == "0", "Gem was still drawn after arrival")
    ledger_rows = audit_receipts(rows, seat, shard)
    ghost_claim = one(rows, "XP_ATTRACT", id=ledger_rows[3]["id"], player=1)
    ghost_distance = dist(coords(ghost_claim), coords(ghost_claim, "target_"))
    require(abs(ghost_distance - expected_lock) < .01, "Ghost did not attract from the reviewed distance")
    pictures = {}
    centers = {}
    for stage in CAPTURES:
        f = photos / f"shardpair_{run}_p{seat}_{stage}.png"
        with Image.open(f) as im:
            require(im.format == "PNG" and min(im.size) >= 360, f"Invalid native capture: {f}")
            im.verify()
        row = next(r for r in frames if r["stage"] == stage)
        if row["visible"] == "1":
            with Image.open(f) as im:
                x = round(float(row["screen_x"]) * im.width / float(row["width"]))
                y = round((1 - float(row["screen_y"]) / float(row["height"])) * im.height)
                require(0 <= x < im.width and 0 <= y < im.height, f"Gem projected off-screen in {f.name}")
                # Inspect the rendered mint diamond around the native UI pivot, expressed bottom-up.
                region = im.convert("RGB").crop((x-8, y-8, x+9, y+9))
                matches = sum(abs(r-116) + abs(g-255) + abs(b-236) < 50
                              for r, g, b in list(region.get_flattened_data()))
                require(matches >= 3, f"Rendered gem missing near recorded pivot in {f.name}")
                centers[stage] = {"x": x, "y": y, "gem_pixels": matches}
        pictures[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
    require(len(set(pictures.values())) == len(CAPTURES), "Duplicated stage screenshot")
    states = [{k: row[k] for k in ("stage", "tick", "id", "collector", "x", "y", "target_x", "target_y", "total")}
              for row in frames]
    return {"run": run, "seat": seat, "gain": gain, "states": states, "curve": curve_metrics(rows, seat),
            "ledger": ledger_rows, "cases": [row["name"] for row in cases],
            "pickup_radius_cm": radius, "ground_cm": round(ground_distance, 3), "lock_cm": round(lock_distance, 3),
            "ghost_lock_cm": round(ghost_distance, 3),
            "native_screens": [{k: row[k] for k in ("stage", "visible", "screen_x", "screen_y", "width", "height")} for row in frames],
            "rendered_centers": centers,
            "log": path.name, "log_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "screenshots": pictures}


def verify(folder, photos):
    logs = sorted(folder.glob("lua_player*.log"))
    require(len(logs) == 2, "Expected logs from exactly two clients")
    clients = sorted((verify_client(path, photos) for path in logs), key=lambda client: client["seat"])
    a, b = clients
    require((a["seat"], b["seat"]) == (1, 2) and
            all(a[key] == b[key] for key in ("run", "gain", "states", "ledger", "curve")), "Clients disagree about the shared shard")
    return {"运行编号": a["run"], "实机客户端": 2, "共享经验单次增加量": a["gain"], "双端证据": clients}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--captures", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = verify(args.folder, args.captures or args.folder)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Verified two clients and eight native screenshots: {result['运行编号']}.")
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"FAIL: {exc}\n")

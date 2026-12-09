"""Compare private bytes in the final quiet camp before and after local collection."""
import argparse
import csv
import json
import re
import statistics
from pathlib import Path


STAGES = ("idle", "odd", "even", "lua")
MARKER = re.compile(rb" event=PARTY_CAMP_COLLECT_(BEGIN|RETURN|SETTLED) ")
FIELD = re.compile(rb"\b(\w+)=([^\s]+)")

def supervised_regions(room, owners):
    folder = room/"performance"/"party-soak-camp-regions"
    if not any(folder.glob("P*_final_*.json")):
        return None
    result = {}
    for seat, owner in owners.items():
        stages, previous = {}, {}
        for stage in STAGES:
            src = json.loads((folder/f"P{seat}_final_{stage}.json").read_text(encoding="utf-8"))
            assert (src["pid"],src["process_start_filetime"],src["stage"]) == (owner["pid"],owner["process_start_filetime"],stage)
            groups = {}
            for pages in [src["target_capacity_pages"], *src["additional_capacity_pages"].values()]:
                cid = str(pages["capacity_B"])
                size = pages["page_size_B"]
                masks = {}
                for tag,runs in pages["reservations"].items():
                    bits = 0
                    for first,count in runs:
                        mask = ((1 << count) - 1) << first
                        assert not (bits & mask)
                        bits |= mask
                    masks[tag] = bits
                total = sum(mask.bit_count()*size for mask in masks.values())
                assert total == src["by_reservation_size_B"][cid]["committed_B"]
                row = dict(reservations=len(masks),committed_B=total)
                if cid in previous:
                    old = previous[cid]
                    same = sum((mask & old.get(tag,0)).bit_count()*size for tag,mask in masks.items())
                    row.update(persisting_position_B=same,newly_committed_B=total-same,
                               no_longer_committed_B=sum(mask.bit_count()*size for mask in old.values())-same)
                previous[cid] = masks
                groups[cid] = row
            stages[stage] = dict(start_qpc=src["start_qpc_s"], finish_qpc=src["finish_qpc_s"],
                                 returned_qpc=src["returned_qpc"], action=src["action"], ok=src["ok"],
                                 capacity_groups=groups, private_region_B=src["private_committed_B"])
        result[seat] = stages
    return dict(room=room.name, scope="four supervised process identities, anonymized region metadata", seats=result)


def measure(room, seat, owner):
    events = {}
    with (room / owner["log"]).open("rb") as handle:
        for line in handle:
            match = MARKER.search(line)
            if match is None:
                continue
            fields = {k.decode(): v.decode() for k, v in FIELD.findall(line)}
            assert fields["client"] == seat and fields["run"] == room.name
            key = (fields["stage"], match[1].decode())
            assert key not in events, key
            events[key] = fields
    assert len(events) == 3 * len(STAGES)
    with (room / "performance" / ("P" + seat) / "process.csv").open(encoding="utf-8-sig") as handle:
        process = list(csv.DictReader(handle))
    assert {int(row["pid"]) for row in process} == {owner["pid"]}
    measurements = []
    for stage in STAGES:
        begin, result, end = [events[(stage, name)] for name in ("BEGIN", "RETURN", "SETTLED")]
        a, b, c = [int(item["counter_ns"])/1e9 for item in (begin, result, end)]
        assert a <= b < c and (not measurements or measurements[-1]["settled_qpc"] <= a)
        engine = (stage == "odd" and int(seat)%2 == 1) or (stage == "even" and int(seat)%2 == 0)
        expected = "engine" if engine else ("lua" if stage == "lua" else "idle")
        assert result["action"] == expected
        window = [row for row in process if b + 1.0 <= float(row["qpc_s"]) <= c - 0.5]
        assert len(window) >= 3, (seat, stage, b, c)
        reading = dict(stage=stage, action=expected, ok=result["ok"] == "1", start_qpc=a,
                       return_qpc=b, settled_qpc=c, call_marker_ms=round((b-a)*1000, 4),
                       lua_before_KiB=float(result["before_kib"]), lua_after_KiB=float(result["after_kib"]),
                       samples=len(window), first_sample_qpc=float(window[0]["qpc_s"]),
                       last_sample_qpc=float(window[-1]["qpc_s"]))
        for field in ("private_B", "working_set_B"):
            values = [int(row[field]) for row in window]
            reading[field] = statistics.median(values)
            reading[field+"_min"], reading[field+"_max"] = min(values), max(values)
            if measurements:
                reading[field+"_delta"] = reading[field] - measurements[-1][field]
        measurements.append(reading)
    return measurements


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    manifest = json.loads((args.room/"performance/seat_processes.json").read_text(encoding="utf-8-sig"))
    assert manifest["run"] == args.room.name and set(manifest["seats"]) == {"1", "2", "3", "4"}
    report = {"room": args.room.name, "window": "median from 1 s after RETURN to 0.5 s before SETTLED",
              "seats": {s:measure(args.room, s, owner) for s,owner in manifest["seats"].items()}}
    region_file = args.out.parent/"末营分席回收容量实测.json"
    regions = supervised_regions(args.room, manifest["seats"])
    if regions is not None:
        region_file.write_text(json.dumps(regions,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    elif region_file.exists():
        regions = json.loads(region_file.read_text(encoding="utf-8"))
    report["capacity_scan_available"] = regions is not None
    if regions:
        assert regions["room"] == report["room"] and regions["seats"].keys() == report["seats"].keys()
    for seat, stages in report["seats"].items():
        for step in stages:
            assert step["ok"]
            if regions is None:
                continue
            scan = regions["seats"][seat][step["stage"]]
            assert step["ok"] and scan["ok"] == 1 and scan["action"] == step["action"]
            assert abs(scan["returned_qpc"] - step["return_qpc"]) < .00001
            assert step["return_qpc"] + 1 <= scan["start_qpc"] <= scan["finish_qpc"] < step["settled_qpc"]
            step["capacity_groups"] = scan["capacity_groups"]
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()

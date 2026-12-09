"""Match native warning, reference swatch, game PNG and WGC by local seat and QPC."""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import numpy as np


def fields(line):
    return dict(re.findall(r"(\w+)=([^\s]+)", line))


def between(stamps, event_ns):
    return round((stamps - event_ns / 1e6), 3)


def measure(folder, windows, seat, scanner):
    log, = folder.glob(f"lua_player{seat:02d}_*.log")
    entries = [fields(line) for line in log.read_text(encoding="utf-8-sig").splitlines() if " event=" in line]
    timing, = [row for row in entries if row["event"] == "ART_FAN_TIMING" and row["group"] == "1"]
    locked, geometry, reveal = [int(timing[key]) for key in ("lock_ns", "geometry_ns", "reveal_ns")]
    pngs = {}
    for label in ("danger_mix", "fan1_t2", "fan1_t5", "fan1_t12", "fan2_t3", "wing3_t1"):
        pictures = list(folder.glob(f"*_p{seat}_{label}.png"))
        if not pictures:
            continue
        view = [r for r in entries if r["event"] == "ART_FAN_PIXELS" and r["label"] == label]
        badges = [r for r in entries if r["event"] == "ART_FAN_SEAT" and r["label"] == label]
        counts = scanner.scan(pictures[0], view, badges, seat, None)["strokes"]
        pngs[label] = dict(lines=sum(c["samples"]>0 and c["orange"]>=c["samples"]*.8 for c in counts),
                           orange=[c["orange"] for c in counts], samples=[c["samples"] for c in counts])
    win = windows / f"P{seat}"
    ref = json.loads((win/"窗口首见.json").read_text(encoding="utf-8"))
    assert ref["run"] == timing["run"] and ref["seat"] == seat
    outputs = dict(seat=seat, pngs=pngs, lock_to_geometry_ms=round((geometry-locked)/1e6,3),
                   lock_to_reveal_ms=round((reveal-locked)/1e6,3))
    with np.load(win/"窗口石地原像素.npz") as native:
        times = native["ticks"].astype(np.float64)/1e4
        raw, rows = native["strips"],native["rows"]
        height, width = ref["crop"][3], ref["crop"][2]
        k=int(np.argmin(abs(rows-height*.74)))
        x=round(width*.96)
        patch=raw[:,k,x-3:x+4,:].astype(np.int16)
        def matches(color):
            return (np.max(abs(patch-color),axis=2)<=25).sum(axis=1)>=5
        blue,green=matches([35,70,245]),matches([22,245,160])
        outputs["reference_blue_frames"]=int(blue.sum())
        first_green=np.flatnonzero(green)
        if len(first_green):
            i=int(first_green[0])
            outputs["reference_from_lock_ms"]=between(times[i],locked)
        first=next((i for i,f in enumerate(ref["frames"]) if f["lines"]),None)
        if first is not None:
            outputs.update(first_lines=ref["frames"][first]["lines"],first_rows=ref["frames"][first]["rows"],
                           first_from_lock_ms=between(times[first],locked),
                           first_from_reveal_ms=between(times[first],reveal),
                           first_from_screenshot_ms=ref["frames"][first]["ms"],
                           preceding_gap_ms=round(times[first]-times[first-1],3) if first else None)
            if len(first_green):
                outputs["fan_minus_reference_ms"]=round(times[first]-times[first_green[0]],3)
    return outputs


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("room","windows","out"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--seats",nargs="+",type=int,choices=range(1,5),default=range(1,5))
    args=parser.parse_args()
    old=Path(__file__).resolve().parents[2]/"T14-05_06_四席危险线与策划核对_20261208"/"复核四席危险线.py"
    spec=importlib.util.spec_from_file_location("four_view_scan",old)
    scan=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scan)
    result=[measure(args.room,args.windows,seat,scan) for seat in args.seats]
    args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    for s in result:
        print(s["seat"],s.get("first_lines"),s.get("first_from_lock_ms"),s.get("fan_minus_reference_ms"),s["pngs"].get("danger_mix",{}).get("lines"))

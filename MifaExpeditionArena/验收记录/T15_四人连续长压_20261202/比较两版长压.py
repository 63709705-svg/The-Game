"""Compare visible-menu seat windows, using exact panel modes and ordered local choices."""
from collections import defaultdict
import json
from pathlib import Path
import sys

ASSETS=Path(__file__).resolve().parents[2]/"playtest_assets"
sys.path.insert(0,str(ASSETS))
from summarize_present import percentile


def windows(room,scope):
    for game in room["cycles"]:
        if scope=="local":
            for m in game["local_windows"]:
                if m.get("diagnostic_overlap"):continue
                yield dict(cycle=game["cycle"],batch=m["batch"],tick=m["tick"],seat=m["seat"],mode=m["mode"],
                           cards=tuple(m["cards"]),frames=m["frames"],selectable_s=m["end"]-m["begin"],
                           max_ms=m["max_ms"],edge_max_ms=m["edge_max_ms"])
            continue
        for window in game["windows"]:
            if window.get("diagnostic_overlap"):continue
            for seat,m in sorted(window["seats"].items()):
                yield dict(cycle=game["cycle"], batch=window["batch"], tick=window["tick"],
                           seat=seat,mode=m["mode"],cards=tuple(m["cards"]),frames=m["frames"],
                           selectable_s=window["end"]-window["begin"],
                           max_ms=m["max_ms"],edge_max_ms=m["edge_max_ms"])


def window_stats(rows):
    values=sorted(r["max_ms"] for r in rows if r["max_ms"] is not None)
    n=len(values)
    count=sum(v>150 for v in values)
    return dict(distinct_windows=len({(r["cycle"],r["batch"],r["tick"]) for r in rows}),
                seat_windows=len(rows),seat_windows_with_complete_frames=n,
                seats_over_150_ms=count,percent_of_observed=round(100*count/n,3) if n else None,
                window_max_p95_ms=percentile(values,.95) if n else None,
                window_max_ms=max(values,default=None),
                seats_with_boundary_over_150=sum(r["edge_max_ms"] is not None and r["edge_max_ms"]>150
                                                  for r in rows))


def by_mode(room,scope):
    by_period=defaultdict(lambda:defaultdict(list))
    for r in windows(room,scope):
        for period in ("all","first" if r["cycle"]==1 else "later"):
            by_period[period][r["mode"]].append(r)
    return {p:{mode:dict(**window_stats(rows),complete_frames=room[scope+"_selectable_frame_groups"][p][mode])
               for mode,rows in modes.items()} for p,modes in by_period.items()}


def match_options(before,after):
    pair=[]
    for room in (before,after):
        lookup=defaultdict(list)
        for r in windows(room,"local"):
            period="first" if r["cycle"]==1 else "later"
            lookup[(period,r["seat"],r["mode"],r["cards"])].append(r)
        pair.append(lookup)
    a,b=pair
    joined=[]
    totals=defaultdict(lambda:[[],[],0])
    for key in sorted(a.keys() & b.keys()):
        period,seat,mode,cards=key
        av,bv=a[key],b[key]
        joined.append(dict(period=period,seat=seat,mode=mode,cards=cards,
                           before=av,after=bv))
        bucket=totals[(period,mode)]
        bucket[0].extend(av);bucket[1].extend(bv);bucket[2]+=1
    summary=defaultdict(dict)
    for (p,mode),(av,bv,n) in totals.items():
        summary[p][mode]=dict(unique_seat_mode_ordered_cards=n,before=window_stats(av),after=window_stats(bv))
    return dict(counts=summary,groups=joined)


def main(before,after,out):
    rooms=[json.loads(p.read_text(encoding="utf-8")) for p in (before,after)]
    result=dict(before=rooms[0]["room"],after=rooms[1]["room"],
                by_version={r["room"]:{scope:by_mode(r,scope) for scope in ("local","common")}
                            for r in rooms},matched_local=match_options(*rooms))
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")


if __name__=="__main__":
    import argparse
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("before",type=Path)
    cli.add_argument("after",type=Path)
    cli.add_argument("out",type=Path)
    args=cli.parse_args()
    main(args.before,args.after,args.out)

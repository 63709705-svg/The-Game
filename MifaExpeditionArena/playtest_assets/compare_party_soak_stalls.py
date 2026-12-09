"""Compare all native menus and strictly matched four-seat offers across two completed soaks."""
from collections import Counter,defaultdict
import argparse
import json
from pathlib import Path
from statistics import median


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def summarize(report):
    reserves=[dict(seat=m["seat"],round=m["round"],batch=m["batch"],own_max_ms=m["own_max_ms"],**r)
              for m in report["all_menus"] for r in m["reserves_ge_1MiB_in_own_window"]
              if 8388608<=r["requested_B"]<=8519680]
    return {
        "room":report["run"],"coverage":report["coverage"],
        "by_round": dict(Counter((r["round"] for r in report["all_menus"] if r["common_max_ms"] is not None))),
        "vm_event_receipt_complete":report["vm_complete"],
        "reserves_8_to_8_125MiB_in_own_visible_before_touch":reserves,
        "tags":[{"seat":w["seat"],"round":w["round"],"tick":w["tick"],"batch":w["batch"],
                 "kind":s["trigger"],"same_frame":s["verified_peak_ids"],"tid":t["tid"],
                 "stable":t["status"],"depth":len(t["stack"]),"data":t["texture_clear"]}
                for w in report["windows"] for s in w["samples"] for t in s["capture"].get("threads",[]) if t["texture_clear"]]}


def key(m):
    return m["seat"],m["round"],m["batch"],m["participants"],m["cards"],m["selected"]


def exact(off):
    # Keep complete, owner-visible card windows, including a single-seat event offer.
    result={}
    for m in off["all_menus"]:
        if m["own_max_ms"] is None or not m["selected"] or not m["cards"]:
            continue
        k=key(m)
        if k in result:
            raise ValueError(f"Repeated seat/round/batch/offer key {k}")
        result[k]=m
    return result


def signature_groups(source):
    grouped=defaultdict(list)
    for m in source.values():
        group=(m["seat"],m["batch"].split(".",1)[-1],m["participants"],m["cards"],m["selected"])
        grouped[group].append(m)
    return grouped


def compare(base,changed):
    a,b=exact(base),exact(changed)
    paired=[]
    for k in sorted(a.keys()&b.keys()):
        old,new=a[k],b[k]
        paired.append(dict(seat=old["seat"],round=old["round"],batch=old["batch"],
            participants=old["participants"],cards=old["cards"],selected=old["selected"],tick=[old["tick"],new["tick"]],
            own_peak_ms=[old["own_max_ms"],new["own_max_ms"]],common_peak_ms=[old["common_max_ms"],new["common_max_ms"]],
            whole_menu_peak_including_edges_ms=[old["menu_max_overlapping_ms"],new["menu_max_overlapping_ms"]]))
    scopes={}
    for label,metric,exact_tick in (("owner","own_peak_ms",False),("four_common","common_peak_ms",False),
                                    ("owner_same_tick","own_peak_ms",True),("four_common_same_tick","common_peak_ms",True)):
        records=[p for p in paired if None not in p[metric] and (not exact_tick or p["tick"][0]==p["tick"][1])]
        sides=list(zip(*(p[metric] for p in records))) if records else [[],[]]
        scopes[label]=dict(matched=len(records),sides=[{"median_of_menu_max_ms":median(q) if q else None,
            "max_ms":max(q,default=None),"menus_at_least_150ms":sum(x>=150 for x in q),
            "menus_over_50ms":sum(x>50 for x in q)} for q in sides])
    groups=[signature_groups(source) for source in (a,b)]
    through_rounds=[]
    for group in sorted(groups[0].keys()&groups[1].keys()):
        windows=[[dict(round=m["round"],tick=m["tick"],own_peak_ms=m["own_max_ms"],
                       common_peak_ms=m["common_max_ms"]) for m in g[group]] for g in groups]
        through_rounds.append(dict(seat=group[0],batch_suffix=group[1],participants=group[2],cards=group[3],
                                   selected=group[4],baseline=windows[0],changed=windows[1]))
    return dict(baseline=summarize(base),changed=summarize(changed),match_definition=
        "Same round, seat, batch identifier, participant seats, ordered visible options/icons and submitted option. "
        "Battle tick is additionally held fixed in same_tick cohorts. Separate nonmatched windows are retained in each room report.",
        eligible_by_room=[len(a),len(b)],matched_summary=scopes,matched_by_seat=paired,
        same_offers_across_rounds_unpaired=through_rounds)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("baseline",type=Path)
    ap.add_argument("changed",type=Path)
    ap.add_argument("out",type=Path)
    args=ap.parse_args()
    result=compare(read(args.baseline),read(args.changed))
    args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(result["matched_summary"],indent=2))

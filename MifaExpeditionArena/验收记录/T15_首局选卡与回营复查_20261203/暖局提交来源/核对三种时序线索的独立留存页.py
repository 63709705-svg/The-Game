"""Partition independently identified stable P1 page positions by their exact last event. Ordinary audio rooms only."""
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path


def read(folder,name):
    return json.loads((folder/name).read_bytes())


def partition(room):
    source=read(room,"P1暖局提交来源.json")
    groups=read(room,"弹幕预警与结算留存页.json")
    audio=read(room,"正常开牌与520KiB留存.json")
    periodic=read(room,"周期线程与96KiB新增页.json")
    assert source["full_camp_series_and_loss_free"] and source["run"]==groups["room"]==audio["room"]==periodic["room"]==room.name
    assert source["pid"]==groups["pid"]==audio["pid"]==periodic["pid"]
    clues=defaultdict(set)
    expected=Counter()
    for r in groups["barrage_matched_positions"]:
        name="barrage_warning"
        clues[r["qpc"],r["tid"]].add(name)
        expected[name]+=r["stable_B"]
    for w in audio["windows"]:
        if w["round"] not in (2,3) or len(w["public_audio_calls"])!=1:continue
        for r in w["events"]:
            if not r["selected"]:continue
            name="normal_card_and_opening_audio"
            stable=r["held_at_checkpoints_B"].get("same_position_without_observed_reversal",0)
            if stable:
                clues[r["qpc"],r["tid"]].add(name)
                expected[name]+=stable
    for r in periodic["strict_warm_pages"]:
        name="periodic_worker_96_KiB"
        clues[r["commit_qpc"],periodic["tid"]].add(name)
        expected[name]+=r["bytes"]
    totals=Counter()
    found=Counter()
    phases=defaultdict(Counter)
    page_ids=set()
    for tr in source["transitions"]:
        rnd=tr["camps"][1]
        if rnd not in (2,3):continue
        assert tr["following_camp"]==rnd+1 and tr["source_interval_tail_omissions"]==tr["following_interval_tail_omissions"]==0
        for r in tr["rows"]:
            if r["status"]!="last_observed_commit" or r["following_checkpoint"]!="same_position_without_observed_reversal":continue
            cap=r["capacity_B"]
            identified=clues.get((r["commit_qpc"],r["tid"]),set()) if cap==16580608 else set()
            assert len(identified)<=1
            name=next(iter(identified),"other")
            row_pages={(r["reservation_tag"],page) for first,n in r["pages"] for page in range(first,first+n)}
            assert len(row_pages)*4096==r["bytes"] and not page_ids.intersection(row_pages)
            page_ids.update(row_pages)
            totals[rnd,cap,name]+=r["bytes"]
            if name!="other":found[name]+=r["bytes"]
            phases[rnd,cap,name][r["context"]["phase"]]+=r["bytes"]
    assert expected==found,(expected,found)
    by=Counter()
    for (_rnd,cap,name),size in totals.items():by[cap,name]+=size
    return dict(room=room.name,pid=source["pid"],two_transitions=[[1,2,3],[2,3,4]],page_size=4096,
                unique_page_positions=len(page_ids),identified_B=dict(found),
                by_capacity_and_clue=[dict(capacity_B=k[0],clue=k[1],stable_B=v) for k,v in sorted(by.items())],
                by_round_capacity_clue_phase=[dict(round=k[0],capacity_B=k[1],clue=k[2],stable_B=v,phases=dict(phases[k])) for k,v in sorted(totals.items())])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    args=parser.parse_args()
    result=partition(args.room)
    (args.room/"三种线索与互不重叠的留存页.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print(result["identified_B"],result["by_capacity_and_clue"],result["unique_page_positions"])

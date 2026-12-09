"""Use the first expedition alone to select a P1 thread, then measure normal warm openings."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def analyze(room):
    launch = read(room/"supervised_gameplay_launch.json")
    owners = read(room/"performance/seat_processes.json")
    vm = read(room/"performance/party-soak-vm/receipt.json")
    pages = read(room/"P1暖局提交来源.json")
    assert launch["run"] == owners["run"] == vm["run"] == pages["run"] == room.name
    assert "lua_mifa_party_warm_audio_cross@yes" not in launch["gameplay_options"]
    assert pages["full_camp_series_and_loss_free"] and not vm["errors"]
    assert not any(vm[k] for k in ("events_lost","realtime_buffers_lost","consumer_events_lost"))
    owner = owners["seats"]["1"]
    marks = defaultdict(dict)
    sounds = defaultdict(list)
    audio_calls = []
    with (room/owner["log"]).open("rb") as stream:
        for line in stream:
            if not any(s in line for s in (b" event=NATURAL_CARD_TRACE ",b" event=FEEDBACK_AUDIO ",b" event=PARTY_WARM_CALLS batch=")):
                continue
            f = {k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",line)}
            assert f["run"] == room.name and f["client"] == "1"
            if f["event"] == "PARTY_WARM_CALLS":
                for word in f["spans"].split(";"):
                    kind,a,b = word.split(",")
                    if kind == "audio_play":
                        audio_calls.append((int(a),int(b)))
            elif f["event"] == "NATURAL_CARD_TRACE" and f["action"] in ("rebuild_begin","rebuild_end","request_begin") and "token" in f:
                marks[f["token"]].setdefault(f["action"],int(f["counter_ns"]))
            elif f["event"] == "FEEDBACK_AUDIO" and f["kind"] == "choice_open":
                sounds[f["token"]].append((f["sound"],f["native"],f["path"]))
    events = []
    with (room/"performance/party-soak-vm/vm.csv").open(newline="",encoding="utf-8-sig") as stream:
        for f in csv.DictReader(stream):
            if f["seat"] != "1" or int(f["op"]) != 98 or not int(f["flags"]) & 4096 or int(f["size_B"]) not in (520*1024,524*1024):
                continue
            assert int(f["pid"]) == owner["pid"]
            q = int(f["qpc_ticks"])
            events.append((q*1_000_000_000//vm["frequency_hz"],q,int(f["tid"]),int(f["size_B"])))
    votes = Counter()
    for token, m in marks.items():
        if token.startswith("1/") and "rebuild_begin" in m:
            start = m["rebuild_begin"]
            votes.update(tid for ns,_,tid,_ in events if start <= ns <= start+80_000_000)
    winners = [tid for tid,n in votes.items() if n == max(votes.values())]
    selected = winners[0] if len(winners)==1 else None
    retained = defaultdict(Counter)
    for transition in pages["transitions"]:
        for row in transition["rows"]:
            if row["capacity_B"] == 16580608 and row["status"] == "last_observed_commit":
                retained[row["commit_qpc"],row["tid"]][row["following_checkpoint"]] += row["bytes"]
    final = defaultdict(Counter)
    for row in pages["final_camp_warm_positions"]["positions"]:
        if row["capacity_B"] == 16580608 and row.get("source_qpc"):
            final[row["source_qpc"],row["source_tid"]][row["first_observed_post_camp_action"]] += row["bytes"]
    windows = []
    for token, m in marks.items():
        match = re.fullmatch(r"([234])/r\1\.level(\d+)/r\1\.p1\.q\d+",token)
        if not match:
            continue
        assert sounds[token] == [("134299899","1","2d")]
        start,end,click = (m[key] for key in ("rebuild_begin","rebuild_end","request_begin"))
        assert start <= end <= click
        calls = [c for c in audio_calls if start <= c[0] <= c[1] <= end]
        hits = []
        for ns,q,tid,size in events:
            if start <= ns < click:
                hits.append(dict(qpc=q,tid=tid,selected=tid==selected,extent_B=size,
                                relative_to_card_return_ms=(ns-end)/1e6,
                                relative_to_single_audio_return_ms=(ns-calls[0][1])/1e6 if len(calls)==1 else None,
                                held_at_checkpoints_B=dict(retained[q,tid]),terminal_actions_B=dict(final[q,tid])))
        windows.append(dict(token=token,round=int(match[1]),level=int(match[2]),start_ns=start,card_return_ns=end,
                            click_ns=click,public_audio_calls=calls,events=hits))
    assert windows
    return dict(room=room.name,pid=owner["pid"],cold_votes=dict(votes),unique_cold_tid=selected,windows=windows)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("room",type=Path)
    args=parser.parse_args()
    d=analyze(args.room)
    dst=args.room/"正常开牌与520KiB留存.json"
    dst.write_text(json.dumps(d,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    h=[e for w in d["windows"] for e in w["events"] if e["selected"]]
    sums=Counter()
    for e in h:
        sums.update(e["held_at_checkpoints_B"])
    print("menus",len(d["windows"]),"cold TID",d["unique_cold_tid"],"hits",len(h),"page bytes",sums)

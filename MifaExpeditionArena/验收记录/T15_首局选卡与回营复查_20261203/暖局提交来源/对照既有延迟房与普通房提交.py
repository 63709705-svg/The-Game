"""Test the observed 520/524 KiB signature in original delay studies and four-seat baseline rooms."""
import argparse
from bisect import bisect_right
from collections import Counter,defaultdict
import csv
import json
from pathlib import Path
import re
import runpy


HERE=Path(__file__).resolve().parent
ACCEPT=HERE.parents[1]
OLD=ACCEPT/"T15-06_选卡与回营内存复测_20261129/四席选卡"
SOAK=ACCEPT/"T15_四人连续长压_20261202"
NEW=HERE.parent
STUDIES=dict(audio_timing="0deeee0f991a40e394c7bac816f7188d",audio_exposure="1b0fb8bd383e4f0aaee408ed0cfa1431",
             display_timing="02d33a65fefc4a03876f098128b1214f")
SIZES=(520*1024,524*1024)
def read(path):return json.loads(path.read_text(encoding="utf-8-sig"))


def study(room):
    p=room/"performance"
    own=read(p/"seat_processes.json")["seats"]["1"]
    event_counts=Counter();levels=defaultdict(set)
    with (room/own["log"]).open("rb") as f:
        for line in f:
            if b" event=NATURAL_CHOICE_AUDIO " not in line and b" event=NATURAL_CHOICE_DISPLAY " not in line:continue
            d={k.decode():v.decode() for k,v in re.findall(rb"\b(\w+)=([^\s]+)",line)}
            assert d["client"]=="1" and d["run"]==room.name
            event_counts[d["stage"],d.get("arm","")]+=1
            tok=re.search(r"/r\d+\.level(\d+)/",d.get("token",""))
            if tok:levels[d["stage"],d.get("arm","")].add(int(tok[1]))
    vm=p/"party-soak-vm/vm.csv";present=read(p/"seat-present.json")
    d3d=p/"choice_d3d11/receipt.json"
    return dict(room=room.name,p1=own["pid"],virtual_allocation_csv=vm.is_file(),
        matching_room_runtime_VM=(ACCEPT.parent/"maps/EntryMap/script/.log"/room.name/"performance/party-soak-vm/vm.csv").is_file(),
        archived_etl=[str(s.relative_to(p)) for s in p.rglob("*.etl")],
        dxgi_provider_ids=list(present["providers"]),extra_graphics_receipt=d3d.exists(),
        host_totals=(p/"choice_host_memory.csv").is_file(),p1_events=[
            dict(stage=k[0],arm=k[1],count=v,levels=sorted(levels[k])) for k,v in event_counts.items()])


def ordinary(room):
    p=room/"performance";own=read(p/"seat_processes.json")["seats"]["1"]
    vm=p/"party-soak-vm";hz=read(vm/"receipt.json")["frequency_hz"]
    m=runpy.run_path(str(HERE/"复核P1跨营提交来源.py"))
    boss,menus,_,_=m["marks"](room/own["log"],room.name)
    times=[a for a,b,k,e in menus]
    assert times==sorted(times)
    clock=p/"party_soak.json";phases=read(clock)["seats"]["1"] if clock.exists() else None
    details=defaultdict(list);all_counts=Counter()
    with (vm/"vm.csv").open(encoding="utf-8",newline="") as f:
        for row in csv.DictReader(f):
            if row["seat"]!="1" or int(row["op"])!=98 or not int(row["flags"])&4096:continue
            assert int(row["pid"])==own["pid"]
            size=int(row["size_B"])
            if size not in SIZES:continue
            tid=int(row["tid"]);ns=int(row["qpc_ticks"])*1000000000//hz
            i=bisect_right(times,ns)-1
            local=i>=0 and ns<menus[i][1] and menus[i][3]
            phase=("selection" if local else "outside_P1_selection") if not phases else m["stage"](ns,phases,boss,menus)[0]
            key=menus[i][2] if local else None
            details[tid].append(dict(native_request_KiB=size//1024,phase=phase,choice=key,
                ms_from_open=(ns-menus[i][0])/1e6 if local else None))
            all_counts[phase]+=1
    scores={tid:sum(d["choice"] is not None and 0<=d["ms_from_open"]<=80 for d in rows) for tid,rows in details.items()}
    high=max(scores.values(),default=0)
    candidates=[dict(tid=tid,requests=details[tid]) for tid,num in scores.items() if num==high and num]
    return dict(room=room.name,pid=own["pid"],local_menus=sum(x[3] for x in menus),
        all_P1_520_524_by_phase=all_counts,all_threads=len(details),top_local_first_80ms_count=high,candidates=candidates)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("G",type=Path);args=ap.parse_args()
    normal=dict(A=SOAK/"3b52209b5ba14908a16045a3e3a48679",B=SOAK/"d12f68594c18411ab9b80841ee80a5d7",
        C=SOAK/"5707854b1277437ea52c8f065cac29ec",D=SOAK/"ca6f6eda3cda4d5cb1277dab828a48b4",
        E=NEW/"3b6e1edfd0cb465ca826cc75f6f099bc",F=NEW/"b7a3874119564a9b9ca9fb59c50a5860",G=args.G)
    out=dict(studies={name:study(OLD/v) for name,v in STUDIES.items()},
        ordinary={k:ordinary(v) for k,v in normal.items()})
    (args.G/"旧延迟房取证条件与常规房520KiB请求.json").write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")

"""Count all native heap requests with the two decoded clip sizes, for both real menus in each room."""
import csv
import json
from collections import Counter
from pathlib import Path
import re
import sys

folder=Path(__file__).resolve().parent
project=next(f for f in folder.parents if (f/"playtest_assets/heap_etl_report.py").is_file())
sys.path.insert(0,str(project/"playtest_assets"))
from heap_etl_report import HEAP, read_etl, payload_fields

def read(path):return json.loads(path.read_text(encoding="utf-8-sig"))

def analyze(source,match):
    room=source/match["run"]
    perf=room/"performance"
    meta=read(perf/"solo-heap.json")
    assert room.name==meta["run"]==match["run"] and meta["pid"]==match["pid"]
    with (source/"扩堆同栈请求逐笔申请.csv").open(encoding="utf-8-sig",newline="") as stream:
        old={(int(r["qpc"]),int(r["tid"]),int(r["size_B"])):r for r in csv.DictReader(stream)
             if int(r["size_B"]) in (180224,530432)}
    cues=[]
    for line in next(room.glob("lua_player01_*.log")).open(encoding="utf-8-sig",errors="replace"):
        if " event=FEEDBACK_AUDIO " not in line or " kind=choice_open " not in line:continue
        data=dict(re.findall(r"(\w+)=([^\s]+)",line))
        if int(data["tick"]) not in (8634,8892):continue
        assert data["run"]==room.name and data["sound"]=="134299899" and data["native"]=="1"
        cues.append(dict(tick=int(data["tick"]),reward=data["token"],asset=data["sound"],path=data["path"]))
    assert [p["tick"] for p in cues]==[8634,8892]
    active={}
    found=[]
    counts=Counter()
    def visit(event):
        h=event.header
        if bytes(h.provider)!=HEAP or h.pid!=meta["pid"]:return
        op=h.descriptor_other[3]
        if op not in (33,34,36):return
        data=payload_fields(event,op);counts[op]+=1
        if op in (34,36):
            oldaddr=data[2] if op==34 else data[1]
            if oldaddr and (data[0],oldaddr) in active:
                item=active.pop((data[0],oldaddr))
                item["end_operation"]=op
                item["end_qpc"]=h.qpc
            if op==36:return
        size,addr=(data[1],data[2]) if op==33 else (data[3],data[1])
        if not addr:return
        key=data[0],addr
        if key in active:
            active.pop(key)["end_operation"]="address_reissued"
        if size not in (180224,530432):return
        exact=old.get((h.qpc,h.tid,size))
        item=dict(qpc=h.qpc,tid=h.tid,op=op,size_B=size,verified_same_stack_group=exact["kind"] if exact else None,
                  observed_end_in_original=exact["end_kind"] if exact else None)
        active[key]=item;found.append(item)
    header=read_etl(perf/"solo-heap.etl",visit)
    assert not any(v for k,v in header.items() if "lost" in k)
    for issue in active.values():issue["end_operation"]="not_seen_before_trace_end"
    centers={lvl:val["first_choice_qpc_s"] for lvl,val in match["menus"].items()}
    for issue in found:
        issue["seconds_from_menu_observation"]={k:round(issue["qpc"]/meta["qpc_frequency_hz"]-t,5) for k,t in centers.items()}
    return dict(run=room.name,pid=meta["pid"],target_opcodes=dict(counts),header=header,
                two_native_levelup_cues=cues,issued_sizes=found)

paths=[folder/"单局自然晚潮分配",folder/"同值卡面更新复测",folder/"同值卡面更新复测/成员行与副标题画布专项"]
matches=read(paths[-1]/"三场同拍开牌及等长原生窗口.json")
full=[analyze(home,case) for home,case in zip(paths,matches)]
(folder/"三场晚潮两次开牌与所有完整音样申请.json").write_text(json.dumps(full,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
for row in full:print(row["run"],[(i["size_B"],i["end_operation"],i["seconds_from_menu_observation"]) for i in row["issued_sizes"]])

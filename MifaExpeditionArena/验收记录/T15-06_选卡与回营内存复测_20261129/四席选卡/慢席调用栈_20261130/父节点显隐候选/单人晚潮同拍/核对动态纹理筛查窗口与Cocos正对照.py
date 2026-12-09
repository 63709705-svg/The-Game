"""校准全份 ETL、实际启用窗、两次页扫描之间、两个开牌窗，并以既知 Cocos 栈自检。"""
from collections import Counter, defaultdict
import csv
import ctypes as ct
import json
from pathlib import Path
import runpy
import struct
import sys

HERE = Path(__file__).resolve().parent
base = runpy.run_path(str(HERE / "复查晚潮动态纹理申请与栈.py"))
etw = base["etw"]
load = base["load"]


def measure(room):
    perf = room / "performance"
    meta = load(perf / "solo-heap.json")
    pid, hz = meta["pid"], meta["qpc_frequency_hz"]
    marks = runpy.run_path(str(base["FIX"] / "复算前后两次开牌与同窗申请.py"))["cards"](room)
    edges = {stage: load(perf / f"natural-regions-field_{stage}.json") for stage in ("start","end")}
    windows = {"enabled_before_stop_requested":(round(meta["enabled_qpc_s"]*hz), round(meta["stop_requested_qpc_s"]*hz)),
               "between_actual_VM_scans":(round(edges["start"]["scan_end_qpc_s"]*hz), round(edges["end"]["scan_start_qpc_s"]*hz))}
    for level, m in marks.items():
        center = round(m["first_choice_qpc_s"]*hz)
        windows["level_"+str(level)+"_400ms"] = (center-hz//5,center+hz//5)
    measured = defaultdict(Counter)
    positive = {}
    with (room.parent / "扩堆同栈请求逐笔申请.csv").open(encoding="utf-8-sig",newline="") as f:
        for r in csv.DictReader(f):
            if r["kind"] == "heap_expand_game_stack_2":
                key = (int(r["qpc"]),int(r["tid"]))
                assert key not in positive
                positive[key] = int(r["size_B"])
    game, = [m for m in meta["modules_before"] if m["name"].lower()=="game_x64h.exe" and m in meta["modules_after"]]
    start = etw.number(game["base"])
    signature = tuple(start+r for r in (0xefd779,0xa182a4,0xa17e85,0x6ae7b8,0x4b70d8))
    chosen = {v*524288+o for v in (1,2,4,8,16) for o in (0,23)}
    stacks_verified = set()
    requests_verified = set()
    first, last = None, None
    def scopes(q):
        return ["entire_ETL"]+[name for name,(lo,hi) in windows.items() if lo <= q <= hi]
    def verify(key, values):
        if key not in positive or key in stacks_verified or signature[0] not in values:
            return
        index = values.index(signature[0])
        if values[index:index+len(signature)] == signature:
            stacks_verified.add(key)
    def visit(e):
        nonlocal first, last
        h = e.header
        op, provider = h.descriptor_other[3],bytes(h.provider)
        if provider == etw.STACK and op == 32 and e.length >=16:
            q,owner,t = struct.unpack("<QII",ct.string_at(e.payload,16))
            if owner==pid and (q,t) in positive:
                body = ct.string_at(e.payload+16,e.length-16)
                assert etw.width(e)==8
                verify((q,t),tuple(v for v, in struct.iter_unpack("<Q",body)))
            return
        if provider != etw.HEAP or h.pid!=pid:
            return
        first = h.qpc if first is None else min(h.qpc,first)
        last = h.qpc if last is None else max(h.qpc,last)
        if op not in (33,34):
            return
        key=(h.qpc,h.tid)
        values=etw.payload_fields(e,op)
        size=values[1] if op==33 else values[3]
        for name in scopes(h.qpc):
            measured[name]["op"+str(op)] += 1
            if size in chosen:
                measured[name]["candidate_size_"+str(size)]+=1
        if key in positive and size==positive[key]:
            requests_verified.add(key)
            for ips in etw.attached_stacks(e):
                verify(key,ips)
    header=etw.read_etl(perf/"solo-heap.etl",visit)
    assert header["qpc_frequency_hz"]==hz and not any(v for k,v in header.items() if "lost" in k)
    assert set(positive)==stacks_verified==requests_verified
    positive_counts=defaultdict(Counter)
    for key,size in positive.items():
        for name in scopes(key[0]):
            positive_counts[name]["verified_Cocos_requests"]+=1
            positive_counts[name]["verified_Cocos_bytes"]+=size
    windows["entire_ETL"]=(first,last)
    return dict(run=room.name,pid=pid,qpc_hz=hz,actual_enable_stoprequest_stopcomplete_s=[
                    meta["enabled_qpc_s"],meta["stop_requested_qpc_s"],meta["stop_qpc_s"]],
                first_last_target_heap_event_qpc=[first,last],stop_reason=meta["stop_reason"],ETL_bytes=meta["etl_bytes"],
                Cocos_verified_contiguous_rvas=[hex(v-start) for v in signature],header=header,
                scope=[dict(label=k,inclusive_start_end_qpc=[a,b],duration_s=(b-a)/hz,counts=dict(measured[k]),
                            **positive_counts[k]) for k,(a,b) in windows.items()])

if __name__ == "__main__":
    rooms=[base["ALLOC"]/"单局自然晚潮分配"/"4e4a8365f49a480589e2c4cf7c2348de",
           base["FIX"]/"1d0ffbac454a4b48a978a5e1a23ff558",base["FIX"]/"成员行与副标题画布专项"/"1e4b4cc80e4240a6b0ce29afbc9d1d2e"]
    if len(sys.argv)>1:
        rooms=[Path(p) for p in sys.argv[1:]]
    kernel=ct.WinDLL("kernel32",use_last_error=True)
    kernel.GetCurrentProcess.restype=ct.c_void_p
    kernel.SetPriorityClass.argtypes=(ct.c_void_p,ct.c_uint32)
    assert kernel.SetPriorityClass(kernel.GetCurrentProcess(),0x4000)
    data=[]
    for room in rooms:
        row=measure(room)
        data.append(row)
        print(room.name,[(r["label"],r["verified_Cocos_requests"],r["counts"]) for r in row["scope"]],flush=True)
    name="三场动态纹理复查的窗口与Cocos正对照.json" if len(data)==3 else rooms[0].name+"_窗口与Cocos正对照.json"
    (HERE/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")

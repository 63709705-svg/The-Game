"""在既有自然局 Windows 堆 ETL 中同时独立筛 DynamicTextTexture 的精确返回地址与原生申请大小。"""
from collections import Counter, defaultdict, deque
import ctypes as ct
import hashlib
import json
from pathlib import Path
import runpy
import struct
import sys


HERE = Path(__file__).resolve().parent
PROJECT = next(p for p in HERE.parents if (p / "Playtest.ps1").is_file())
ALLOC = HERE.parents[3] / "回营内存" / "13_已有堆栈与分配来源"
FIX = ALLOC / "同值卡面更新复测"
sys.path.insert(0, str(PROJECT / "playtest_assets"))
import heap_etl_report as etw


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def scan(room):
    perf = room / "performance"
    trace = perf / "solo-heap.etl"
    meta = load(perf / "solo-heap.json")
    target = load(perf / "target.json")
    assert all(meta[k] == target[k] for k in ("run", "pid", "creation_filetime"))
    assert not any(meta[k] for k in ("start_result", "stop_result", "events_lost", "log_buffers_lost"))
    assert 33 in meta["stack_opcodes"] and 34 in meta["stack_opcodes"]
    pid = target["pid"]
    hz = meta["qpc_frequency_hz"]
    modules = [m for m in meta["modules_before"] if m in meta["modules_after"]]
    game, = [m for m in modules if m["name"].lower() == "game_x64h.exe"]
    with Path(game["path"]).open("rb") as stream:
        pe_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    assert pe_hash == "e0ea7374ebf15da0c45bf7572b66b8b60f9c988035ed1a065a2e22b0f920d6ed"
    ret = etw.number(game["base"]) + 0xa14f97
    pattern = struct.pack("<Q", ret)
    sizes = {v * 524288 for v in (1, 2, 4, 8, 16)}
    requested = sizes | {n + 23 for n in sizes}
    targets = set()
    direct = set()
    scan_counts = Counter()
    all_sizes = Counter()
    minimum = {}
    maximum = {}
    captures = defaultdict(set)
    instances = defaultdict(Counter)
    resolve = etw.module_resolver(modules)

    def inspect_stack(key, ips, kind, retain):
        exact = ret in ips
        if exact:
            direct.add(key)
        if retain and key in targets:
            user = tuple(resolve(ip) if not resolve(ip).startswith("unmapped:") else "unmapped"
                         for ip in ips if 0 < ip < 1 << 63)
            if user:
                captures[key].add(user)
                instances[key][kind] += 1
        return exact

    def first(e):
        h = e.header
        kind = bytes(h.provider)
        op = h.descriptor_other[3]
        if kind == etw.HEAP and h.pid == pid:
            scan_counts[f"heap_op_{op}"] += 1
            if op in (33, 34):
                fields = etw.payload_fields(e, op)
                size = fields[1] if op == 33 else fields[3]
                maximum[op] = max(size, maximum.get(op, size))
                minimum[op] = min(size, minimum.get(op, size))
                if size in requested:
                    targets.add((h.qpc, h.tid))
                    all_sizes[size] += 1
            if e.extension_count:
                for ips in etw.attached_stacks(e):
                    scan_counts["inline_stack_target"] += 1
                    inspect_stack((h.qpc, h.tid), ips, "inline", False)
        elif kind == etw.STACK and op == 32 and e.length >= 16:
            qpc, owner, tid = struct.unpack("<QII", ct.string_at(e.payload, 16))
            if owner != pid:
                return
            scan_counts["StackWalk_target"] += 1
            data = ct.string_at(e.payload + 16, e.length - 16)
            if pattern in data:
                assert etw.width(e) == 8
                inspect_stack((qpc, tid), tuple(v for v, in struct.iter_unpack("<Q", data)), "StackWalk", False)

    header = etw.read_etl(trace, first)
    assert header["clock_type"] == 1 and header["qpc_frequency_hz"] == hz
    assert not any(v for k, v in header.items() if "lost" in k)
    targets.update(direct)
    selected_heap_ops = defaultdict(Counter)
    seen = defaultdict(lambda: deque(maxlen=2))
    live = {}
    births = []
    slots = defaultdict(list)
    nonbirth_direct = []
    errors = []
    def close(heap, addr, tick, reason):
        record = live.pop((heap, addr), None)
        if record is not None:
            record.update(end_qpc=tick, ended_by=reason, lifetime_ms=(tick-record["qpc"])*1000/hz)

    def replay(e):
        h = e.header
        kind = bytes(h.provider)
        op = h.descriptor_other[3]
        key = h.qpc, h.tid
        if kind == etw.STACK and op == 32 and e.length >= 16:
            qpc, owner, tid = struct.unpack("<QII", ct.string_at(e.payload, 16))
            if owner == pid and (qpc,tid) in targets:
                w = etw.width(e)
                data = ct.string_at(e.payload + 16, e.length - 16)
                ips = tuple(v for v, in struct.iter_unpack("<Q" if w == 8 else "<I", data))
                inspect_stack((qpc, tid), ips, "StackWalk", True)
            return
        if kind != etw.HEAP or h.pid != pid:
            return
        if key in targets:
            selected_heap_ops[key][op] += 1
            for ips in etw.attached_stacks(e):
                inspect_stack(key, ips, "inline", True)
            if key in direct and op not in (33,34):
                nonbirth_direct.append({"qpc":h.qpc,"tid":h.tid,"opcode":op})
        if op not in etw.FIELDS:
            return
        fields = etw.payload_fields(e,op)
        heap = fields[0]
        prev = seen[h.tid]
        nested = None
        if op == 34 and len(prev) == 2:
            (_,new,old,new_size,_) = fields
            (op1,q1,d1),(op2,_,d2) = prev
            if op1 == 33 and d1 == (heap,new_size,new) and op2 == 36 and d2 == (heap,old):
                nested = (q1,h.tid)
        prev.append((op,h.qpc,fields))
        if op == 35:
            for heap_id, addr in list(live):
                if heap == heap_id:
                    close(heap,addr,h.qpc,"heap_destroy")
            return
        if op == 36:
            close(heap,fields[1],h.qpc,"free")
            return
        if op not in (33,34):
            return
        addr,size=(fields[2],fields[1]) if op==33 else (fields[1],fields[3])
        if nested is not None and (heap,addr) in live and live[heap,addr]["qpc"] == nested[0]:
            if key in targets:
                live[heap,addr].setdefault("nested_outer_realloc_qpc_tid",[]).append(list(key))
                slots[key].append(live[heap,addr])
            return
        if op == 34 and addr:
            close(heap,fields[2],h.qpc,"realloc")
        if key not in targets:
            if addr and (heap,addr) in live:
                errors.append({"qpc":h.qpc,"tid":h.tid,"type":"address reused before observed release"})
                close(heap,addr,h.qpc,"address_reused_without_free")
            return
        record = dict(qpc=h.qpc,tid=h.tid,opcode=op,requested_B=size,returned_nonnull=bool(addr),
                      direct_size_without_header=size in sizes,align16_prefixed_size=(size-23) in sizes,
                      end_qpc=None,ended_by=None,lifetime_ms=None)
        births.append(record)
        slots[key].append(record)
        if addr and (heap,addr) in live:
            errors.append({"qpc":h.qpc,"tid":h.tid,"type":"candidate address reused before observed release"})
            close(heap,addr,h.qpc,"address_reused_without_free")
        if addr:
            live[heap,addr]=record

    assert etw.read_etl(trace,replay) == header
    cards = runpy.run_path(str(FIX / "复算前后两次开牌与同窗申请.py"))["cards"](room)
    catalogue = {}
    for record in births:
        key = (record["qpc"],record["tid"])
        stacks = captures[key]
        record["stackwalk_inline_instances"] = dict(instances[key])
        record["same_PID_TID_QPC_opcounts"] = dict(selected_heap_ops[key])
        record["unambiguous_stack"] = len(stacks) == 1 and sum(selected_heap_ops[key].values()) == 1
        record["contains_validated_dynamic_return"] = key in direct
        record["stack_ids"] = [catalogue.setdefault(s,len(catalogue)+1) for s in sorted(stacks)]
        record["relative_to_choices_ms"] = {str(l):round((record["qpc"]/hz-c["first_choice_qpc_s"])*1000,4) for l,c in cards.items()}
        if record["returned_nonnull"] and record["ended_by"] is None:
            record["ended_by"] = "live_at_ETL_end"
    with trace.open("rb") as stream:
        etl_sha = hashlib.file_digest(stream,"sha256").hexdigest()
    return dict(run=room.name,pid=pid,engine_hash=pe_hash,raw_ETL_sha256=etl_sha,header=header,
                qpc_enabled_stop_s=[meta["enabled_qpc_s"],meta["stop_requested_qpc_s"]],
                menu_native=cards,all_target_heap_count=dict(scan_counts),all_op33_34_size_B_min=minimum,
                all_op33_34_size_B_max=maximum,raw_selected_size_events={str(k):all_sizes[k] for k in sorted(requested)},
                target_RVA="Game_x64h.exe+0xa14f97",all_stacks_with_target_return_distinct_QPC_TID=len(direct),
                return_stack_unattached_to_heap_alloc_or_realloc=sum(not slots[k] for k in direct),
                other_heap_events_with_exact_return=nonbirth_direct,
                instances=sorted(births,key=lambda r:(r["qpc"],r["tid"])),
                stacks=[{"id":i,"frames":list(s)} for s,i in catalogue.items()],lifecycle_warnings=errors)


if __name__ == "__main__":
    rooms = [ALLOC/"单局自然晚潮分配"/"4e4a8365f49a480589e2c4cf7c2348de",
             FIX/"1d0ffbac454a4b48a978a5e1a23ff558",
             FIX/"成员行与副标题画布专项"/"1e4b4cc80e4240a6b0ce29afbc9d1d2e"]
    if len(sys.argv) > 1:
        rooms = [Path(p) for p in sys.argv[1:]]
    # All ETL work is offline. Lower this decoder's priority on the test host.
    kernel=ct.WinDLL("kernel32",use_last_error=True)
    kernel.GetCurrentProcess.restype=ct.c_void_p
    kernel.SetPriorityClass.argtypes=(ct.c_void_p,ct.c_uint32)
    assert kernel.SetPriorityClass(kernel.GetCurrentProcess(),0x4000)
    out = []
    for room in rooms:
        current = scan(room)
        out.append(current)
        print(room.name,current["all_target_heap_count"].get("heap_op_33"),current["all_target_heap_count"].get("heap_op_34"),
              current["all_stacks_with_target_return_distinct_QPC_TID"],current["raw_selected_size_events"],flush=True)
    dest=HERE/("三场晚潮动态纹理申请与栈.json" if len(out)==3 else rooms[0].name+"_动态纹理申请与栈.json")
    dest.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf8")

"""Correlate P1 warm-boss heap stacks, directly requested VA pages and pages observed on returning to camp."""
from collections import Counter,defaultdict
import argparse
import csv
import ctypes as ct
import hashlib
import json
from pathlib import Path
import re
import struct

import heap_etl_report as etw
from party_boss_va import CAPACITY,GRANULARITY,token

PAGE=4096
ENGINE="e0ea7374ebf15da0c45bf7572b66b8b60f9c988035ed1a065a2e22b0f920d6ed"
STAGES=("camp_before_round2","before","after","returned_camp")


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def source(frames,engine):
    if any(x.lower().startswith(("ntunisdkbase.dll+","ntunisdkmpay.dll+")) for x in frames):
        return "NtUniSdk"
    if engine==ENGINE:
        if "Game_x64h.exe+0x710ba4" in frames and "Game_x64h.exe+0x710915" in frames:
            return "MicroSE sample/file"
        if "Game_x64h.exe+0xdc93f9" in frames and "Game_x64h.exe+0xdc986f" in frames:
            return "MicroSE stream worker"
        if any(x in frames for x in ("Game_x64h.exe+0x4b70d8","Game_x64h.exe+0x4b64ad")):
            return "CocosUIHandler render tick"
        if "Game_x64h.exe+0x3f905d0" in frames and "Game_x64h.exe+0x47475a9" in frames:
            return "IntegratedSerializer / boost binary_oarchive"
        if "Game_x64h.exe+0x473aead" in frames and "Game_x64h.exe+0x4737aaf" in frames:
            return "framecore black_box_digest serialization"
        if "Game_x64h.exe+0x71c882" in frames and "Game_x64h.exe+0x71d0af" in frames:
            return "Texture2DResource loader"
        if "Game_x64h.exe+0xa793de" in frames and "Game_x64h.exe+0xa7a14e" in frames:
            return "LZ4 resource decompression"
    return "unclassified"


def extract(etl,meta,game_exe=None):
    pid=meta["pid"]
    mods=[m for m in meta["modules_before"] if m in meta["modules_after"]]
    game,=[m for m in mods if m["name"].lower()=="game_x64h.exe"]
    with Path(game_exe or game["path"]).open("rb") as pe:
        engine=hashlib.file_digest(pe,"sha256").hexdigest()
    resolve=etw.module_resolver(mods)
    def label(ip):
        name=resolve(ip)
        return "unmapped" if name.startswith("unmapped:") else name
    events=defaultdict(list)
    foreign=Counter()
    target_snapshots=0
    def catalog(e):
        nonlocal target_snapshots
        h=e.header
        if bytes(h.provider)!=etw.HEAP:
            return
        op=h.descriptor_other[3]
        if h.pid!=pid:
            # StartHeapTrace's enable/disable rundown is emitted in the controller's context.
            # In this Win64 64-byte SnapShot schema the target PID is explicitly at offset 36.
            if op==38 and e.length==64 and etw.width(e)==8 and ct.c_uint32.from_address(e.payload+36).value==pid:
                target_snapshots+=1
                return
            foreign["other_heap"]+=1
            return
        if op in (37,42):
            _,size,addr=etw.payload_fields(e,op)
            events[h.qpc,h.tid].append(dict(qpc=h.qpc,tid=h.tid,op=op,size_B=size,_address=addr))
    hdr=etw.read_etl(etl,catalog)
    if hdr["qpc_frequency_hz"]!=meta["qpc_frequency_hz"] or hdr["clock_type"]!=1 or any(v for k,v in hdr.items() if "lost" in k):
        raise ValueError("Heap ETL clock or loss check failed")
    coll=Counter()
    stacks=defaultdict(lambda:defaultdict(list))
    def add(k,typ,ips):
        # Retain true raw stack equality in memory before redacting unresolved addresses.
        v=tuple(i for i in ips if 0<i<1<<63)
        if v:
            stacks[k][typ].append(v)
    def stackcheck(e):
        h=e.header
        provider=bytes(h.provider)
        op=h.descriptor_other[3]
        if provider==etw.HEAP and h.pid==pid and op in (33,34,37,42):
            k=(h.qpc,h.tid)
            if k in events:
                coll[k]+=1
                for ips in etw.attached_stacks(e):
                    add(k,"inline",ips)
        elif provider==etw.STACK and op==32 and e.length>=16:
            q,owner,tid=struct.unpack("<QII",ct.string_at(e.payload,16))
            if owner!=pid:
                foreign["other_stack"]+=1
                return
            if (q,tid) in events:
                fmt="<Q" if etw.width(e)==8 else "<I"
                add((q,tid),"stackwalk",(a for a, in struct.iter_unpack(fmt,ct.string_at(e.payload+16,e.length-16))))
    if etw.read_etl(etl,stackcheck)!=hdr or foreign:
        raise ValueError("Heap session was not an isolated single-PID trace: "+repr(dict(foreign)))
    hdr["target_snapshot_rundown_records"]=target_snapshots
    all_rows=[]
    for k,items in sorted(events.items()):
        kinds=stacks[k]
        unique=set(v for seq in kinds.values() for v in seq)
        for e in items:
            exact=coll[k]==1 and len(unique)==1 and all(len(v)==1 for v in kinds.values())
            e["coverage"]="exact" if exact else "missing" if not unique else "ambiguous"
            e["stack"]=[label(ip) for ip in next(iter(unique))] if exact else []
            e["source"]=source(e["stack"],engine)
            all_rows.append(e)
    return hdr,engine,all_rows


def page_sets(snap):
    spans=snap["private_commit_ranges"]
    return {(reg,i) for reg,seg in spans.items() for lo,n in seg for i in range(lo//PAGE,(lo+n)//PAGE)}


def ranges(pages):
    result=defaultdict(list)
    for key,idx in sorted(pages):
        bins=result[key]
        if bins and bins[-1][0]+bins[-1][1]==idx*PAGE:
            bins[-1][1]+=PAGE
        else:
            bins.append([idx*PAGE,PAGE])
    return dict(result)


def mapped_pages(blocks,first,offset,size,last):
    base=blocks.get(first)
    end=blocks.get(last)
    if not (base and end and size>0 and base[0]==end[0]
            and base[1]+offset+size<=CAPACITY and end[1]-base[1]==((offset+size-1)//GRANULARITY)*GRANULARITY):
        return set()
    begin=base[1]+offset
    return {(base[0],i) for i in range(begin//PAGE,(begin+size+PAGE-1)//PAGE)}


def va_chunks(v,off,n,key,known):
    first,last=v["first_block_token"],v["last_block_token"]
    blocks=v["large_commit_block_tokens"].split()
    delta=((off+n-1)//GRANULARITY)*GRANULARITY
    if not blocks:
        base=known.get(first)
        if base is None and last in known:
            base=known[last]-delta
        if base is None or token(key,base)!=first or token(key,base+delta)!=last:
            return {},False
        blocks=[token(key,base+d) for d in range(0,delta+1,GRANULARITY)]
    if blocks[0]!=first or blocks[-1]!=last or len(blocks)!=1+delta//GRANULARITY:
        raise ValueError("Direct VA block signature mismatch")
    return {b:(max(0,off-i*GRANULARITY),min(GRANULARITY,off+n-i*GRANULARITY)) for i,b in enumerate(blocks)},True


def native_log(path,room,lo,hi):
    items=[]
    with path.open("rb") as f:
        for line in f:
            if b" event=NATURAL_MARK " not in line:
                continue
            d={k.decode():v.decode("utf-8","replace") for k,v in re.findall(rb"\b(\w+)=([^\s]+)",line)}
            if d["run"]!=room or d["client"]!="1":
                raise ValueError("Unexpected native marker owner")
            q=int(d["counter_ns"])/1e9
            if lo-.5<=q<=hi+.5:
                items.append(dict(qpc=q,event=d["source_event"],tick=int(d["tick"]),player=d.get("player")))
    return items


def analyze(room,game_exe=None,provisional=False):
    perf=room/"performance"
    meta=read(perf/"solo-heap.json")
    target=read(perf/"party-boss-heap-target.json")
    own=read(perf/"seat_processes.json")["seats"]["1"]
    if not meta.get("modules_after") or not (meta["run"]==target["run"]==room.name and
            meta["pid"]==target["pid"]==own["pid"] and meta["creation_filetime"]==target["creation_filetime"]==own["process_start_filetime"]
            and meta["stack_opcodes"]==[37,42] and meta["status"]=="stopped" and meta["stop_result"]==meta["start_result"]==0
            and meta["events_lost"]==meta["log_buffers_lost"]==0 and meta["guard_exit_code"]==0):
        raise ValueError("Incomplete single-P1 heap receipt")
    snaps={s:read(perf/f"party-boss-pages-{s}.json") for s in STAGES}
    if any(x["pid"]!=meta["pid"] or x["creation_filetime"]!=meta["creation_filetime"] or x["run"]!=room.name or
           x["status"]!="sampled" or x["page_size_B"]!=PAGE or x["allocation_granularity"]!=GRANULARITY for x in snaps.values()):
        raise ValueError("Page snapshot identity or geometry differs")
    if not all(snaps[a]["scan_end_qpc_s"]<snaps[b]["scan_start_qpc_s"] for a,b in zip(STAGES,STAGES[1:])):
        raise ValueError("Page snapshots overlap")
    lo,hi=snaps["before"]["scan_end_qpc_s"],snaps["after"]["scan_start_qpc_s"]
    if not meta["enabled_qpc_s"]<=lo<hi<=meta["stop_requested_qpc_s"]:
        raise ValueError("Native heap window does not cover both page scan boundaries")
    hz=meta["qpc_frequency_hz"]
    key=bytes.fromhex(room.name)
    sets={s:page_sets(x) for s,x in snaps.items()}
    before,after,camp=(sets[s] for s in ("before","after","returned_camp"))
    added=after-before
    retained=added&camp
    blocks={}
    conflicts=set()
    for snap in snaps.values():
        for block,pair in snap["capacity_blocks"].items():
            if block in blocks and blocks[block]!=pair:
                conflicts.add(block)
            blocks[block]=pair
    for block in conflicts:
        del blocks[block]
    header,engine,events=extract(perf/"solo-heap.etl",meta,game_exe)
    known_blocks={}
    for i,r in enumerate(events):
        address=r.pop("_address")
        n=r["size_B"]
        r["id"]=i+1
        r["qpc_s"]=r["qpc"]/hz
        r["in_complete_scan_window"]=lo<=r["qpc_s"]<=hi
        r["payload_offset_in_page_B"]=address%PAGE
        first=(address+PAGE-1)//PAGE*PAGE
        geometry=(address%PAGE in (0,PAGE-64) and n>0 and not n%PAGE)
        r["comparable_geometry"]=geometry
        physical={}
        if geometry:
            for block in range(first//GRANULARITY*GRANULARITY,first+n,GRANULARITY):
                physical[token(key,block)]=(max(0,first-block),min(GRANULARITY,first+n-block))
                known_blocks[token(key,block)]=block
        r["_blocks"]=physical
        r["_pages"]=mapped_pages(blocks,token(key,first//GRANULARITY*GRANULARITY),first%GRANULARITY,n,
            token(key,(first+max(n,1)-1)//GRANULARITY*GRANULARITY)) if geometry else set()
        r["capacity_page_ranges"]=ranges(r["_pages"])
        r["added_at_post_B"]=PAGE*len(r["_pages"]&added)
        r["same_positions_at_camp_B"]=PAGE*len(r["_pages"]&retained)
        r["same_tid_VA_commits_within_50ms"]=[]
    covered=set()
    scan_edges=set()
    attribution=defaultdict(set)
    for r in events:
        if r["op"]==37 and r["in_complete_scan_window"]:
            covered|=r["_pages"]
            attribution[r["source"]]|=r["_pages"]&retained
        elif r["op"]==37 and snaps["before"]["scan_start_qpc_s"]<=r["qpc_s"]<=snaps["after"]["scan_end_qpc_s"]:
            scan_edges|=r["_pages"]
    # A page supported by multiple subsystem stacks remains ambiguous.
    per_page=defaultdict(set)
    for label,pages in attribution.items():
        for page in pages:
            per_page[page].add(label)
    exclusive=Counter(next(iter(labels)) if len(labels)==1 else "multiple sources" for labels in per_page.values())
    direct=[]
    va_covered=set()
    corroborated=set()
    receipt=perf/"party-soak-vm/receipt.json"
    final=receipt.is_file()
    if not final and not provisional:
        raise ValueError("The room's final VA loss receipt is pending")
    vm=read(receipt if final else perf/"party-soak-vm/armed.json")
    if (str(own["pid"]) not in vm["pids"] or vm["run"]!=room.name or vm["frequency_hz"]!=hz
            or (final and (vm["read_status"]!=[0] or any(vm[k] for k in
                    ("events_lost","realtime_buffers_lost","consumer_events_lost","errors"))))):
        raise ValueError("VA receipt incomplete")
    p1_large=[]
    latest_primary=0
    with (perf/"party-soak-vm/vm.csv").open(encoding="utf-8",newline="") as fp:
        for v in csv.DictReader(fp):
            q=int(v["qpc_ticks"])
            if int(v["pid"])==own["pid"]:
                latest_primary=max(latest_primary,q)
            if int(v["pid"])==own["pid"] and lo<=q/hz<=hi and int(v["op"])==98 and int(v["flags"])&0x1000 and int(v["size_B"])>=1048576:
                p1_large.append((q,int(v["tid"]),int(v["flags"]),int(v["size_B"])))
    confirmed=[]
    frees=[]
    with (perf/"party-boss-va.csv").open(encoding="utf-8",newline="") as fp:
        for v in csv.DictReader(fp):
            if int(v["pid"])!=meta["pid"]:
                raise ValueError("Foreign VA range")
            q,n,tid,off=map(int,(v["qpc_ticks"],v["size_B"],v["tid"],v["start_in_block_B"]))
            op,flags=int(v["op"]),int(v["flags"])
            if lo<=q/hz<=hi and op==99 and flags&0x8000:
                frees.append((q,tid,n,v["first_block_token"],off,v["last_block_token"]))
            if not (op==98 and flags&0x1000 and snaps["before"]["scan_start_qpc_s"]<=q/hz<=snaps["after"]["scan_end_qpc_s"]):
                continue
            pages=mapped_pages(blocks,v["first_block_token"],off,n,v["last_block_token"])
            for e in events:
                if e["op"]==37 and e["tid"]==tid and abs(e["qpc"]-q)*1000<=50*hz:
                    same=e["_pages"]&pages
                    if same:
                        e["same_tid_VA_commits_within_50ms"].append(dict(flags=flags,qpc_s=q/hz,
                            dt_from_expand_ms=(q-e["qpc"])*1000/hz,overlap_B=len(same)*PAGE))
                        if e["in_complete_scan_window"] and lo<=q/hz<=hi:
                            corroborated|=same
            if not lo<=q/hz<=hi:
                continue
            va_covered|=pages
            if n<1048576:
                continue
            confirmed.append((q,tid,flags,n))
            chunks,verified=va_chunks(v,off,n,key,known_blocks)
            near=[]
            for e in events:
                if e["op"]!=37:
                    continue
                overlap=0
                for block in chunks.keys()&e["_blocks"].keys():
                    a,b=chunks[block]
                    c,d=e["_blocks"][block]
                    overlap+=max(0,min(b,d)-max(a,c))
                if overlap:
                    near.append(dict(event_id=e["id"],dt_ms=(e["qpc"]-q)/hz*1000,same_tid=e["tid"]==tid,
                                     same_virtual_bytes=overlap,source=e["source"]))
            direct.append(dict(qpc_s=q/hz,qpc_ticks=q,tid=tid,size_B=n,flags=flags,added_at_post_B=PAGE*len(pages&added),
                same_positions_at_camp_B=PAGE*len(pages&retained),capacity_page_ranges=ranges(pages),matching_heap_expand=near,
                _bounds=(v["first_block_token"],off,v["last_block_token"]),full_block_signature=verified,
                within_50ms_same_tid=any(hit["same_tid"] and abs(hit["dt_ms"])<=50 for hit in near)))
    for i,v in enumerate(direct):
        bounds=v.pop("_bounds")
        # A reused VA range can produce identical endpoints. Stop searching on the first subsequent reservation.
        next_use=next((later["qpc_ticks"] for later in direct[i+1:] if later.get("_bounds")==bounds),hi*hz+1)
        release=next(((q,t) for q,t,n,b,off,z in frees if (b,off,z)==bounds and n==v["size_B"] and
                      v["qpc_ticks"]<q<next_use),None)
        v["same_bounds_release"]=dict(after_ms=(release[0]-v["qpc_ticks"])/hz*1000,same_tid=release[1]==v["tid"]) if release else None
    if latest_primary/hz<=hi or Counter(p1_large)!=Counter(confirmed):
        raise ValueError("P1 signed VA ranges do not cover all large commits in the scan interval")
    for e in events:
        del e["_blocks"],e["_pages"]
    return dict(run=room.name,pid=meta["pid"],final_va_receipt_verified=final,
        scope_P1="Windows heap expand/contract stacks; raw PAGE VA filtered to same owner and origin",
        capacity_B=CAPACITY,engine_sha256=engine,heap_header=header,phase_qpc=[lo,hi],real_heap_events=events,large_vm_commits=direct,
        native=native_log(room/own["log"],room.name,lo,hi),added_B=len(added)*PAGE,removed_B=len(before-after)*PAGE,
        added_and_still_observed_at_camp_B=len(retained)*PAGE,added_overlap_with_any_HeapExpand_B=len(added&covered)*PAGE,
        added_without_HeapExpand_B=len(added-covered)*PAGE,added_overlap_with_direct_VA_B=len(added&va_covered)*PAGE,
        added_matching_same_thread_VA_and_HeapExpand_within_50ms_B=len(added&corroborated)*PAGE,
        added_overlap_only_during_page_scans_B=len((added-covered)&scan_edges)*PAGE,
        added_uncovered_including_scan_edges_B=len(added-covered-scan_edges)*PAGE,
        large_va_by_flags={hex(flag):sum(1 for v in direct if v["flags"]==flag) for flag in sorted({v["flags"] for v in direct})},
        camp_surviving_by_HeapExpand_callsite_B={k:n*PAGE for k,n in exclusive.items()},
        surviving_positions_without_HeapExpand_B=len(retained-covered)*PAGE,
        added_page_ranges=ranges(added),same_positions_at_camp=ranges(retained),
        stages={s:dict(scan_start=x["scan_start_qpc_s"],scan_end=x["scan_end_qpc_s"],total_B=len(sets[s])*PAGE) for s,x in snaps.items()},
        interpretation="Page positions sampled before/after/at camp do not prove continuous allocation liveness. "
                       "A direct VA event can overlap a heap event; they are never added together. "
                       "Heap stack coverage does not identify the caller of a direct VA request with no spatially matching 37 event.")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("room",type=Path)
    ap.add_argument("output",type=Path)
    ap.add_argument("--game-exe",type=Path,help="Original matching build, if the installed game's recorded path has moved")
    ap.add_argument("--provisional",action="store_true",help="Permit readback after the target camp while the room-wide VA capture is still running")
    args=ap.parse_args()
    result=analyze(args.room,args.game_exe,args.provisional)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Heap events",len(result["real_heap_events"]),"large VA commits",len(result["large_vm_commits"]),
          "added/covered",result["added_B"],result["added_overlap_with_any_HeapExpand_B"])

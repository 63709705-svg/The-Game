"""Independently census all P1 heap allocations against the registered compress routine's PE unwind range."""
from collections import Counter,defaultdict
from bisect import bisect_right
from pathlib import Path
import ctypes as ct
import hashlib
import json
import runpy
import struct

HERE=Path(__file__).resolve().parent
SUPPORT=runpy.run_path(str(HERE.parent/'核对回营控件尺寸与合成缓冲寿命.py'))
etw=SUPPORT['etw']
read=SUPPORT['read']


def code_range(engine,signature):
    data=engine.read_bytes()
    assert hashlib.sha256(data).hexdigest()==signature['pe_sha256']
    pe=struct.unpack_from('<I',data,60)[0]
    assert data[pe:pe+4]==b'PE\x00\x00'
    opt=pe+24
    nsects=struct.unpack_from('<H',data,pe+6)[0]
    tab=opt+struct.unpack_from('<H',data,pe+20)[0]
    sections=[struct.unpack_from('<IIII',data,tab+i*40+8) for i in range(nsects)]
    p,n=struct.unpack_from('<II',data,opt+112+3*8)
    base,=[raw+p-rva for _,rva,size,raw in sections if rva<=p and p+n<=rva+size]
    starts={int(f['function_start_rva'],16) for f in signature['candidate_frames']
        if any(r['name']=='compress' for r in f['registered_table_names'])}
    spans=[(a,b) for a,b,_ in struct.iter_unpack('<III',data[base:base+n]) if a in starts]
    assert len(spans)==len(starts)==1
    return spans[0]


def census(perf,meta,spans,known):
    rows,hdr=SUPPORT['stream'](perf,meta)
    mods=[m for m in meta['modules_before'] if m in meta['modules_after']]
    game,=[m for m in mods if m['name'].lower()=='game_x64h.exe']
    lower,upper=code_range(Path(game['path']),known)
    lo,hi=game['base']+lower,game['base']+upper
    resolve=etw.module_resolver(mods)
    pid,hz=meta['pid'],meta['qpc_frequency_hz']
    target=defaultdict(list)
    for r in rows:
        if r.op in (33,34,37,42):target[r.q,r.tid].append(r)
    kinds=defaultdict(Counter)
    first={}
    ambiguous=set()
    matched={}
    seen_pid_heads=Counter()
    def include(k,kind,ips):
        if k not in target:return
        stack=tuple(n for n in ips if 0<n<(1<<63))
        if not stack:return
        kinds[k][kind]+=1
        finger=hashlib.blake2s(struct.pack('<'+'Q'*len(stack),*stack),digest_size=16).digest()
        if first.setdefault(k,finger)!=finger:ambiguous.add(k)
        if any(lo<=n-1<hi for n in stack):matched[k]=stack
    def capture(ev):
        h=ev.header
        provider=bytes(h.provider)
        op=h.descriptor_other[3]
        k=h.qpc,h.tid
        if provider==etw.HEAP and h.pid==pid and k in target and op in (33,34,37,42):
            seen_pid_heads[k]+=1
            for ips in etw.attached_stacks(ev):include(k,'inline',ips)
        elif provider==etw.STACK and op==32 and ev.length>=16:
            t,owner,tid=struct.unpack('<QII',ct.string_at(ev.payload,16))
            k=t,tid
            if owner!=pid or k not in target:return
            fmt='<Q' if etw.width(ev)==8 else '<I'
            include(k,'stackwalk',(a for a, in struct.iter_unpack(fmt,ct.string_at(ev.payload+16,ev.length-16))))
    assert etw.read_etl(perf/'solo-heap.etl',capture)==hdr
    def bound(q):
        hits=[s['index'] for s in spans if s['start_q']<q<s['end_q']]
        assert len(hits)<=1
        return hits[0] if hits else 0
    address_ops=defaultdict(list)
    for e in rows:
        if e.op in (33,34,36) and e.addr:address_ops[e.heap,e.addr].append(e.seq)
        if e.op==34 and e.addr and e.prev!=e.addr:address_ops[e.heap,e.prev].append(e.seq)
    coverage=defaultdict(Counter)
    out=[]
    retained_stacks={}
    for key,elements in sorted(target.items()):
        for e in elements:
            if e.op not in (33,37):continue
            label='alloc' if e.op==33 else 'expand'
            index=bound(e.q)
            counts=coverage[index]
            counts[label+'_events']+=1
            if key not in first or key in ambiguous or seen_pid_heads[key]!=1 or max(kinds[key].values())>1:
                counts[label+'_missing_or_ambiguous_stack']+=1
                continue
            counts[label+'_unique_stack']+=1
            if key not in matched:continue
            counts[label+'_unique_compress_stack']+=1
            stack=[frame for pc in matched[key] if (frame:=resolve(pc)).lower().startswith('game_x64h.exe+')]
            stamp=hashlib.sha256('\n'.join(stack).encode()).hexdigest()
            retained_stacks.setdefault(stamp,stack)
            obj=dict(q=e.q,tid=e.tid,op=e.op,bytes=e.size,call_index=index,game_stack_sha256=stamp)
            if e.op==33:
                series=address_ops[e.heap,e.addr]
                i=bisect_right(series,e.seq)
                retire=rows[series[i]] if i<len(series) else None
                if retire and (retire.op==36 or retire.op==34 and retire.prev==e.addr):
                    obj.update(end_q=retire.q,ended_by='HeapFree' if retire.op==36 else 'HeapRealloc',end_tid=retire.tid,
                        lifetime_ms=round((retire.q-e.q)*1000/hz,4),end_call_index=bound(retire.q))
            elif e.op==37:
                req=next((v for v in rows[e.seq+1:] if v.tid==e.tid and v.heap==e.heap and v.op in (33,34) and v.addr),None)
                if req:
                    base=(e.addr+4095)//4096*4096
                    obj.update(first_same_heap_request_q=req.q,first_same_heap_request_B=req.size,
                        first_same_request_overlap_new_pages_B=max(0,min(req.addr+req.size,base+e.size)-max(req.addr,base)))
            out.append(obj)
    return dict(registered_compress_unwind_range_rva=[hex(lower),hex(upper)],same_engine_sha256=known['pe_sha256'],
        all_P1_alloc_expand_by_call={str(i):dict(c) for i,c in coverage.items()},outside_call_key='0',
        all_uniquely_named_compress_alloc_and_expand=out,named_game_stacks_by_hash=retained_stacks)

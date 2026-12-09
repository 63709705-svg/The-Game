"""Attribute P1 allocation families and named compress stacks to the non-overlapping measured broadcast calls."""
from collections import Counter,defaultdict
import ctypes as ct
import hashlib
import json
from pathlib import Path
import re
import runpy
import struct
import sys

HERE=Path(__file__).resolve().parent
BASE=HERE.parent.parent
SUPPORT=runpy.run_path(str(HERE.parent/'核对回营控件尺寸与合成缓冲寿命.py'))
etw=SUPPORT['etw']
read=SUPPORT['read']
BASELINE='945eeafd288c4ea194c3a1e6347ccff3'


def groups_and_stacks(perf,meta):
    events,header=SUPPORT['stream'](perf,meta)
    by_thread=defaultdict(list)
    for event in events:
        if event.op in (33,34,35,36,37):
            by_thread[event.tid].append(event)
    groups=[]
    for tid,series in by_thread.items():
        for idx,outer in enumerate(series):
            if outer.op!=33 or outer.size!=32801:continue
            rows=[]
            for v in series[idx+1:]:
                if v.heap!=outer.heap:continue
                if v.op in (33,34) and v.size>=5000:rows.append(v)
                if v.op==35 or v.op==36 and v.addr==outer.addr:
                    if v.op==36 and [r.size for r in rows]==[5920,65536,65536,65536,65536]:
                        groups.append(dict(tid=tid,start_q=outer.q,end_q=v.q,extent_B=outer.size,
                            requests=[dict(q=r.q,size=r.size,op=r.op) for r in rows]))
                    break
    target={(r['q'],g['tid']) for g in groups for r in g['requests'] if r['size']==65536}
    count=Counter()
    stacks=defaultdict(lambda:defaultdict(list))
    pid=meta['pid']
    def add(k,kind,ips):
        valid=tuple(ip for ip in ips if 0<ip<1<<63)
        if valid:stacks[k][kind].append(valid)
    def capture(ev):
        h=ev.header
        provider=bytes(h.provider)
        op=h.descriptor_other[3]
        k=(h.qpc,h.tid)
        if provider==etw.HEAP and h.pid==pid and k in target and op in (33,34,37,42):
            count[k]+=1
            for ips in etw.attached_stacks(ev):add(k,'inline',ips)
        if provider==etw.STACK and op==32 and ev.length>=16:
            t,owner,tid=struct.unpack('<QII',ct.string_at(ev.payload,16))
            k=(t,tid)
            if owner==pid and k in target:
                fmt='<Q' if etw.width(ev)==8 else '<I'
                add(k,'stackwalk',(n for n, in struct.iter_unpack(fmt,ct.string_at(ev.payload+16,ev.length-16))))
    assert etw.read_etl(perf/'solo-heap.etl',capture)==header
    active=[m for m in meta['modules_before'] if m in meta['modules_after']]
    game,=[m for m in active if m['name'].lower()=='game_x64h.exe']
    sym=read(BASE/BASELINE/'暖营提交的原生注册符号.json')
    with Path(game['path']).open('rb') as infile:sha=hashlib.file_digest(infile,'sha256').hexdigest()
    assert sha==sym['pe_sha256']
    names={game['base']+int(f['return_rva'],16) for f in sym['candidate_frames'] if any(k['name']=='compress' for k in f['registered_table_names'])}
    assert names
    resolver=etw.module_resolver(active)
    for group in groups:
        for req in group['requests']:
            if req['size']!=65536:continue
            k=(req['q'],group['tid'])
            found=stacks[k]
            full={a for runs in found.values() for a in runs}
            exact=count[k]==1 and len(full)==1 and all(len(a)==1 for a in found.values())
            row=next(iter(full)) if exact else ()
            req.update(unique_heap_event_and_stack=exact,same_engine_registered_compress_frame=bool(names.intersection(row)),
                game_stack=[label for ip in row if (label:=resolver(ip)).lower().startswith('game_x64h.exe+')])
        group['registered_compress_64KiB_stacks']=sum(r.get('same_engine_registered_compress_frame',False) for r in group['requests'])
    return sorted(groups,key=lambda g:g['start_q']),header,sha,(events[0].q,events[-1].q)


def measure(room):
    perf=room/'performance'
    meta=read(perf/'solo-heap.json')
    assert meta['status']=='stopped' and meta['suite']=='party_broadcast_return' and meta['seat']==1 and meta['stack_opcodes']==[33,37]
    assert all(meta[k]==0 for k in ('start_result','stop_result','events_lost','log_buffers_lost','guard_exit_code'))
    verified=read(perf/'single-round-verified.json')
    binding=read(perf/'seat_processes.json')
    cover=read(perf/'first-return-broadcast-coverage.json')
    assert room.name==verified['run']==binding['run']==cover['run']==meta['run']
    assert meta['pid']==binding['seats']['1']['pid'] and meta['creation_filetime']==binding['seats']['1']['process_start_filetime']
    marks=cover['markers']
    assert marks['confirm']<=marks['result']<marks['prepare']<=marks['returned_account']<=marks['native_end']
    hz=meta['qpc_frequency_hz']
    qpc=lambda ns:(int(ns)*hz+500_000_000)//1_000_000_000
    calls=[]
    sums=[]
    with (room/binding['seats']['1']['log']).open('rb') as source:
        for line in source:
            if b' event=BROADCAST_RETURN_' not in line:continue
            f={k.decode():v.decode() for k,v in re.findall(rb'\b(\w+)=([^\s]+)',line)}
            assert f['client']=='1' and f['run']==room.name
            if f['event']=='BROADCAST_RETURN_ROW':
                calls.append(dict(index=int(f['index']),tag=f['tag'],payload_B=int(f['bytes']),start_q=qpc(f['start_ns']),end_q=qpc(f['end_ns'])))
            elif f['event']=='BROADCAST_RETURN_SUM':sums.append(f)
    assert len(sums)==1 and int(sums[0]['count'])==int(sums[0]['kept'])==len(calls)
    assert all(r['index']==i for i,r in enumerate(calls,1)) and all(r['start_q']<=r['end_q'] for r in calls)
    assert all(a['end_q']<=b['start_q'] for a,b in zip(calls,calls[1:]))
    groups,header,sha,span=groups_and_stacks(perf,meta)
    for i,g in enumerate(groups,1):
        g['index']=i
        enclosing=[r for r in calls if r['start_q']<g['start_q'] and g['end_q']<r['end_q']]
        partial=[r for r in calls if r['start_q']<=g['end_q'] and g['start_q']<=r['end_q']]
        g['fully_covered_by_call']=[r['index'] for r in enclosing]
        g['overlapping_call_indices']=[r['index'] for r in partial]
    for r in calls:
        r['within_observed_heap_interval']=span[0]<=r['start_q'] and r['end_q']<=span[1]
        r['duration_ms']=round((r['end_q']-r['start_q'])*1000/hz,4)
        r['fully_contained_groups']=[g['index'] for g in groups if r['index'] in g['fully_covered_by_call']]
        named=[g for g in groups if g['fully_covered_by_call']==[r['index']] and g['registered_compress_64KiB_stacks']>0]
        r['named_compress_groups']=[g['index'] for g in named]
        r['ETW_TIDs_of_contained_named_compress_groups']=sorted({g['tid'] for g in named})
    known=read(BASE/BASELINE/'暖营提交的原生注册符号.json')
    full=runpy.run_path(str(HERE/'复核所有实际申请的压缩函数栈.py'))['census'](perf,meta,calls,known)
    return dict(room=room.name,owner=meta['pid'],process_creation_filetime=meta['creation_filetime'],engine_sha256=sha,
        ETW_header=header,heap_span_qpc=span,coverage=cover,all_broadcasts=calls,all_allocation_groups=groups,
        all_native_allocations_and_expansions=full,
        readout='Enclosure uses both entry and return. Lua public clock supplies QPC, native TID belongs to ETW allocation. No independent Lua OS thread ID.')
    

if __name__=='__main__':
    folder=Path(sys.argv[1])
    result=measure(folder)
    out=folder/'真实广播与有名压缩栈.json'
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print([(r['tag'],r['payload_B'],r['duration_ms'],r['named_compress_groups']) for r in result['all_broadcasts']])

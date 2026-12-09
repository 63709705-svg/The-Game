"""Identify repeated slice-read allocations across pre-work, unit work and post-work intervals."""
from bisect import bisect_right
from collections import Counter, defaultdict
import argparse
import csv
import ctypes as ct
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import struct
import sys

OUT = Path(__file__).resolve().parent
PROJECT = next(p for p in OUT.parents if (p/'playtest_assets'/'heap_etl_report.py').is_file())
sys.path.insert(0,str(OUT))
sys.path.insert(0,str(PROJECT/'playtest_assets'))
import heap_etl_report as etw
from native_windows import windows


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def run(folder, destination, matched_commits=None):
    perf = folder/'performance'
    path = perf/'solo-heap.etl'
    meta = load(perf/'solo-heap.json')
    pid = meta['pid']
    assert meta['status']=='stopped' and not any(meta[k] for k in ('events_lost','log_buffers_lost','start_result','stop_result'))
    target = load(perf/'target.json')
    assert all(target[k] == meta[k] for k in ('pid','run','creation_filetime'))
    game, = [m for m in meta['modules_before'] if m['name'].lower()=='game_x64h.exe' and m in meta['modules_after']]
    label=etw.module_resolver([m for m in meta['modules_before'] if m in meta['modules_after']])
    mapping=load(OUT.parent/'同进程视野专项堆栈'/'扩堆相邻申请栈映像元数据.json')
    with Path(game['path']).open('rb') as f:
        assert hashlib.file_digest(f,'sha256').hexdigest()==mapping['pe_sha256']
    assert etw.number(game['size'])==mapping['image_size']
    base=etw.number(game['base'])
    rvas={name:{etw.number(r['return_rva']) for r in mapping['candidate_frames']
                     if any(name in c['class'] for c in r['rtti_vtable_members'])}
          for name in ('_ReadTextureSliceData_on_io','Lz4DataDecompressor','.?AVTexture2DResource@','LocalRepositoryProvider')}
    assert all(rvas.values())
    tags={name:{v+base for v in values} for name,values in rvas.items()}
    needle=[v.to_bytes(8,'little') for v in tags['_ReadTextureSliceData_on_io']|tags['.?AVTexture2DResource@']]
    matched_suffixes={}
    if matched_commits:
        commits=load(matched_commits)
        if commits['run']==meta['run']:
            assert commits['pid']==pid
        # A before/after comparison must still count allocations when the post-fix run never
        # expands for the old stack. Normalize frames against the new PID's own stable modules.
        assert commits['real_pe_sha256']==mapping['pe_sha256']
        for site in commits['stacks']:
            labels=site['frames']
            first=next((i for i,s in enumerate(labels) if s.startswith('Game_x64h.exe+')),None)
            if first is not None and len(labels[first:])>=4:
                matched_suffixes[tuple(labels[first:])]=f'heap_expand_game_stack_{site["id"]}'
        # StackWalk records contain raw addresses, choose a distinctive third game frame from each candidate.
        marked={base+int(s.split('+')[1],16) for sig in matched_suffixes for s in
                [[x for x in sig if x.startswith('Game_x64h.exe+')][2]]}
        needle=[n.to_bytes(8,'little') for n in marked]
    stacks={}
    @lru_cache(maxsize=20000)
    def classify(frames):
        if matched_commits:
            signature=tuple(label(ip) for ip in frames if 0<ip<1<<63)
            i=next((n for n,frame in enumerate(signature) if frame.startswith('Game_x64h.exe+')),None)
            if i is None or signature[i:] not in matched_suffixes:return None
            return matched_suffixes[signature[i:]],signature
        hits = {name for name,ip in tags.items() if ip.intersection(frames)}
        if '_ReadTextureSliceData_on_io' in hits:
            family='texture_slice_and_lz4' if 'Lz4DataDecompressor' in hits else 'texture_slice'
        elif {'.?AVTexture2DResource@','LocalRepositoryProvider'} <= hits:
            family='shared_texture2d_and_repository'
        else:
            return None
        return family,tuple(label(ip) for ip in frames if 0<ip<1<<63)
    def capture(e):
        h=e.header
        if bytes(h.provider)!=etw.STACK or h.descriptor_other[3]!=32 or e.length<16:return
        qpc,owner,tid=struct.unpack('<QII',ct.string_at(e.payload,16))
        if owner!=pid:return
        data=ct.string_at(e.payload+16,e.length-16)
        if not any(n in data for n in needle):return
        assert etw.width(e)==8
        info=classify(tuple(x for x, in struct.iter_unpack('<Q',data)))
        if info:
            key=(qpc,tid)
            assert key not in stacks
            stacks[key]=info
    header=etw.read_etl(path,capture)
    assert header['clock_type']==1 and header['qpc_frequency_hz']==meta['qpc_frequency_hz']
    assert not any(v for k,v in header.items() if 'lost' in k)
    log,=folder.glob('lua_player01_*.log')
    spans=windows(log,meta,etw)
    starts=[s for s,e,n in spans]
    open_born={}
    rows=[]
    seen=Counter()
    def retire(heap,addr,qpc,reason):
        row=open_born.pop((heap,addr),None)
        if row is not None:
            row.update(ended_qpc=qpc,end_kind=reason)
    def replay(e):
        h=e.header
        if h.pid!=pid or bytes(h.provider)!=etw.HEAP:return
        op=h.descriptor_other[3]
        if op not in etw.FIELDS:return
        key=(h.qpc,h.tid)
        if key in stacks and op in (33,34,37,42):seen[key]+=1
        if op in (37,42):return
        fields=etw.payload_fields(e,op)
        heap=fields[0]
        if op==35:
            for obj in list(open_born):
                if obj[0]==heap:retire(*obj,h.qpc,'heap_destroy')
            return
        if op==36:
            retire(heap,fields[1],h.qpc,'freed')
            return
        if op==34:
            retire(heap,fields[2],h.qpc,'realloc_old')
        addr,size=(fields[2],fields[1]) if op==33 else (fields[1],fields[3])
        if not addr:return
        if (heap,addr) in open_born:
            # HeapRealloc can also report the nested Alloc+Free first. Do not double count.
            current=open_born[heap,addr]
            if op==34 and current['size_B']==size:
                current['nested_realloc_observed']=True
                return
            raise ValueError('Overwritten live texture allocation')
        if key not in stacks:return
        family,stack=stacks[key]
        index=bisect_right(starts,h.qpc)-1
        phase=spans[index][2] if index>=0 and h.qpc<spans[index][1] else 'between_windows'
        row=dict(qpc=h.qpc,tid=h.tid,op=op,phase=phase,size_B=size,kind=family,stack=stack,ended_qpc=None,end_kind='observed_to_trace_end')
        rows.append(row)
        open_born[heap,addr]=row
    assert etw.read_etl(path,replay)==header
    ambiguous=sum(seen[r['qpc'],r['tid']]!=1 for r in rows)
    if matched_commits:
        rows=[r for r in rows if seen[r['qpc'],r['tid']]==1]
    else:
        assert not ambiguous
    stack_ids={}
    for row in rows:
        signature=row.pop('stack')
        row['stack_id']=stack_ids.setdefault(signature,len(stack_ids)+1)
        if row['ended_qpc'] is not None:
            row['observed_lifetime_ms']=round((row['ended_qpc']-row['qpc'])*1000/header['qpc_frequency_hz'],4)
    groups={}
    for row in rows:
        group=groups.setdefault((row['phase'],row['kind']),Counter())
        group['requests']+=1;group['requested_B']+=row['size_B']
        if row['ended_qpc'] is None:
            group['end_count']+=1;group['end_requested_B']+=row['size_B']
    summary=[dict(phase=k[0],family=k[1],**v) for k,v in sorted(groups.items())]
    destination.mkdir(exist_ok=True)
    data=dict(run=meta['run'],pid=pid,header=header,rvas={k:[hex(x) for x in v] for k,v in rvas.items()},
              ambiguous_event_matches_excluded=ambiguous,
              summary=summary,spans_qpc=spans,stacks=[dict(id=v,frames=list(k)) for k,v in stack_ids.items()])
    if matched_commits:
        data['reference_heap_expand_run']=commits['run']
    basename='扩堆同栈请求' if matched_commits else '纹理读取'
    (destination/(basename+'分阶段及栈.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n','utf8')
    fields=['qpc','tid','op','phase','size_B','kind','stack_id','ended_qpc','end_kind','observed_lifetime_ms','nested_realloc_observed']
    with (destination/(basename+'逐笔申请.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(rows)
    print(json.dumps(summary,ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path);parser.add_argument('destination',type=Path)
    parser.add_argument('--matched-commits',type=Path,help='Instead trace allocation lifetimes of exact game-and-caller suffixes on actual HeapExpand stacks.')
    args=parser.parse_args()
    run(args.folder,args.destination,args.matched_commits)

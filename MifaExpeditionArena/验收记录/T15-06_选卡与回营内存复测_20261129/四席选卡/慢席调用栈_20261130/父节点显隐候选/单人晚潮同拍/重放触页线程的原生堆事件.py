"""Replay only the recorded heap ETL. Keep exact heap-event stacks from the recorded WS fault threads."""
import argparse
from collections import Counter,defaultdict
import csv
import ctypes as ct
import hashlib
import json
from pathlib import Path
import struct
import sys

here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'header.project').is_file())
sys.path.insert(0,str(project/'playtest_assets'))
import heap_etl_report as etw

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')

def run(room):
    perf=room/'performance';trace=perf/'solo-heap.etl'
    meta,ws,target=(read(perf/n)for n in ('solo-heap.json','late-ws-first-touch.json','target.json'))
    assert all(target[k]==meta[k]==ws[k] for k in ('pid','run','creation_filetime')) and meta['status']=='stopped'
    pid=meta['pid'];hz=meta['qpc_frequency_hz']
    modules=[m for m in meta['modules_before'] if m in meta['modules_after']]
    resolve=etw.module_resolver(modules);tids={155500,152660}
    intern={};heaps=defaultdict(list);stacks=defaultdict(lambda:defaultdict(list));ops=Counter()
    def attach(k,how,frames):
        user=tuple(i for i in frames if 0<i<1<<63)
        if not user:return
        sid=intern.setdefault(user,len(intern)+1)
        stacks[k][how].append(sid)
    sizes={524288*i+j for i in (1,2,4,8,16) for j in (0,23)}
    target_sizes=Counter();maxima=Counter();target_events=Counter();touch_type=Counter()
    def visit(e):
        h=e.header;provider=bytes(h.provider);op=h.descriptor_other[3]
        if provider==etw.HEAP and h.pid==pid:
            tid=h.tid
            size=0
            if op in (33,34):
                vals=etw.payload_fields(e,op);size=vals[1 if op==33 else 3]
                target_events[op]+=1;maxima[op]=max(maxima[op],size)
                if size in sizes:target_sizes[op,size]+=1
            if tid not in tids:return
            touch_type[tid,op]+=1
            if op not in meta['stack_opcodes']:return
            k=h.qpc,tid
            heaps[k].append((op,size));ops[tid,op]+=1
            if e.extension_count:
                for frames in etw.attached_stacks(e):attach(k,'inline',frames)
        elif provider==etw.STACK and op==32 and e.length>=16:
            q,owner,tid=struct.unpack('<QII',ct.string_at(e.payload,16))
            if owner!=pid or tid not in tids:return
            w=etw.width(e);b=ct.string_at(e.payload+16,e.length-16)
            attach((q,tid),'stackwalk',(v for v, in struct.iter_unpack('<Q' if w==8 else '<I',b)))
    header=etw.read_etl(trace,visit)
    assert header['qpc_frequency_hz']==hz and not any(v for k,v in header.items() if 'lost' in k)
    file=here/'触页线程已记录堆事件.csv'
    referenced=set();coverage=Counter()
    with file.open('w',encoding='utf-8-sig',newline='')as stream:
        writer=csv.writer(stream);writer.writerow(('qpc','tid','op','requested_B','coverage','stack_id'))
        for (q,tid),rows in sorted(heaps.items()):
            kinds=stacks[q,tid];unique={s for ss in kinds.values()for s in ss}
            quality='ambiguous' if len(rows)!=1 or len(unique)>1 or any(len(ss)>1 for ss in kinds.values()) else 'exact' if unique else 'missing'
            sid=next(iter(unique)) if quality=='exact' else None
            for op,size in rows:
                coverage[tid,quality]+=1
                if sid:referenced.add(sid)
                writer.writerow((q,tid,op,size,quality,sid))
    def safe(ip):
        label=resolve(ip)
        return 'unmapped' if label.startswith('unmapped:') else label
    by_stack={sid:[safe(i)for i in sig]for sig,sid in intern.items() if sid in referenced}
    with trace.open('rb')as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    report=dict(run=target['run'],pid=pid,clock_hz=hz,etl_sha256=digest,header=header,
        all_target_alloc_realloc={str(k):v for k,v in target_events.items()},
        target_max_request_B={str(k):v for k,v in maxima.items()},
        tracked_size_histogram={f'{op}/{s}':target_sizes[op,s] for s in sorted(sizes)for op in (33,34)},
        ws_thread_ops={f'{t}/{op}':v for (t,op),v in sorted(touch_type.items())},
        unique_stack_coverage={f'{t}/{q}':v for (t,q),v in sorted(coverage.items())},stacks=by_stack)
    dump(here/'触页线程堆事件原始栈与覆盖.json',report)
    print('trace',header,'coverage',coverage,'tracked sizes',target_sizes,'maxima',maxima)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('room',type=Path);run(p.parse_args().room)

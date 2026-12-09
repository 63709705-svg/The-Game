"""Replay an archived heap ETL and inventory exact provider/opcode and reservation-size evidence."""
import collections,ctypes as C,json,struct,sys,uuid
from pathlib import Path
from ctypes import wintypes as W
sys.path.insert(0,str(Path('MifaExpeditionArena/playtest_assets').resolve()))
from heap_etl_report import read_etl,HEAP,STACK,Record,width
tdh=C.WinDLL('tdh');get=tdh.TdhGetEventInformation;get.argtypes=[C.POINTER(Record),W.ULONG,C.c_void_p,C.c_void_p,C.POINTER(W.ULONG)]
def schema(ev):
    sz=W.ULONG();get(C.byref(ev),0,None,None,C.byref(sz))
    if not sz.value:return {}
    buf=C.create_string_buffer(sz.value)
    if get(C.byref(ev),0,None,buf,C.byref(sz)):return {}
    def uint(offset):return struct.unpack_from('<I',buf.raw,offset)[0]
    def name(offset):
        off=uint(offset)
        return C.wstring_at(C.addressof(buf)+off) if 0<off<sz.value else ''
    n=uint(104)
    return dict(task=name(68),opcode=name(72),fields=[name(112+24*i+4) for i in range(n)] if 112+n*24<=sz.value else [])
perf=next(Path('MifaExpeditionArena/验收记录').glob('*/结算内存/07_单进程堆短测/02_原生压缩完整窗口/performance'))
meta=json.loads((perf/'target.json').read_text());pid=meta['pid'];want=16580608
assert want==int(15.8125*2**20)
providers=collections.Counter();shapes={};exact=collections.Counter();allocation_matches=0;range_words={};peak_issue_bytes=0
guid_cache={}
def accept(ev):
    global allocation_matches,peak_issue_bytes
    h=ev.header;guid=bytes(h.provider);op=h.descriptor_other[3]
    providers[guid,op]+=1
    if guid!=HEAP or h.pid!=pid:return
    if op not in shapes:shapes[op]=schema(ev)
    if op in (33,34):
        fmt='<Q' if width(ev)==8 else '<I'; n=struct.calcsize(fmt);off=n if op==33 else 3*n
        size=struct.unpack(fmt,C.string_at(ev.payload+off,n))[0]
        allocation_matches+=int(size==want);peak_issue_bytes=max(peak_issue_bytes,size)
    elif op not in (36,):
        b=C.string_at(ev.payload,ev.length)
        if struct.pack('<I',want) in b:exact[op]+=1
        if op in (32,37,42,47,48,49,50,53):
            if op not in range_words:range_words[op]=[collections.Counter() for _ in range(len(b)//8)]
            for i,v in enumerate(struct.unpack_from('<'+'Q'*(len(b)//8),b)):
                if i<len(range_words[op]):range_words[op][i][v]+=1
header=read_etl(perf/'solo-heap.etl',accept)
groups=collections.defaultdict(dict)
for (guid,op),n in providers.items():groups[str(uuid.UUID(bytes_le=guid))][op]=n
result=dict(run=meta['run'],pid=pid,wanted_reservation_bytes=want,header=header,all_provider_opcodes=groups,target_heap_schema=shapes,
            heap_alloc_realloc_exact_requested_size=allocation_matches,max_alloc_or_realloc_request_bytes=peak_issue_bytes,
            exact_target_uint32_non_allocation_payload_candidate=exact, heap_geometry_frequent_words={op:[cnt.most_common(3) for cnt in cols] for op,cols in range_words.items()})
dst=Path(__file__).with_name('cf0d_heap_range_inventory.json');dst.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
print('Provider count',len(groups),'target-size heap requests',allocation_matches,'maximum request',peak_issue_bytes,'exact-size nonallocation candidate',dict(exact))
print([(k,sum(v.values()),sorted(v)) for k,v in groups.items()])
print([(k,v.get('opcode'),v.get('fields')) for k,v in shapes.items()])

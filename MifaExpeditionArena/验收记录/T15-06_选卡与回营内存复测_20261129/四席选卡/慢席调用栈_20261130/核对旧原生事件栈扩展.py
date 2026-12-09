"""Inventory stack extension types in the original DXGI events of the two positive rooms."""
from collections import Counter
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
import sys
import uuid

here=Path(__file__).resolve().parent
assets=next(p/'playtest_assets' for p in here.parents if (p/'header.project').is_file())
sys.path.insert(0,str(assets))
from dxgi_events import Callback,consume_records

class Extension(C.Structure):
    _fields_=[('reserved',W.WORD),('kind',W.WORD),('link',W.WORD),('size',W.WORD),('ptr',C.c_ulonglong)]

out=[]
for rid in ('172963b3703c4edfa0b3a8ca1522e7c4','ab9b788685574cfdb6076bf16f11a189'):
    room=here.parent/rid
    pids={v['pid'] for v in json.loads((room/'performance/seat_processes.json').read_text())['seats'].values()}
    counts=Counter();types=Counter();by_event=Counter();with_stack=Counter()
    provider=uuid.UUID('ca11c036-0102-4a2d-a6ad-f03cfed5d3c9').bytes_le
    @Callback
    def receive(raw):
        row=raw.contents;h=row.header
        if h.pid not in pids or bytes(h.provider)!=provider or h.event_id not in (42,43,55,56):return
        by_event[h.event_id]+=1;counts[row.extension_count]+=1
        if not row.extension_count:return
        for ext in C.cast(row.extended,C.POINTER(Extension))[:row.extension_count]:
            types[ext.kind]+=1
            if ext.kind in (5,6):with_stack[h.pid]+=1
    consume_records(room/'performance/seat-present.etl',receive)
    out.append(dict(run=rid,events=dict(by_event),extension_counts=dict(counts),
                    extension_types=dict(types),stack32_or_stack64_by_pid=dict(with_stack)))
print(out)
(here/'旧秒峰原生事件栈扩展.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')

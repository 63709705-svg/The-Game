"""Decode size reports from only the four owned swap chains via the installed Windows TDH manifest."""
import argparse
import csv
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
from uuid import UUID
from dxgi_events import Callback,Record,consume_records

provider=UUID('ca11c036-0102-4a2d-a6ad-f03cfed5d3c9').bytes_le
width_events={10:('SwapChain.start','','pIDXGISwapChain','ActualBufferCount'),
              11:('SwapChain.stop','','pIDXGISwapChain','ActualBufferCount'),
              12:('SwapChain.rundown','','pIDXGISwapChain','ActualBufferCount'),
              45:('ResizeBuffers.start','Old','pIDXGISwapchain','OldActualbufferCount'),
              46:('ResizeBuffers.return','New','pIDXGISwapChain','NewActualbufferCount')}

class Property(C.Structure):
    _fields_=[('name',C.c_ulonglong),('index',W.ULONG),('reserved',W.ULONG)]

api=C.WinDLL('tdh',use_last_error=True)
args=[C.POINTER(Record),W.ULONG,C.c_void_p,W.ULONG,C.POINTER(Property)]
api.TdhGetPropertySize.argtypes=[*args,C.POINTER(W.ULONG)];api.TdhGetPropertySize.restype=W.ULONG
api.TdhGetProperty.argtypes=[*args,W.ULONG,C.c_void_p];api.TdhGetProperty.restype=W.ULONG

def property_value(raw,name):
    text=C.create_unicode_buffer(name)
    desc=Property(C.addressof(text),0xffffffff,0)
    size=W.ULONG()
    rc=api.TdhGetPropertySize(raw,0,None,1,C.byref(desc),C.byref(size))
    if rc or size.value not in (1,2,4,8):return None
    buf=(C.c_ubyte*size.value)()
    rc=api.TdhGetProperty(raw,0,None,1,C.byref(desc),size,buf)
    return None if rc else int.from_bytes(buf,'little')

def decode(room,output):
    perf=room/'performance'
    seats={int(v['pid']):k for k,v in json.loads((perf/'seat_processes.json').read_text(encoding='utf-8'))['seats'].items()}
    assert len(seats)==4
    receipt=json.loads((perf/'seat-present.json').read_text(encoding='utf-8'))
    if not any(10 in config[1] for config in receipt.get('providers',{}).values()):
        raise ValueError('The target capture did not request DXGI surface metadata')
    results=[]
    errors=[]
    @Callback
    def read(raw):
        ev=raw.contents.header
        if bytes(ev.provider)!=provider or ev.event_id not in width_events:return
        if ev.pid not in seats:errors.append(('foreign',ev.pid));return
        name,prefix,obj,count=width_events[ev.event_id]
        chain=property_value(raw,obj)
        width=property_value(raw,prefix+'Width');height=property_value(raw,prefix+'Height')
        if None in (chain,width,height):errors.append(('unresolved_core_property',ev.pid,ev.event_id))
        results.append([seats[ev.pid],ev.pid,ev.tid,ev.qpc,name,hex(chain) if chain else '',width,height,
                        property_value(raw,prefix+'Format'),property_value(raw,count),
                        property_value(raw,'ReturnValue') if ev.event_id==46 else None])
    consume_records(perf/'seat-present.etl',read)
    output.mkdir(exist_ok=True,parents=True)
    with (output/'dxgi_surface_dimensions.csv').open('w',encoding='utf-8-sig',newline='') as f:
        wr=csv.writer(f);wr.writerow('seat pid tid qpc event swap_chain width height format actual_buffers return_value'.split());wr.writerows(results)
    (output/'dxgi_dimension_coverage.json').write_text(json.dumps({
        'run':room.name,'receipt':receipt,'size_rows':len(results),'reported_seats':sorted({i[0] for i in results if i[6] and i[7]}),
        'errors':errors,'interpretation':'Only nonzero reported native dimensions. An absent size row is unknown.'},indent=2),encoding='utf-8')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('room',type=Path);parser.add_argument('output',type=Path)
    a=parser.parse_args();decode(a.room,a.output)

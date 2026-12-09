"""Run the field consumer against deterministic records and the same on-disk page masks as the Y3 scanner."""
from pathlib import Path
from tempfile import TemporaryDirectory
import ctypes as c
import json
import runpy
import struct
import sys
from types import SimpleNamespace
here=Path(__file__).resolve().parent
stage=here.parents[4]/'.mifa_va_solo_20261130/MifaExpeditionArena/playtest_assets'
sys.path.insert(0,str(stage))
from va_scope_window import BoundVA,PF,STACK,token
from dxgi_events import Header,Record
def test():
    run='9e72361f8388448eac3b6aef3f8d9c45'
    p=SimpleNamespace(folder=here,run=run,job=SimpleNamespace(root_pid=123))
    v=BoundVA(p);v.images=[(0x4000,0x5000,'fixture.exe')];v.image_starts=[0x4000]
    start=0x10000000;cap=33554432;tid=234
    v.regions={start:cap};v.generations={start:0};v.bounds=[start]
    def deliver(provider,op,pid,tid,q,raw):
        buf=c.create_string_buffer(raw);h=Header(tid=tid,pid=pid,qpc=q,flags=0x40)
        h.provider[:]=provider;h.descriptor_other[3]=op
        v._on(Record(header=h,payload=c.addressof(buf),length=len(raw)))
    def VA(q,p,op=98,flags=0x1000,n=4096):
        deliver(PF,op,123,tid,q,struct.pack('<QQII',start+p*4096,n,123,flags))
        deliver(STACK,32,0,0,q+1,struct.pack('<QIIQ',q,123,tid,0x4300))
    deliver(PF,98,999,888,100,struct.pack('<QQII',start,4096,999,0x1000))
    deliver(PF,98,123,tid,100,struct.pack('<QQII',start,4096,999,0x1000))
    deliver(STACK,32,0,0,101,struct.pack('<QIIQ',100,999,888,0x4400))
    deliver(STACK,32,0,0,102,struct.pack('<QIIQ',9999,123,tid,0x4400))
    assert not v.events and not v.stacks
    VA(110,1);VA(112,2);VA(114,2,99,0x4000);VA(116,2);VA(118,2)
    VA(120,3)
    assert len(v.stacks)==len(v.events)==6
    data=[dict(**val,stacks=v.stacks[k],ambiguous=False) for k,val in sorted(v.events.items())]
    identity=dict(run=run,pid=123,creation_filetime=1);base=token(run,start)
    with TemporaryDirectory(prefix='page-ledger-',dir=here) as tmp:
        room=Path(tmp)/run;perf=room/'performance';perf.mkdir(parents=True)
        def write(path,val):path.write_text(json.dumps(val),encoding='utf8')
        for step,ranges,a,b in [('field_start',[[0,4096]],10,10.1),('field_end',[[0,16384]],12.5,12.6),('returned_camp',[[0,12288]],13,13.1)]:
            total=sum(n for _,n in ranges)
            write(perf/f'natural-regions-{step}.json',dict(**identity,scan_start_qpc_s=a,scan_end_qpc_s=b,
                private_allocations={base:dict(committed_B=total,reserved_uncommitted_B=cap-total)},
                private_commit_ranges={base:ranges}))
        write(perf/'va-target-events.json',dict(**identity,error=None,events_lost=0,real_time_buffers_lost=0,
            reader_status=[0],session_gone_status=4201,watchdog_fired=False,opened_qpc_s=9,stop_requested_qpc_s=13,qpc_frequency_hz=10,events=data))
        out=Path(tmp)/'joined.json';runpy.run_path(str(here/'晚潮新页与实执行的分配栈.py'))['main'](room,out)
        check=json.loads(out.read_text(encoding='utf8'))
        got=[(r['relative_page'],r['source_qpc'],r['retained_address_at_camp']) for r in check['pages']]
        assert got==[(1,110,True),(2,116,True),(3,120,False)],got
    result=dict(rejected_foreign_origin=True,rejected_foreign_owner=True,rejected_foreign_stack=True,rejected_unmatched_stack_qpc=True,
                confirmed_scoped_qpcs=[r['qpc'] for r in data],field_to_camp_confirmed_pages=got,
                same_page_repeated_commit_preserved_first_true_transition=True)
    (here/'离线过滤与逐页归属.json').write_text(json.dumps(result,indent=2),encoding='utf8')
if __name__=='__main__':test()

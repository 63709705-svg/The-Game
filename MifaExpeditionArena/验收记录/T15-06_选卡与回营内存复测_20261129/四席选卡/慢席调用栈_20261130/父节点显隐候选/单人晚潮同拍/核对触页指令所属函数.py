"""Identify exact exported/exception-table functions containing the two directly faulting user PCs."""
import argparse
from bisect import bisect_right
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

out=Path(__file__).resolve().parent
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def dump(p,data):p.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
def analyze(room):
    m=load(room/'performance/solo-heap.json');heaps=load(out/'触页线程堆事件原始栈与覆盖.json')
    pcs={'Game_x64h.exe':0x329e01b,'nvwgf2umx.dll':0xeac153}
    directly=[]
    for name,pc in pcs.items():
        mod,=[v for v in m['modules_before'] if v['name']==name and v in m['modules_after']]
        data=Path(mod['path']).read_bytes()
        def u(fmt,o):return struct.unpack_from('<'+fmt,data,o)
        pe=u('I',60)[0];opt=pe+24
        assert data[pe:pe+4]==b'PE\x00\x00' and u('H',pe+4)==(0x8664,) and u('H',opt)==(0x20b,)
        assert u('I',opt+56)[0]==mod['size']
        sec_off=opt+u('H',pe+20)[0]
        sections=[u('8sIIIIIIHHI',sec_off+40*i) for i in range(u('H',pe+6)[0])]
        def off(rva):
            for _,vs,va,size,ptr,*_ in sections:
                if va<=rva<va+max(vs,size):return ptr+rva-va
            raise ValueError(hex(rva))
        directory=lambda i:u('II',opt+112+8*i)
        exception,n=directory(3)
        table=list(struct.iter_unpack('<III',data[off(exception):off(exception)+n]))
        starts=[a for a,_,_ in table]
        place=bisect_right(starts,pc)-1
        method=table[place][:2] if place>=0 and pc<table[place][1] else None
        dx,_=directory(0);exports=[]
        if dx and method:
            _,_,_,_,_,_,nf,nn,func,names,ordinals=u('IIHHIIIIIII',off(dx))
            for i in range(nn):
                ord_i=u('H',off(ordinals)+2*i)[0]
                assert ord_i<nf
                at=u('I',off(func)+4*ord_i)[0]
                if at==method[0]:
                    p=off(u('I',off(names)+4*i)[0]);exports.append(data[p:data.index(b'\0',p)].decode(errors='replace'))
        same_method=[];delta={}
        for key,stack in heaps['stacks'].items():
            frames=[int(s.split('+')[1],16) for s in stack if s.lower().startswith(name.lower()+'+')]
            if method and any(method[0]<=f-1<method[1] for f in frames):same_method.append(key)
            if frames: delta[key]=min(abs(f-pc) for f in frames)
        pos=off(pc); direct=dict(module=name,fault_pc_rva=hex(pc),module_image_bytes=mod['size'],
            sha256=hashlib.sha256(data).hexdigest(),covering_unwind_RVA=[hex(v)for v in method] if method else None,
            exact_export_names=exports,bytes_from_fault_pc=data[pos:pos+20].hex(' '),
            heap_stacks_containing_identical_pc=sum(f'{name}+{hex(pc)}' in st for st in heaps['stacks'].values()),
            heap_stacks_within_same_pdata_function=same_method,
            minimum_abs_rva_distance_of_any_heap_frame=min(delta.values()) if delta else None)
        if name=='Game_x64h.exe':
            assert direct['sha256']==load(room/'performance/late-ws-first-touch.json')['exe_sha256']
        directly.append(direct)
    dump(out/'两处直接触页指令与同函数匹配.json',directly)
    # The shared build-specific PE inspector accepts sampled top PCs and original ETW return addresses separately.
    top=out/'直接触页PC输入.json';dump(top,[dict(first_pc=dict(module=n,rva=hex(pc))) for n,pc in pcs.items()])
    shared=out.parents[3]/'回营内存/13_已有堆栈与分配来源/复核普通怪堆栈符号.py'
    subprocess.run([sys.executable,'-B',shared,'--snapshot',top,'--snapshot',out/'触页线程堆事件原始栈与覆盖.json',
                    '--output',out/'触页线程堆栈映像名称.json'],check=True,stdout=subprocess.DEVNULL)
    for row in directly:print(row)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('room',type=Path);analyze(p.parse_args().room)

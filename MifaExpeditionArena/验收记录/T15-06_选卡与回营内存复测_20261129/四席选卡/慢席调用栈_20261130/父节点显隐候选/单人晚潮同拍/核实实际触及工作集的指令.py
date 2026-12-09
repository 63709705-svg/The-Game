"""Decode the image instructions observed by the target-only working-set monitor."""
import argparse
from bisect import bisect_right
from hashlib import sha256
import json
import mmap
from pathlib import Path
import struct

from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def decode(path, expected_hash, sites):
    with path.open("rb") as stream, mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as img:
        digest=sha256(img).hexdigest()
        assert digest==expected_hash
        def u(fmt,p):
            return struct.unpack_from("<"+fmt,img,p)
        pe,=u("I",60)
        opt=pe+24
        h=opt+u("H",pe+20)[0]
        sections=[u("4I",h+40*i+8) for i in range(u("H",pe+6)[0])]
        def offset(rva):
            for _,start,size,raw in sections:
                if start<=rva<start+size:
                    return raw+rva-start
            raise ValueError(rva)
        directory,size=u("II",opt+112+24)
        start=offset(directory)
        spans=sorted((a,b) for a,b,_ in struct.iter_unpack("<3I",img[start:start+size]) if a<b)
        starts=[a for a,_ in spans]
        dis=Cs(CS_ARCH_X86, CS_MODE_64)
        dis.detail=True
        result={}
        for site in sorted(sites):
            a,b=spans[bisect_right(starts,site)-1]
            assert a<=site<b and b-a<200000
            raw=offset(a)
            ins=next((op for op in dis.disasm(img[raw:raw+b-a],a) if op.address==site),None)
            assert ins is not None, hex(site)
            result[hex(site)]=dict(function=[hex(a),hex(b)],mnemonic=ins.mnemonic,args=ins.op_str,bytes=ins.bytes.hex())
        report=dict(image=path.name,sha256=digest,at=result)
        if path.name.lower()=="game_x64h.exe":
            def text_at(rva):
                pos=offset(rva)
                end=img.find(b"\0",pos,pos+1024)
                assert end>=pos
                return img[pos:end].decode("ascii")
            entry,length=u("II",opt+120)
            imports={}
            for loc in range(offset(entry),offset(entry)+length,20):
                thunk,_,_,module,slot=u("5I",loc)
                if not slot:break
                for i in range(65536):
                    name,=u("Q",offset(thunk or slot)+i*8)
                    if not name:break
                    if not name>>63:
                        imports[slot+i*8]=text_at(module)+"!"+text_at(name+2)
            def indirection(rva):
                p=offset(rva)
                ins=next(dis.disasm(img[p:p+15],rva,1))
                arg=ins.operands[0]
                assert arg.type==X86_OP_MEM and arg.mem.base==X86_REG_RIP
                return ins.address+ins.size+arg.mem.disp
            callbacks=indirection(0x82e2bc)
            imagebase,=u("Q",opt+24)
            alloc,free=(u("Q",offset(callbacks+8*i))[0]-imagebase for i in (0,1))
            assert (alloc,free)==(0x845230,0x845200)
            dest=[imports[indirection(site)] for site in (0x84523c,0x845213)]
            assert [name.split("!")[1] for name in dest]==["VirtualAlloc","VirtualFree"]
            def short_code(rva,size):
                raw=offset(rva)
                return [[i.mnemonic,i.op_str] for i in dis.disasm(img[raw:raw+size],rva)]
            alloc_code=short_code(alloc,0x13)
            free_code=short_code(free,0x1b)
            assert alloc_code[:3]==[["xor","ecx, ecx"],["mov","r8d, 0x3000"],["lea","r9d, [rcx + 4]"]]
            assert ["mov","r8d, 0x8000"] in free_code
            report["arena_default_callbacks_in_image"]=dict(table=hex(callbacks),allocation=hex(alloc),
                    release=hex(free),windows_imports=dest,allocation_code=alloc_code,release_code=free_code)
        return report

def main(folder):
    room=folder/"140b191024044b52b38c0095e4a265d2"
    meta=read(room/"performance/solo-heap.json")
    joined=read(folder/"三个预约组新页触及与回营交叉.json")
    assert joined["run"]==meta["run"] and joined["pid"]==meta["pid"]
    game="Game_x64h.exe"
    driver="nvwgf2umx.dll"
    hashes={game:joined["game_hash"],driver:"0de44530438425a4b1745edd92676bfeaa74a2929b0402cad00cd743b606a702"}
    m={mod["name"].lower():mod for mod in meta["modules_before"] if mod in meta["modules_after"]}
    # The fields match CPython's pool_header and the size-class/new-arena invariants.
    sites={game:{0x82df84,0x82df88,0x82df94,0x82dff4,0x82dffa,0x82e000,0x82e00f,
                 0x82e07a,0x82e0f4,0x82e0fb,0x82e109,0x82e10d,0x82e111,0x82e12f,0x82e145,
                 0x82e150,0x82e177,0x82e2a9,0x82e2bc,0x329e01b},driver:set()}
    for group in joined["groups"]:
        for pc,count in group["sites_on_all_pages"]:
            if "+" in pc:
                module,val=pc.split("+")
                if module==driver:
                    sites[driver].add(int(val,16))
    found={name:decode(Path(m[name.lower()]["path"]),digest,sites[name]) for name,digest in hashes.items()}
    out=dict(run=meta["run"],pid=meta["pid"],groups=joined["groups"],images=found,
             python_source="https://github.com/python/cpython/blob/3.14/Objects/obmalloc.c",
             pool_header="https://github.com/python/cpython/blob/3.14/Include/internal/pycore_obmalloc.h")
    (folder/"实测触页指令与小对象池结构.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print([(k,v["mnemonic"],v["args"]) for k,v in found[driver]["at"].items()])
if __name__=="__main__":
    main(Path(__file__).resolve().parent)

"""Decode the exact driver PC observed in both contexts; verify the file against all four loaded modules."""
from bisect import bisect_right
from hashlib import sha256
import json
import mmap
from pathlib import Path
import struct
from capstone import Cs, CS_ARCH_X86, CS_MODE_64

folder=Path(__file__).resolve().parent
src=json.loads((folder/"修后四席加载的驱动映像.json").read_text(encoding="utf-8"))
files={v["path"] for v in src["seats"].values()}
assert len(files)==1 and len(src["seats"])==4
with Path(files.pop()).open("rb") as fd, mmap.mmap(fd.fileno(),0,access=mmap.ACCESS_READ) as data:
    assert sha256(data).hexdigest()==src["image_hash"]
    unpack=lambda fmt,o:struct.unpack_from("<"+fmt,data,o)
    pe,=unpack("I",60);opt=pe+24
    assert {v["size"] for v in src["seats"].values()}=={unpack("I",opt+56)[0]}
    sec=[unpack("4I",opt+unpack("H",pe+20)[0]+40*i+8) for i in range(unpack("H",pe+6)[0])]
    def off(addr):
        s,=[s for s in sec if s[1]<=addr<s[1]+s[2]]
        return addr+s[3]-s[1]
    addr=0x1546799
    p,n=unpack("II",opt+112+24)
    spans=sorted((a,b) for a,b,_ in struct.iter_unpack("<III",data[off(p):off(p)+n]) if a<b)
    idx=bisect_right([a for a,b in spans],addr)-1
    begin,end=spans[idx]
    assert begin<=addr<end
    decoder=Cs(CS_ARCH_X86,CS_MODE_64)
    instructions=list(decoder.disasm(data[off(begin):off(begin)+end-begin],begin))
    i,=[i for i,v in enumerate(instructions) if v.address==addr]
    focus=instructions[max(0,i-9):i+11]
    doc=dict(run=src["run"],sha256=src["image_hash"],pc=hex(addr),verified_instruction_boundary=True,
             function_bounds=[hex(begin),hex(end)],at_pc=[instructions[i].mnemonic,instructions[i].op_str],
             instructions=[[hex(v.address),v.mnemonic,v.op_str] for v in focus])
    (folder/"修后驱动现场指令.json").write_text(json.dumps(doc,indent=2)+"\n",encoding="utf-8")
    print(doc)

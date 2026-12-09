"""Resolve the allocator in the recorded DynamicTextTexture frame in the matching on-disk image."""
import argparse
from hashlib import sha256
import json
import mmap
from pathlib import Path
import struct

from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86_const import X86_OP_IMM, X86_OP_MEM, X86_REG_RIP


def describe(image):
    digest = sha256(image).hexdigest()
    assert digest == "e0ea7374ebf15da0c45bf7572b66b8b60f9c988035ed1a065a2e22b0f920d6ed"
    def unpack(fmt, pos):
        return struct.unpack_from("<" + fmt, image, pos)
    pe, = unpack("I", 60)
    opt = pe + 24
    headers = opt + unpack("H", pe + 20)[0]
    sections = [unpack("4I", headers + i*40 + 8) for i in range(unpack("H", pe+6)[0])]
    def offset(rva):
        for _, address, size, raw in sections:
            if address <= rva < address + size:
                return raw + rva - address
        raise ValueError(f"No PE section at {rva:#x}")
    def string(rva):
        p = offset(rva)
        end = image.find(b"\0", p, p+2048)
        assert end >= p
        return image[p:end].decode("ascii")
    imports = {}
    entry, length = unpack("II", opt + 112 + 8)
    for descriptor in range(offset(entry), offset(entry)+length, 20):
        lookup, _, _, name, thunk = unpack("5I", descriptor)
        if not thunk:
            break
        library = string(name)
        start = offset(lookup or thunk)
        for i in range(65536):
            ref, = unpack("Q", start + i*8)
            if not ref:
                break
            if not ref >> 63:
                imports[thunk+i*8] = library + "!" + string(ref+2)
    dis = Cs(CS_ARCH_X86, CS_MODE_64)
    dis.detail = True
    def at(rva):
        pos = offset(rva)
        return next(dis.disasm(image[pos:pos+15], rva, 1))
    def record(rva):
        ins = at(rva)
        row = [hex(ins.address), ins.mnemonic, ins.op_str]
        return row
    def direct(rva, target):
        ins = at(rva)
        assert ins.mnemonic in ("jmp","call") and ins.operands[0].type == X86_OP_IMM
        assert ins.operands[0].imm == target
        return record(rva)
    def imported(rva, required):
        ins = at(rva)
        assert ins.mnemonic == "call" and ins.operands[0].type == X86_OP_MEM
        arg = ins.operands[0].mem
        assert arg.base == X86_REG_RIP
        target = ins.address + ins.size + arg.disp
        name = imports[target]
        assert name.split("!")[1] == required, name
        return record(rva) + [hex(target),name]
    return dict(image_sha256=digest,clock="static PE; real stall stack and input byte counts are separate evidence",
        allocation=[record(0xa14f89),record(0xa14f8e),direct(0xa14f92,0xefd730),
                    record(0xefd74a),record(0xefd74d),record(0xefd750),record(0xefd754),
                    record(0xefd758),record(0xefd75c),record(0xefd771),direct(0xefd774,0xefcf20),
                    direct(0xefcf20,0xf16b40),record(0xf16b46),record(0xf16b79),
                    imported(0xf16b7e,"HeapAlloc")],
        requested_native_B=[s+23 for s in (524288,1048576,2097152,4194304,8388608)],
        release=[record(0xa15072),direct(0xa15075,0xefd700),record(0xefd70d),
                 direct(0xefd711,0xefcd80),direct(0xefcd80,0xf16ae0),imported(0xf16af6,"HeapFree")],
        limit="The PE proves a call through those imports. A specific live allocation and lifetime require the event and stack from the same room.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.engine.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as img:
        report = describe(img)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    print(report["allocation"][-1],report["release"][-1],report["requested_native_B"])

"""Read-only verification of the measured Cocos composition stack and pixel payload geometry."""
import argparse
import csv
import hashlib
import json
import mmap
import struct
from collections import Counter
from pathlib import Path

from capstone import Cs, CS_ARCH_X86, CS_MODE_64

OUT = Path(__file__).resolve().parent
OLD = OUT.parent / '单局自然晚潮分配'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def native_code(pe_path, reference):
    with pe_path.open('rb') as file, mmap.mmap(file.fileno(),0,access=mmap.ACCESS_READ) as exe:
        digest = hashlib.sha256(exe).hexdigest()
        assert digest == reference['real_pe_sha256']
        def fields(fmt,at):
            return struct.unpack_from('<'+fmt, exe, at)
        pe, = fields('I', 60)
        assert exe[pe:pe+4] == b'PE\0\0' and fields('H',pe+4) == (0x8664,)
        section_table = pe+24+fields('H',pe+20)[0]
        sections = [fields('4I', section_table+i*40+8) for i in range(fields('H',pe+6)[0])]
        def offset(rva):
            sec, = [s for s in sections if s[1] <= rva < s[1]+s[2]]
            return rva-sec[1]+sec[3]
        code = Cs(CS_ARCH_X86, CS_MODE_64)
        excerpts = [(0x4b70d3,0x4b70d8), (0x6ae7b0,0x6ae7b8),
                    (0xa17e74,0xa17e85), (0xa1826b,0xa182b4), (0xefd74a,0xefd77e), (0xf16b72,0xf16b84)]
        result = {}
        for start,end in excerpts:
            for i in code.disasm(exe[offset(start):offset(end)],start):
                result[hex(i.address)] = [i.mnemonic,i.op_str]
        assert result['0xa18283'] == ['lea','eax, [r8*4]']
        assert result['0xa1828e'] == ['imul','eax, r9d']
        assert result['0xa18298'] == ['mov','edx, 0x10']
        assert result['0xefd754'] == ['lea','rdi, [rax - 1]']
        assert result['0xefd758'] == ['lea','rax, [rcx + 8]']
        assert result['0xefd75c'] == ['add','rax, rdi']
        assert result['0xa182af'] == ['call','0x329e6c0']
    return dict(pe_sha256=digest, disassembly=result)


def data(metrics,cards):
    suffix_id = 2
    tag = f'heap_expand_game_stack_{suffix_id}'
    details = read(metrics/'扩堆同栈请求分阶段及栈.json')
    hz = details['header']['qpc_frequency_hz']
    with (metrics/'扩堆同栈请求逐笔申请.csv').open(encoding='utf-8-sig',newline='') as file:
        rows = [r for r in csv.DictReader(file) if r['kind'] == tag]
    assert all((int(r['size_B'])-23)%4 == 0 and int(r['size_B']) >=23 for r in rows)
    result = {}
    for level,card in cards.items():
        if not card['fully_in_trace']:
            result[level] = {'traced':False}
            continue
        clock = card['first_choice_qpc_s']
        selected = [r for r in rows if abs(int(r['qpc'])/hz-clock) <= .2]
        sizes = Counter(int(r['size_B']) for r in selected)
        total = sum(k*v for k,v in sizes.items())
        result[level] = dict(traced=True,count=len(selected),heap_requested_B=total,alignment_overhead_B=23*len(selected),
                             cleared_4B_per_pixel_B=total-23*len(selected),
                             pixels=(total-23*len(selected))//4,remaining_at_trace_end=sum(not r['ended_qpc'] for r in selected),
                             request_size_pixel_area_counts=[[k,(k-23)//4,v] for k,v in sorted(sizes.items())])
    return dict(run=details['run'],pid=details['pid'],all_reference_stack_requests=len(rows),menus=result)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pre_room',type=Path)
    parser.add_argument('--paired',type=Path)
    args=parser.parse_args()
    reference=read(OLD/'自然晚潮逐笔真实扩堆调用栈.json')
    meta=read(args.pre_room/'performance/solo-heap.json')
    assert reference['run']==args.pre_room.name==meta['run']
    engine,=[m for m in meta['modules_before'] if m['name']=='Game_x64h.exe' and m in meta['modules_after']]
    record=native_code(Path(engine['path']),reference)
    record['reference_run']=reference['run']
    if args.paired:
        pair=read(args.paired)
        record['paired_menu_pixels']=[data(metrics,room['menus']) for metrics,room in zip((OLD,OUT),pair,strict=True)]
    (OUT/'临时合成像素缓冲的尺寸与清零.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n','utf8')


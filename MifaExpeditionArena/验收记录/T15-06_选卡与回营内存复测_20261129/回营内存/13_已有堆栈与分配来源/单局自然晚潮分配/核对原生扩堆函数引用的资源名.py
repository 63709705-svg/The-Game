"""Report direct, decoded string and vtable references in functions on the measured heap stack."""
from pathlib import Path
from bisect import bisect_right
import argparse
import json
import mmap
import re
import struct
from hashlib import sha256
from capstone import Cs,CS_ARCH_X86,CS_MODE_64
from capstone.x86_const import X86_REG_RIP,X86_OP_MEM,X86_OP_IMM

cli=argparse.ArgumentParser(description=__doc__)
cli.add_argument('receipt',type=Path)
cli.add_argument('stacks',type=Path)
cli.add_argument('output',type=Path)
cli.add_argument('--samples',type=Path)
args=cli.parse_args()
receipt=json.loads(args.receipt.read_text(encoding='utf-8-sig'))
inputs=json.loads(args.stacks.read_text(encoding='utf-8-sig'))
assert inputs['pid']==receipt['pid'] and inputs['run']==receipt['run']
mod,=[m for m in receipt['modules_before'] if m['name']=='Game_x64h.exe']
assert mod in receipt['modules_after']
pefile=Path(mod['path']).open('rb')
data=mmap.mmap(pefile.fileno(),0,access=mmap.ACCESS_READ)
assert sha256(data).hexdigest()==inputs['real_pe_sha256']
def u(fmt,off):return struct.unpack_from('<'+fmt,data,off)
pe,=u('I',60)
assert data[pe:pe+4]==b'PE\0\0' and u('H',pe+4)==(0x8664,)
opt=pe+24
base,=u('Q',opt+24)
sections=[]
for i in range(u('H',pe+6)[0]):
    h=opt+u('H',pe+20)[0]+40*i
    v,a,s,r=u('4I',h+8)
    sections.append((a,s,r,u('I',h+36)[0]))
def off(rva):
    for a,s,r,flags in sections:
        if a<=rva<a+s:return r+rva-a
def text_at(rva):
    pos=off(rva)
    if pos is None:return None
    buf=data[pos:pos+220]
    raw=buf.partition(b'\0')[0]
    if 4<=len(raw)<210 and all(32<=b<=126 for b in raw):return raw.decode()
    return None
def vtable_at(rva):
    pos=off(rva)
    if pos is None or pos<8:return None
    col,=u('Q',pos-8)
    p=off(col-base)
    if p is None:return None
    sig,_,_,typ,hier,self_rva=u('6I',p)
    if sig!=1 or col-base!=self_rva or off(hier) is None:return None
    name=text_at(typ+16)
    return name if name and name.startswith(('.?AV','.?AU')) else None
def type_at(rva):
    p=off(rva)
    if p is None:return None
    ptr,spare=u('QQ',p)
    if spare or off(ptr-base) is None:return None
    name=text_at(rva+16)
    return name if name and name.startswith(('.?AV','.?AU')) and name.endswith('@@') else None
pd,plen=u('II',opt+112+3*8)
spans=sorted((s,e) for s,e,x in struct.iter_unpack('<III',data[off(pd):off(pd)+plen]) if s<e)
starts=[s for s,_ in spans]
def bounds(pc):
    idx=bisect_right(starts,pc)-1
    return spans[idx] if idx>=0 and pc<spans[idx][1] else None
iat={}
imp,ilen=u('II',opt+112+8)
for h in range(off(imp),off(imp)+ilen,20):
    oft,_,_,dn,ft=u('5I',h)
    if not ft:break
    lib=text_at(dn)
    ent=off(oft or ft)
    if ent is None:continue
    for i in range(20000):
        v,=u('Q',ent+i*8)
        if not v:break
        if v>>63:continue
        name=text_at(v+2)
        if name:iat[ft+i*8]=str(lib)+'!'+name
dis=Cs(CS_ARCH_X86,CS_MODE_64)
dis.detail=True
functions={}
def inspect(span):
    if span in functions:return functions[span]
    start,end=span
    p=off(start)
    if p is None or end-start>60000:return None
    labels=[];calls=[]
    for ins in dis.disasm(data[p:p+end-start],start):
        for op in ins.operands:
            if op.type==X86_OP_MEM and op.mem.base==X86_REG_RIP:
                target=ins.address+ins.size+op.mem.disp
                for kind,label in [('string',text_at(target)),('vtable',vtable_at(target)),('type_descriptor',type_at(target)),('import',iat.get(target))]:
                    if label:labels.append([hex(ins.address),kind,label])
            elif op.type==X86_OP_IMM and ins.mnemonic=='call':
                b=bounds(op.imm)
                if b and b[0]==op.imm:calls.append(b)
    result={'function':hex(start),'end':hex(end),'refs':labels,'callees':sorted(set(calls))}
    functions[span]=result
    return result
records=[]
work=list(inputs['stacks'])
if args.samples:
    extra=set()
    for line in args.samples.read_text(encoding='utf-8-sig').splitlines():
        for thread in json.loads(line)['sample']['threads']:
            for n,frame in enumerate(thread.get('frames',[])):
                if frame.get('module','')=='Game_x64h.exe':extra.add((frame['rva'],n==0))
    for top in (True,False):
        work.append(dict(id='sampled_pc' if top else 'sampled_return',
                    frames=['Game_x64h.exe+'+pc for pc,is_top in sorted(extra) if is_top==top]))
for stack in work:
    for pc in stack['frames']:
        if not pc.startswith('Game_x64h.exe+'):continue
        rva=int(pc.split('+')[1],16)
        span=bounds(rva if stack['id']=='sampled_pc' else rva-1)
        parent=inspect(span) if span else None
        if not parent:continue
        near=[]
        for sub in parent['callees']:
            child=inspect(sub)
            if child and child['refs']:near.append({'function':child['function'],'refs':child['refs']})
        records.append(dict(stack_id=stack['id'],pc=hex(rva),function=parent['function'],
                            end=parent['end'],direct=parent['refs'],immediate_callees=near))
doc=dict(game_sha256=inputs['real_pe_sha256'],records=records)
if args.samples:
    # Three on-frame contexts have the same PC. Check the byte count input, the fill value
    # and the REP destination on this image, rather than trusting public nearest-symbol labels.
    def instructions(address,length):
        raw=off(address)
        return list(dis.disasm(data[raw:raw+length],address))
    caller=instructions(0xa14f92,0xa14fa8-0xa14f92)
    leaf=instructions(0x329e6b0,16)
    assert any(i.address==0x329e6b9 and i.mnemonic=='rep stosb' for i in leaf)
    assert caller[-1].mnemonic=='call' and caller[-1].operands[0].imm==0x329e6c0
    branches=[i for i in instructions(0x329e6c0,0x700) if i.mnemonic.startswith('j')
              and i.operands[0].type==X86_OP_IMM and i.operands[0].imm==0x329e6b0]
    display=lambda items:[[hex(i.address),i.mnemonic,i.op_str] for i in items]
    doc['text_texture_fill']=dict(caller=display(caller),leaf=display(leaf),dispatcher_branches_to_leaf=display(branches))
    # The caller uses the new texture's full size. Check both direct construction sites
    # and the fixed format used on this image before interpreting any captured register.
    ctor=instructions(0xa1512a,0xa15173-0xa1512a)
    def constant(instruction):
        op=next(op for op in instruction.operands if op.type==X86_OP_MEM and op.mem.base==X86_REG_RIP)
        target=instruction.address+instruction.size+op.mem.disp
        return {'rva':hex(target),'value_in_image':u('I',off(target))[0]}
    by_pc={i.address:i for i in ctor}
    blocks=[constant(by_pc[pc]) for pc in (0xa15139,0xa15130,0xa1514e)]
    assert [c['value_in_image'] for c in blocks]==[1,1,4]
    rule=instructions(0x4e15f2,0x4e1641-0x4e15f2)
    # Replay the small selector with its actual decoded immediates, register moves and targets.
    selection={i.address:i for i in rule}
    dimensions=[]
    for level in range(6):
        regs={'ecx':level};pc=0x4e15f2;equal=False
        for _ in range(35):
            if pc==0x4e1545:break
            i=selection[pc];pc+=i.size
            left,_,right=i.op_str.partition(', ')
            if i.mnemonic=='mov':regs[left]=regs[right] if right in regs else int(right,0)
            elif i.mnemonic=='movzx':assert left=='ecx' and '[rsi + 0x20]' in right
            elif i.mnemonic=='sub':
                regs[left]-=int(right,0);equal=regs[left]==0
            elif i.mnemonic=='cmp':equal=regs[left]==int(right,0)
            elif i.mnemonic in ('je','jne','jmp'):
                if i.mnemonic=='jmp' or (i.mnemonic=='je')==equal:pc=i.operands[0].imm
            else:raise ValueError(i.mnemonic)
        assert pc==0x4e1545
        w,h=regs['edi'],regs['ebx']
        dimensions.append({'selector':level,'width':w,'height':h,'zero_fill_bytes':w*h*4})
    assert {d['zero_fill_bytes'] for d in dimensions}=={2**k for k in range(19,24)}
    doc['text_texture_geometry']=dict(
        dimensions=dimensions,selector_default='Outside 1..4 the reset path uses 512 x 256.',
        initialization=display(instructions(0x4e2a4d,0x4e2a64-0x4e2a4d)),
        reset_size_selection=display(rule),reset_constructor=display(instructions(0x4e154f,15)),
        dimension_to_byte_count=display(ctor),format_constants_in_image=blocks,
        caller_alloc_fill=display(instructions(0xa14f89,31)),
        caller_relinquishes_buffer=display(instructions(0xa15072,8)),
        limit='Image-level candidate sizes only. A specific stall size requires an in-frame byte counter.')
    print('text texture operation',doc['text_texture_fill'])
args.output.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
for r in records:
    if r['stack_id'] in (2,3):
        direct=[x[2] for x in r['direct']]
        if direct:print(r['stack_id'],r['pc'],direct[:9])

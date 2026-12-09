"""Symbolicate the archived Y3 heap stacks using the installed image's own tables."""
from bisect import bisect_right
import argparse
from hashlib import sha256
from pathlib import Path
import json
import re
import struct
from uuid import UUID

here = Path(__file__).resolve().parent
evidence = next(p for p in here.parents if p.name == '验收记录')
perf = next(evidence.glob('*/结算内存/07_单进程堆短测/02_原生压缩完整窗口/performance'))
def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))
receipt = read(perf/'solo-heap.json')
report = read(perf/'solo-heap-report.json')
module, = [m for m in receipt['modules_before'] if m['name'] == 'Game_x64h.exe']
assert module in receipt['modules_after']
data = Path(module['path']).read_bytes()
def unpack(fmt, offset):
    return struct.unpack_from('<'+fmt, data, offset)
pe, = unpack('I',60)
assert data[pe:pe+4] == b'PE\0\0' and unpack('H',pe+4) == (0x8664,)
opt = pe+24
imagebase, = unpack('Q',opt+24)
assert unpack('I',opt+56) == (module['size'],)
sections = []
for i in range(unpack('H',pe+6)[0]):
    off = opt+unpack('H',pe+20)[0]+40*i
    vs, rva, size, raw = unpack('4I',off+8)
    flags, = unpack('I',off+36)
    sections.append((rva, size, raw, flags))
def offset(rva):
    for addr, size, raw, _ in sections:
        if addr <= rva < addr+size:
            return raw + rva-addr
    return None
def string(rva):
    pos = offset(rva)
    if pos is None: return ''
    end = data.find(b'\0',pos,min(pos+500,len(data)))
    return data[pos:end].decode('ascii',errors='replace') if end>=0 else ''
def directory(index):
    return unpack('II',opt+112+8*index)

cv=[]
dbg, size=directory(6)
for i in range(size//28):
    db=offset(dbg)+28*i
    typ,n,_,off=unpack('4I',db+12)
    if typ==2 and data[off:off+4]==b'RSDS':
        cv.append({'guid':str(UUID(bytes_le=data[off+4:off+20])).upper(),'age':unpack('I',off+20)[0]})
assert cv==[{'guid':'B3DFA094-E482-47C4-B6E0-1A1D9A9F4D18','age':1}]
er,_=directory(0)
nc,nn,funcs,names,ids=unpack('5I',offset(er)+20)
exports={}
for i in range(nn):
    name=string(unpack('I',offset(names)+4*i)[0])
    idx=unpack('H',offset(ids)+2*i)[0]
    exports.setdefault(unpack('I',offset(funcs)+4*idx)[0],[]).append(name)
pd,b=directory(3)
func_table=list(struct.iter_unpack('<III',data[offset(pd):offset(pd)+b]))
starts=[a for a,_,_ in func_table]
def method(pc):
    i=bisect_right(starts,pc)-1
    if i>=0 and pc<func_table[i][1]: return func_table[i][0]
    return None

work=report['fully_covered_work_and_cleanup']['block02_direct_work']['born_during_work_live_at_stable_end']
all_stacks=read(here/'普通怪清理后全部分配栈.json')
assert all_stacks['etl_sha256']==report['etl_sha256'] and all_stacks['bytes']==work['bytes']
stacks=all_stacks['stacks']+report['post_hoc_unit_cadence_candidates']
frames={int(m.group(1),16) for row in stacks for s in row['stack'] if (m:=re.fullmatch(r'Game_x64h\.exe\+0x([0-9a-f]+)',s))}
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--snapshot', type=Path, action='append', default=[],
                    help='Four-seat stack JSON or JSONL recorded by the Y3 observer')
parser.add_argument('--output',type=Path)
args=parser.parse_args()
if args.snapshot and not args.output: parser.error('Provide an independent output path for a stack capture')
snapshot_frames=set()
input_hashes={}
def visit(node):
    if isinstance(node,dict):
        # The region ledger stores a dictionary of exact stack IDs to module-relative return addresses.
        if node and all(isinstance(k,str) and k.isdecimal() and isinstance(v,list) for k,v in node.items()):
            for labels in node.values():
                for label in labels:
                    match=re.fullmatch(r'Game_x64h\.exe\+0x([\da-f]+)',label) if isinstance(label,str) else None
                    if match: snapshot_frames.add((int(match.group(1),16),False))
        for i,frame in enumerate(node.get('frames',[])):
            if isinstance(frame,dict) and (frame.get('module') or '').lower()=='game_x64h.exe':
                snapshot_frames.add((int(frame['rva'],16),i==0))
        for k in ('first_pc','second_pc'):
            f=node.get(k)
            if isinstance(f,dict) and (f.get('module') or '').lower()=='game_x64h.exe':
                snapshot_frames.add((int(f['rva'],16),True))
        for name in ('stack','next_allocation_stack','frames'):
            for label in node.get(name,[]):
                match=re.fullmatch(r'Game_x64h\.exe\+0x([\da-f]+)',label) if isinstance(label,str) else None
                if match: snapshot_frames.add((int(match.group(1),16),False))
        for v in node.values(): visit(v)
    elif isinstance(node,list):
        for v in node: visit(v)
for p in args.snapshot:
    raw=p.read_bytes()
    input_hashes[p.name]=sha256(raw).hexdigest()
    if p.suffix.lower()=='.jsonl':
        for line in raw.splitlines():
            if line.strip(): visit(json.loads(line))
    else: visit(json.loads(raw))
# The top PC is sampled directly. Other PCs point just beyond the call.
requested=snapshot_frames if args.snapshot else {(r,False) for r in frames}
cover={(r,is_top):method(r if is_top else r-1) for r,is_top in sorted(requested)}
focus={a for a in cover.values() if a is not None}
registered={a:[] for a in focus}
classes={a:[] for a in focus}
# Only symbol tables in the shipped image. No use of live process memory.
exe=[(a,a+s) for a,s,_,f in sections if f & 0x20000000]
def is_code(va): return any(a<=va-imagebase<b for a,b in exe)
def col_type(va):
    r=va-imagebase
    o=offset(r)
    if o is None or o+24>len(data): return ''
    sig,_,_,t,h,selfr=unpack('6I',o)
    if sig!=1 or selfr!=r or offset(h) is None: return ''
    name=string(t+16)
    return name if name.startswith(('.?AV','.?AU')) and name.endswith('@@') else ''
def identifier(va):
    s=string(va-imagebase)
    return s if re.fullmatch(r'[A-Za-z_]\w{2,90}',s) else ''
for rva,size,raw,flags in sections:
    if flags & 0x20000000 or not flags & 0x40000000: continue
    for i,(target,) in enumerate(struct.iter_unpack('<Q',data[raw:raw+size//8*8])):
        start=target-imagebase
        if start not in focus or i<1: continue
        pos=raw+i*8
        prior=unpack('Q',pos-8)[0]
        native_name=identifier(prior)
        # Require three consecutive, independent name/function pairs, and a valid adjacent slot.
        if native_name:
            for stride in (16,32):
                for direction in (-1,1):
                    other=[pos+direction*stride*k for k in (1,2)]
                    if all(raw+8<=q<raw+size-8 and identifier(unpack('Q',q-8)[0]) and is_code(unpack('Q',q)[0]) for q in other):
                        registered[start].append({'name':native_name,'table_slot':hex(rva+pos-raw),'stride':stride})
        for idx in range(256):
            q=pos-8*(idx+1)
            if q<raw: break
            va=unpack('Q',q)[0]
            if is_code(va): continue
            typ=col_type(va)
            if typ: classes[start].append({'class':typ,'slot':idx})
            break
rows=[]
for (ret,is_top),start in cover.items():
    rows.append({'return_rva':hex(ret),'sampled_top':is_top,'function_start_rva':hex(start) if start else None,
                 'exact_export':exports.get(start,[]),'registered_table_names':registered.get(start,[]),
                 'rtti_vtable_members':classes.get(start,[])})
out={'pe_sha256':sha256(data).hexdigest(),'image_size':module['size'],'pdb_identity':cv,'export_count':nn,
     'heap_etl_sha256':report['etl_sha256'],'work_survivor_stacks':len(all_stacks['stacks']),'candidate_stacks':len(report['post_hoc_unit_cadence_candidates']),
     'candidate_frames':rows}
if args.snapshot:
    out={k:out[k] for k in ('pe_sha256','image_size','pdb_identity','export_count','candidate_frames')}
    out['snapshot_sha256']=input_hashes
(args.output or here/'普通怪堆栈映像元数据.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('frames',len(rows),'unwind',sum(x['function_start_rva'] is not None for x in rows),'exports',sum(bool(x['exact_export']) for x in rows),'tables',sum(bool(x['registered_table_names']) for x in rows),'RTTI',sum(bool(x['rtti_vtable_members']) for x in rows))
for x in rows:
    if x['exact_export'] or x['registered_table_names'] or x['rtti_vtable_members']:print(x['return_rva'],x['exact_export'][:1],x['registered_table_names'][:1],x['rtti_vtable_members'][:1])

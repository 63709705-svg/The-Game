"""Inventory room-local schema, exact capture options, and public imports by parsing only installed image files."""
import hashlib
import json
import mmap
from pathlib import Path
import struct

here=Path(__file__).resolve().parent
mem=here.parents[1]
root=mem.parent
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def inspect_pe(path):
    with path.open('rb') as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
        def u(fmt,p):return struct.unpack_from('<'+fmt,data,p)
        pe=u('I',60)[0];opt=pe+24
        assert u('H',opt)==(0x20b,)
        section=opt+u('H',pe+20)[0]
        sections=[u('8sIIIIIIHHI',section+40*i) for i in range(u('H',pe+6)[0])]
        def off(rva):
            for _,vs,va,n,pos,*_ in sections:
                if va<=rva<va+max(n,vs):return pos+rva-va
            raise ValueError(hex(rva))
        def string(rva):
            p=off(rva);return data[p:data.find(b'\0',p)].decode('ascii',errors='replace')
        def dir(i):return u('II',opt+112+8*i)
        def focused(name):return any(w in name.lower() for w in ('tracy','memory_alloc','memory_free','memalloc','memfree','memname','virtualalloc','virtualfree','virtualmemory'))
        def thunks(name,ilt,collection):
            if not ilt:return
            p=off(ilt);ordinal=0;total=0;selected=[]
            while (v:=u('Q',p)[0]):
                p+=8;total+=1
                if v>>63:
                    ordinal+=1;continue
                symbol=string(v+2)
                if focused(symbol) or 'tracy' in name.lower():selected.append(symbol)
            if selected or 'tracy' in name.lower():collection[name]=dict(import_count=total,ordinals=ordinal,matched=selected)
        imports={};delay={};exports=[]
        rva,sz=dir(1)
        if rva:
            p=off(rva)
            while any(r:=u('IIIII',p)):
                t,_,_,name,iat=r;p+=20
                thunks(string(name),t or iat,imports)
        rva,sz=dir(13)
        if rva:
            p=off(rva)
            while any(r:=u('8I',p)):
                attr,name,_,_,ilt,*_=r;p+=32
                assert attr&1
                thunks(string(name),ilt,delay)
        rva,sz=dir(0)
        if rva:
            _,_,_,_,_,_,_,nn,_,names,_=u('IIHHIIIIIII',off(rva))
            exports=[s for i in range(nn) if focused(s:=string(u('I',off(names)+4*i)[0]))]
        return dict(image=path.name,sha256=hashlib.sha256(data).hexdigest(),imports=imports,delay_imports=delay,matched_exports=exports)
def main():
    raw=[mem/'11_西北预放单位修正后十局/第二轮中断_第十局野外',
         mem/'14_营地按钮修后九局/f9f7991a96f54eb08c42a542aeea9199']
    report={}
    for room in raw:
        p=room/'performance';target=read(p/'target.json')
        rows=[json.loads(line)for line in (p/'camp_regions.jsonl').read_text(encoding='utf8').splitlines()]
        assert all(r['pid']==target['pid'] and r['creation_filetime']==target['creation_filetime'] for r in rows)
        report[target['run']]=dict(pid=target['pid'],files=sorted(a.name for a in p.iterdir() if a.is_file()),
            scan_cycles=[r['cycle'] for r in rows],outer_fields=sorted(set.union(*(set(r) for r in rows))),
            allocation_fields=sorted(set.union(*(set(v) for r in rows for v in r['private_allocations'].values()))),
            sampled_base_id_lengths=sorted({len(k) for r in rows for k in r['private_allocations']}),
            process_counter_columns=(p/'process.csv').open(encoding='utf-8-sig').readline().strip().split(','))
    late=next(root.rglob('140b191024044b52b38c0095e4a265d2/performance/solo-heap.json'))
    probe=read(late)
    path=Path(next(m['path'] for m in probe['modules_before'] if m['name']=='Game_x64h.exe'))
    peers=sorted((p for p in root.rglob('solo-heap.json') if 'performance' in p.parts and '回营内存' in p.parts),key=str)
    captures={}
    for p in peers+[late]:
        d=read(p)
        if 'run' not in d:continue
        r=d['run']
        captures[r]=dict(pid=d['pid'],selected=d.get('selected'),stack_opcodes=d.get('stack_opcodes'),
                         events_lost=d.get('events_lost'),status=d.get('status'))
    result=dict(nine=report,archived_solo_heap_selection=captures,
                installed_images=[inspect_pe(path),inspect_pe(path.with_name('tracy_x64h.dll'))])
    (here/'九局字段与原生采集入口.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    for b in result['installed_images']:
        print(b['image'],[(k,len(v['matched']))for k,v in b['imports'].items() if 'tracy' in k.lower()],len(b['matched_exports']))
if __name__=='__main__':main()

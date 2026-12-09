"""Rank observed late-wave heap requests and attach exact PE table evidence for callers."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import subprocess
import sys

OUT=Path(__file__).resolve().parent


def main(folder):
    cap=(16580608,33554432,1048576)
    stacks=json.loads((folder/'同次每笔分配栈索引.json').read_text('utf8'))
    groups={}
    with (folder/'同次每笔存留分配.csv').open(encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            key=int(row['capacity_B']),row['stack_id']
            g=groups.setdefault(key,dict(blocks=0,requested_B=0,on_new_pages_B=0,threads=defaultdict(int)))
            size=int(row['size_B']);g['blocks']+=1;g['requested_B']+=size
            g['on_new_pages_B']+=int(row['observed_new_page_B'] or 0)
            g['threads'][row['tid']]+=size
    chosen=set()
    for c in cap:
        candidates=[(k,g) for k,g in groups.items() if k[0]==c]
        for field in ('requested_B','blocks','on_new_pages_B'):
            chosen.update(k for k,g in sorted(candidates,key=lambda x:x[1][field],reverse=True)[:12] if g[field])
    rows=[dict(capacity_B=c,stack_id=s,**groups[c,s],stack=stacks[s]) for c,s in
          sorted(chosen,key=lambda k:(k[0],-groups[k]['requested_B']))]
    outfile=folder/'自然晚潮按容量和新增页选取的主要栈.json'
    outfile.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n','utf8')
    symbols=folder/'自然晚潮主要申请栈映像元数据.json'
    cmd=[sys.executable,'-B',str(OUT.parent/'复核普通怪堆栈符号.py'),'--snapshot',str(outfile),'--output',str(symbols)]
    done=subprocess.run(cmd,capture_output=True)
    if done.returncode:raise RuntimeError(done.stderr.decode('utf8','replace')[-2000:])
    by={int(r['return_rva'],16):r for r in json.loads(symbols.read_text('utf8'))['candidate_frames']}
    named=[]
    for r in rows:
        hit=[]
        for frame in r['stack']:
            if not frame.startswith('Game_x64h.exe+'):continue
            offset=int(frame.split('+')[1],16)
            row=by.get(offset)
            if row:
                names=sorted({c['class'] for c in row['rtti_vtable_members']})
                registered=sorted({c['name'] for c in row['registered_table_names']})
                if names or registered or row['exact_export']:
                    hit.append(dict(return_rva=hex(offset),rtti_classes=names,registered=registered,export=row['exact_export']))
        named.append(dict(**r, exact_game_names=hit))
    (folder/'自然晚潮主要存留块与组件.json').write_text(json.dumps(named,ensure_ascii=False,indent=2)+'\n','utf8')
    for r in sorted(named,key=lambda r:-r['on_new_pages_B'])[:8]:
        print(r['capacity_B'],r['requested_B'],r['on_new_pages_B'],r['stack_id'],
              [[s[:95] for s in z['rtti_classes'][:2]] for z in r['exact_game_names'][:3]])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('folder',type=Path)
    main(parser.parse_args().folder)

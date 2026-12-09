"""Summarize RTTI-identified showroom/text/mesh stacks across the listener-fixed control and candidate."""
from collections import Counter
from pathlib import Path
import argparse
import hashlib
import json
import re
import subprocess
import sys

here=Path(__file__).resolve().parent
def load(p):return json.loads(p.read_text(encoding='utf8'))

def main(candidate):
    root=here.parent
    candidate=candidate.resolve()
    control=root/'修后解析'
    mapping=here/'三类原生路径映像元数据.json'
    collect=['回营直接扩堆指令栈.json','稳定窗存留分配栈.json']
    files=[(d/name) for d in (control,candidate) for name in collect]
    args=[sys.executable,root.parent/'复核普通怪堆栈符号.py']
    for p in files:args.extend(['--snapshot',p])
    args.extend(['--output',mapping])
    subprocess.run(args,check=True,stdout=subprocess.DEVNULL)
    pe=load(mapping)
    pe['snapshot_sha256']={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    mapping.write_text(json.dumps(pe,ensure_ascii=False,indent=2),encoding='utf8')
    metadata={r['return_rva']:{e['class'] for e in r['rtti_vtable_members']} for r in pe['candidate_frames']}
    classes=['.?AVUIShowRoomElement@Messiah@@','.?AVUITextElement@Messiah@@','.?AVMeshResource@Messiah@@']
    def roles(stack):
        all_types=set().union(*[metadata.get(f[14:],set()) for f in stack if f.startswith('Game_x64h.exe+')])
        return [s.split('@')[0][4:] for s in classes if s in all_types]
    rows=[];signature_sets=[]
    for d in (control,candidate):
        h=load(d/collect[0]);alive=load(d/collect[1]);r=load(d/'实际回营与存留分解.json')
        assert pe['pe_sha256']==h['real_pe_sha256']
        stacks={s['id']:s['frames'] for s in h['stacks']}
        commits=Counter();counts=Counter();retained=Counter()
        assert all(e['coverage']=='exact' for e in h['events'] if e['op']==37)
        for e in h['events']:
            if e['op']!=37:continue
            for cls in roles(stacks[e['stack_id']]) or ['other']:
                commits[cls]+=e['size_B'];counts[cls]+=1
        for s in alive:
            for cls in roles(s['stack']) or ['other']:
                retained[cls]+=s['bytes']
        signatures=Counter()
        for s in alive:
            if s['stack']!=['unknown']:signatures[tuple(s['stack'])]+=s['bytes']
        signature_sets.append(signatures)
        rows.append(dict(run=h['run'],direct_commit_B=dict(commits),direct_commit_events=dict(counts),
            stable_B=dict(retained),retained_B=r['retained_B'],private_B=r['median_difference_B'],
            project_portrait_rebinds=sum(label=='portrait_unit' for _,_,label in r['native_calls'])))
    assert rows[0]['direct_commit_B'].get('UIShowRoomElement')==344064
    intersection=Counter()
    for stack,bytes_ in (signature_sets[0]&signature_sets[1]).items():
        for cls in roles(stack) or ['other']:intersection[cls]+=bytes_
    out=here/'展示模型重绑与复用对比.json'
    out.write_text(json.dumps({'arms':rows,'matched_complete_stacks_minimum_B':intersection},ensure_ascii=False,indent=2),encoding='utf8')
    for row in rows:print(row)
    print('identical full stack byte minima by class',intersection)

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('candidate_analysis',type=Path);main(cli.parse_args().candidate_analysis)

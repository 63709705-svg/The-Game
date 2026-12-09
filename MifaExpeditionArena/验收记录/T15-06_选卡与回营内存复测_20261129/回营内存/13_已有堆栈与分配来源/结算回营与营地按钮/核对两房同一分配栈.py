"""Match only exact complete stacks and published PE unwind/table/RTTI metadata."""
from collections import Counter
import hashlib
import json
from pathlib import Path

here=Path(__file__).resolve().parent
def load(p):return json.loads(p.read_text(encoding='utf-8'))
def tag(row):
    return list(dict.fromkeys([x['name'] for x in row['registered_table_names']]
                +[x['class'] for x in row['rtti_vtable_members']]))
def main():
    metapath=here/'回营堆指令与映像元数据.json'
    pe=load(metapath)
    meta={r['return_rva']:tag(r) for r in pe['candidate_frames']}
    def names(stack):
        return [{'frame':f,'names':meta.get(f.split('+')[1])} for f in stack if f.startswith('Game_x64h.exe+')
                and meta.get(f.split('+')[1])]
    dirs=[here/'修前解析',here/'修后解析']
    proofs={};details=[];sets=[]
    for d in dirs:
        paths=[d/'回营直接扩堆指令栈.json',d/'稳定窗存留分配栈.json']
        for p in paths:proofs[p.relative_to(here).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
        exp,stable=map(load,paths)
        by_id={s['id']:s['frames'] for s in exp['stacks']}
        commits=[{'stack_id':sid,'bytes':sum(r['size_B'] for r in exp['events'] if r.get('stack_id')==sid),
                  'native_spans':sorted({r['native_window'] for r in exp['events'] if r.get('stack_id')==sid}),
                  'mapped_frames':names(chain)} for sid,chain in by_id.items()]
        totals=Counter()
        for s in stable:
            if s['stack']!=['unknown']:totals[tuple(s['stack'])]+=s['bytes']
        sets.append(totals)
        bindings={}
        for s in stable:
            if s['window'].startswith('bind_'):
                chain=tuple(s['stack'])
                group=bindings.setdefault(chain,{'sum_B':0,'blocks':0,'actions':[],'mapped_frames':names(chain)})
                group['sum_B']+=s['bytes'];group['blocks']+=s['blocks'];group['actions'].append(s['window'])
        details.append({'arm':d.name,'direct_commit':commits,'bind_stacks':[dict(stack=k,**v) for k,v in bindings.items()]})
    common=sets[0]&sets[1]
    # All four inputs have two repeated basenames. Preserve the full set of relative input paths.
    pe['snapshot_sha256']=proofs
    metapath.write_text(json.dumps(pe,ensure_ascii=False,indent=2),encoding='utf-8')
    report={'input_sha256':proofs,'pe_sha256':pe['pe_sha256'],'arms':details,
            'stable_bytes_matched_by_exact_full_stack_minimum':sum(common.values()),
            'largest_common':[dict(before_B=sets[0][s],after_B=sets[1][s],mapped_frames=names(s),stack=s)
                              for s,_ in common.most_common(15)]}
    (here/'两房同栈分配与引擎类型.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    for arm in report['arms']:
        print(arm['arm'],'binding',[(v['sum_B'],v['blocks'],len(v['actions']),[f['names'][0][:75] for f in v['mapped_frames'][:3]]) for v in arm['bind_stacks']])
        for g in arm['direct_commit']:print(g['bytes'],[f['names'][0][:90] for f in g['mapped_frames'][:5]])
    print('sum of minimums of matching complete stacks',sum(common.values()))
    for g in report['largest_common'][:5]:print(g['before_B'],g['after_B'],[r['names'][0][:85] for r in g['mapped_frames'][:5]])

if __name__=='__main__':main()

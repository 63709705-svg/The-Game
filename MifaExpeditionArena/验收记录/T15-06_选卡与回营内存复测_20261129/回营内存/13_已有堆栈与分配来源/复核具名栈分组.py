from collections import defaultdict
from pathlib import Path
from hashlib import sha256
import csv
import json
here=Path(__file__).resolve().parent
def read(name): return json.loads((here/name).read_text(encoding='utf-8-sig'))
orig=read('普通怪清理后全部分配栈.json')
frames={'Game_x64h.exe+'+r['return_rva']:r for r in read('普通怪堆栈映像元数据.json')['candidate_frames']}
types={'FovSystem':'FovSystem@framecore','SkeletonComponent':'SkeletonComponent@Messiah','PhysX':'physx@@','Python timer callback':'py_timer_callback'}
groups=[]
for label,pattern in types.items():
    hits=[]
    for stack in orig['stacks']:
        for pc in stack['stack']:
            info=frames.get(pc)
            if info and info['rtti_vtable_members'] and all(pattern in k['class'] for k in info['rtti_vtable_members']):
                hits.append(stack)
                break
    groups.append({'stack_tag':label,'distinct_stacks':len(hits),'blocks_after':sum(r['blocks'] for r in hits),
                   'bytes_after':sum(r['bytes'] for r in hits),'blocks_at_end':sum(r['at_trace_end_blocks'] for r in hits),
                   'bytes_at_end':sum(r['at_trace_end_bytes'] for r in hits)})
with (here/'清理后堆块与具名栈.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(groups[0]));w.writeheader();w.writerows(groups)
for r in groups: print(r)

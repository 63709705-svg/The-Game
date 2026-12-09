"""Replay the complete Windows heap recording and retain every stack from the work cohort."""
from functools import partial
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
project = next(p for p in here.parents if (p/'playtest_assets'/'heap_etl_report.py').is_file())
sys.path.insert(0,str(project/'playtest_assets'))
import heap_etl_report as reader

folder = next((project/'验收记录').glob('*/结算内存/07_单进程堆短测/02_原生压缩完整窗口'))
perf=folder/'performance'
reference=json.loads((perf/'solo-heap-report.json').read_text(encoding='utf-8-sig'))
meta=json.loads((perf/'solo-heap.json').read_text(encoding='utf-8-sig'))
reader.summarize = partial(reader.summarize,top=100000)
result=reader.report(perf/'solo-heap.etl',meta,next(folder.glob('lua_player01_*.log')))
work='block02_direct_work'
stable=result['fully_covered_work_and_cleanup'][work]['born_during_work_live_at_stable_end']
finish=result['trace_end_by_birth_phase'][work]
assert (stable['blocks'],stable['bytes'])==(5336,698201)
assert result['etl_sha256']==reference['etl_sha256']
assert sum(s['bytes'] for s in stable['top'])==stable['bytes']
assert sum(s['blocks'] for s in stable['top'])==stable['blocks']
end={tuple(s['stack']):s for s in finish['top']}
retained=[]
for s in stable['top']:
    later=end.get(tuple(s['stack']),{})
    retained.append(dict(**s,at_trace_end_bytes=later.get('bytes',0),at_trace_end_blocks=later.get('blocks',0)))
out={'pid':meta['pid'],'etl_sha256':result['etl_sha256'],'blocks':stable['blocks'],'bytes':stable['bytes'],
     'trace_end_bytes':finish['bytes'],'trace_end_blocks':finish['blocks'],'stacks':retained}
(here/'普通怪清理后全部分配栈.json').write_text(json.dumps(out,ensure_ascii=False,indent=1)+'\n',encoding='utf-8')
print('work-born survivors',len(retained),stable['blocks'],stable['bytes'],finish['blocks'],finish['bytes'])

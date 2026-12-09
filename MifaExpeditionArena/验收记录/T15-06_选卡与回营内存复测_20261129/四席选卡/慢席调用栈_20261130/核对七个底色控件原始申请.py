"""Recount the seven measured 40 by 40 text controls in each original field window."""
from pathlib import Path
import hashlib
import json

folder = Path(__file__).resolve().parent
source = folder.parents[1] / '回营内存/13_已有堆栈与分配来源/同值卡面更新复测/每次开牌31笔申请与扩堆控件对应.json'
old = json.loads(source.read_text(encoding='utf-8-sig'))
expected = [7, 11, 12, 17, 18, 23, 24]
report = {'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(), 'windows': []}
for run in old:
    for level in ('25', '26'):
        rows = [r for r in run['menus'] if r['level'] == level]
        selected = [r for r in rows if r['family'] == '卡面' and r['design_dimensions'] == [40, 40]]
        assert len(rows) == 31
        assert [r['ordinal'] for r in selected] == expected
        assert all(r['heap_B'] == 6747 and r['pixel_dimensions'] == [41, 41] for r in selected)
        report['windows'].append({'run': run['run'], 'level': level,
            'controls': [{k:r[k] for k in ('ordinal', 'control', 'heap_B', 'pixel_dimensions', 'qpc', 'tid')} for r in selected],
            'bytes':sum(r['heap_B'] for r in selected)})
assert len(report['windows']) == 4
(folder/'两场四窗七块底色的逐笔原值.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print([r['bytes'] for r in report['windows']])

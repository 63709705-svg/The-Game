"""Replay the actual old and candidate Lua views against an explicitly modeled widget tree."""
import hashlib
import json
from pathlib import Path
import runpy

here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'header.project').is_file())
scripts=project/'maps/EntryMap/script'
heap=here.parents[2]/'回营内存'/'13_已有堆栈与分配来源'
runtime=runpy.run_path(str(heap/'同值卡面更新复测'/'复算两版实际卡序写入.py'))
capture=json.loads(next((heap/'单局自然晚潮分配').glob('*/performance/solo-heap.json')).read_text(encoding='utf8'))
engine,=[m for m in capture['modules_before'] if m['name']=='Game_x64h.exe']
dll=Path(engine['path']).with_name('lua54.dll')
result={}
for version,source in [('before',here.parent/'最终两行卡面入场源码/mifa_choice_view.lua'),
                       ('after',here/'mifa_choice_view.lua')]:
    code='local candidate='+('true' if version=='after' else 'false')+'\n'
    for name,file in [('mifa_spell_build',scripts/'mifa_spell_build.lua'),('mifa_spell_icons',scripts/'mifa_spell_icons.lua'),
                      ('mifa_choice_view',source)]:
        literal=runtime['lua_literal'](file.read_text(encoding='utf8'))
        code+=f"package.preload.{name}=assert(load({literal},'@{name}'))\n"
    reply=runtime['decode'](code+(here/'回放父节点显隐.lua').read_text(encoding='utf8'),dll)
    rows=[list(map(int,line.split(','))) for line in reply.splitlines()]
    assert len(rows)==20
    result[version]={'sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'rows':rows,
        'columns':['seat','menu','open_visible_calls','close_visible_calls','open_position_calls','width','height','clicked_position']}
result['environment']='installed Y3 Lua 5.4, native UI operations modeled by a parent-aware test harness'
(here/'模拟显隐命中与位置.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8')

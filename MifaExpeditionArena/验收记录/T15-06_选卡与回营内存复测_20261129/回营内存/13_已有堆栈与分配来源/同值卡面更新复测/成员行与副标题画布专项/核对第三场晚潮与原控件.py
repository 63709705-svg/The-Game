"""Compare both original real menus with the two-centre-line candidate, keeping every actual request."""
from collections import Counter
import csv
import json
from pathlib import Path
import runpy
import sys

OUT=Path(__file__).resolve().parent
FIX=OUT.parent
BEFORE=FIX.parent/'单局自然晚潮分配'
scripts=runpy.run_path(str(FIX/'复算前后两次开牌与同窗申请.py'))
geo=runpy.run_path(str(FIX/'逐控件分解开牌申请和扩堆.py'))
load=scripts['load']
config=load(OUT/'成员状态与极限文案回放.json')
assert config['samples'][0]['subtitle_BeforeAfter']==[804,368] and config['samples'][0]['members_BeforeAfter']==[845,240]
first=next(p for p in BEFORE.iterdir() if p.is_dir() and (p/'performance/target.json').is_file())
previous=next(p for p in FIX.iterdir() if p.is_dir() and (p/'performance/target.json').is_file())
this=Path(sys.argv[1])
reference=load(BEFORE/'自然晚潮逐笔真实扩堆调用栈.json')
inputs=[(first,BEFORE,'自然晚潮逐笔真实扩堆调用栈.json',reference),
        (previous,FIX,'修后自然晚潮逐笔真实扩堆调用栈.json',reference),
        (this,OUT,'画布候选实际扩堆.json',reference)]
duration=min(scripts['compare'](*v) for v in inputs)
results=[]
for j,params in enumerate(inputs):
    source,metrics,commits,_=params
    sample=scripts['compare'](*params,common_duration=duration)
    coverage=sample['coverage']['meta']
    with (metrics/'扩堆同栈请求逐笔申请.csv').open(encoding='utf-8-sig',newline='') as f:
        arrivals=[r for r in csv.DictReader(f) if r['kind']=='heap_expand_game_stack_2']
    geometry=geo['geometry']()
    if j==2:
        new_widths={'队伍等级副标题':368,'队伍成员':240}
        geometry=[(family,name,new_widths.get(name,width),height) for family,name,width,height in geometry]
    for level,card in sample['menus'].items():
        if not card['fully_in_trace']:continue
        qpc=card['first_choice_qpc_s']
        hz=load(metrics/commits)['header']['qpc_frequency_hz']
        block=sorted((r for r in arrivals if abs(int(r['qpc'])/hz-qpc)<=.2),key=lambda r:int(r['qpc']))
        observed=[int(r['size_B']) for r in block]
        predicted=[4*((w*1033)//1080+3)*((h*1033)//1080+3)+23 for family,name,w,h in geometry]
        positions=[]
        for i,((family,name,width,height),size) in enumerate(zip(geometry,predicted)):
            if name in ('队伍等级副标题','队伍成员'):
                positions.append(dict(name=name,geometry=[width,height],expected_heap_B=size,
                        expected_ordinal=i+1,matching_ordinals=[k+1 for k,b in enumerate(observed) if b==size],
                        expected_at_position=(i<len(observed) and observed[i]==size)))
        card.update(observed_heap_B=observed,predicted_heap_B=predicted,whole_31_in_expected_order=observed==predicted,
                    target_controls=positions,sum_heap_requested_B=sum(observed),
                    returned_by_trace_end=sum(bool(r['ended_qpc']) for r in block))
    if j==2 and all(c.get('whole_31_in_expected_order') for c in sample['menus'].values()):
        evidence=geo['run'](source,metrics,load(metrics/commits),sample,center_widths=new_widths)
        (OUT/'候选逐控件申请与真实扩堆.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n','utf8')
    results.append(sample)
(OUT/'三场同拍开牌及等长原生窗口.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n','utf8')
for r in results:print(r['run'],[(l,c.get('whole_31_in_expected_order'),c.get('sum_heap_requested_B'),c.get('target_controls')) for l,c in r['menus'].items()])


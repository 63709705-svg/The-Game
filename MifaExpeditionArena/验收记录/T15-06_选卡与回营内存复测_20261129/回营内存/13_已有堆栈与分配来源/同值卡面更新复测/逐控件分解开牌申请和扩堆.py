"""Match the ordered render buffers to panel/HUD geometry and independently bracket heap expansion requests."""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import sys
from math import floor

OUT=Path(__file__).resolve().parent
BEFORE=OUT.parent/'单局自然晚潮分配'
PROJECT=next(p for p in OUT.parents if (p/'playtest_assets'/'heap_etl_report.py').is_file())
sys.path.insert(0,str(PROJECT/'playtest_assets'))
import heap_etl_report as etw


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def geometry():
    sequence=[]
    def add(family,name,width,height):
        sequence.append((family,name,width,height))
    add('经验面板','经验数值',143,40)
    add('经验面板','两术式、一项已调律的构筑行',466,42)
    add('灵屑','本次拾取经验的飘字',170,46)
    add('经验面板','队伍等级',165,40)
    add('经验面板','经验数值',143,40)
    add('经验面板','两术式、一项已调律的构筑行',466,42)
    add('卡面','背景',40,40)
    add('卡面','选择升级标题',360,54)
    add('卡面','倒计时',168,42)
    add('卡面','队伍等级副标题',804,42)
    for n in range(1,4):
        add('卡面',f'卡{n}背景',40,40)
        add('卡面',f'卡{n}边线',40,40)
        if n==3:
            add('卡面','卡3 UG_006字形',64,54)
        for role,w,h in [('标题',135,48),('说明',252,42),('预览',259,42),('选择',123,42)]:
            add('卡面',f'卡{n}{role}',w,h)
    add('卡面','队伍成员',845,42)
    add('远征时钟','暂停时间',310,42)
    assert len(sequence)==31
    return sequence


def run(source,metrics,commits,compare,center_widths=None):
    assert source.name==compare['run']==commits['run']
    with (source/'performance/process.csv').open(encoding='utf-8-sig',newline='') as f:
        process=list(csv.DictReader(f))
    dims=load(PROJECT/'maps/EntryMap/ui/ui_config.json')['design_resolution']['items']
    assert dims==[1920,1080]
    with (metrics/'扩堆同栈请求逐笔申请.csv').open(encoding='utf-8-sig',newline='') as f:
        traced={ (int(v['qpc']),int(v['tid'])):v for v in csv.DictReader(f) }
    render={}
    geometry_sequence=geometry()
    if center_widths:
        geometry_sequence=[(family,name,center_widths.get(name,width),height)
                           for family,name,width,height in geometry_sequence]
    for level,menu in compare['menus'].items():
        assert menu['fully_in_trace']
        center=menu['first_choice_qpc_s']
        sample=min(process,key=lambda s:abs(float(s['qpc_s'])-center))
        width,height=int(sample['client_w']),int(sample['client_h'])
        assert width==1902 and height==1033
        hz=commits['header']['qpc_frequency_hz']
        used=sorted((key,v) for key,v in traced.items() if v['kind']=='heap_expand_game_stack_2' and abs(key[0]/hz-center)<=.2)
        for i,((key,row),(family,role,w,h)) in enumerate(zip(used,geometry_sequence,strict=True),1):
            pw,ph=(floor(n*height/dims[1])+3 for n in (w,h))
            size=4*pw*ph+23
            assert int(row['size_B'])==size,(level,i,size,row['size_B'])
            render[key]=dict(level=level,ordinal=i,family=family,control=role,design_dimensions=[w,h],
                             client_dimensions=[width,height],pixel_dimensions=[pw,ph],heap_B=size,
                             relative_ms=round((key[0]/hz-center)*1000,4),qpc=key[0],tid=key[1])
    salt=bytes.fromhex(commits['run'])
    commits_by_key={(r['qpc'],r['tid']):r.copy() for r in commits['events']}
    by_tid=defaultdict(list)
    for clock,tid in commits_by_key:by_tid[tid].append(clock)
    for ticks in by_tid.values():ticks.sort()
    cls={s['id']:s for s in commits['stacks']}
    found={}
    candidates={}
    def replay(event):
        hd=event.header
        if hd.pid!=commits['pid'] or hd.tid not in by_tid or bytes(hd.provider)!=etw.HEAP:
            return
        op=hd.descriptor_other[3]
        key=hd.qpc,hd.tid
        if op==37 and key in commits_by_key:
            heap,size,base=etw.payload_fields(event,op)
            source_ev=commits_by_key[key]
            assert size==source_ev['size_B']
            assert hashlib.blake2s(heap.to_bytes(8,'little'),key=salt,digest_size=12).hexdigest()==source_ev['heap_token']
            found[key]=(heap,(base+4095)//4096*4096,size)
        if op not in (33,34):
            return
        k=bisect_right(by_tid[hd.tid],hd.qpc)-1
        if k<0:return
        previous=(by_tid[hd.tid][k],hd.tid)
        if hd.qpc-previous[0]>hz//500 or previous not in found:return
        heap,commit_begin,commit_size=found[previous]
        fields=etw.payload_fields(event,op)
        if fields[0]!=heap:return
        addr,size=(fields[2],fields[1]) if op==33 else (fields[1],fields[3])
        if not addr:return
        keep=candidates.setdefault(previous,[])
        if keep and hd.qpc>keep[0]['first_qpc']:return
        named=traced.get(key)
        assert not named or int(named['size_B'])==size
        overlap=max(0,min(addr+size,commit_begin+commit_size)-max(addr,commit_begin))
        keep.append(dict(first_qpc=key[0],op=op,requested_B=size,
               delay_us=round((key[0]-previous[0])*1e6/hz,2),requested_on_added_pages_B=overlap,
               allocation_start_from_commit_boundary_B=addr-commit_begin,
               reference_family=named['kind'] if named else None,control_in_menu=render.get(key)))
    head=etw.read_etl(source/'performance/solo-heap.etl',replay)
    assert head==commits['header'] and len(found)==len(commits_by_key)
    result=[]
    for key,c in sorted(commits_by_key.items()):
        c['first_same_thread_heap_successful_request_within_2ms']=candidates.get(key,[])
        c['exactly_one_first_event']=len(candidates.get(key,[]))==1
        direct=cls[c['stack_id']]['frames']
        c['has_reference_cocos_inner_frames']=all(f'Game_x64h.exe+{v}' in direct for v in ('0xefd779','0xa182a4','0xa17e85','0x6ae7b8','0x4b70d8'))
        result.append(c)
    return dict(run=source.name,pid=commits['pid'],menus=list(render.values()),expand_linkage=result)


if __name__=='__main__':
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('pre',type=Path);args.add_argument('post',type=Path)
    ns=args.parse_args()
    pair=load(OUT/'两场同一原生开牌及等长实测窗口.json')
    folders=[(ns.pre,BEFORE,'自然晚潮逐笔真实扩堆调用栈.json'),(ns.post,OUT,'修后自然晚潮逐笔真实扩堆调用栈.json')]
    result=[run(src,folder,load(folder/name),measurement) for (src,folder,name),measurement in zip(folders,pair,strict=True)]
    (OUT/'每次开牌31笔申请与扩堆控件对应.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n','utf8')
    for case in result:
        print(case['run'],len(case['menus']),len(case['expand_linkage']))


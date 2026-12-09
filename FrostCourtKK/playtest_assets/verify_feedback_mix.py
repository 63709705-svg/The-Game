"""Independently compare the two spell waves and each owner's native audio receipts."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

def parse(path):
    result=[]
    for line in path.read_text(encoding='utf-8-sig',errors='replace').splitlines():
        if '[MIFA]' in line:
            event=dict(re.findall(r'(\w+)=([^\s]+)',line.partition('[MIFA]')[2]))
            if 'event' in event: result.append(event)
    return result

def items(events,name):
    return [e for e in events if e['event']==name]

def single(events,name,**values):
    found=[e for e in items(events,name) if all(e.get(k)==v for k,v in values.items())]
    assert len(found)==1,(name,values,len(found))
    return found[0]

def wave(events,mode):
    begin=single(events,'FEEDBACK_DENSITY',level=mode)
    end=single(events,'ART_SPELL_WAVE',density=mode)
    block=events[events.index(begin):events.index(end)]
    areas=items(block,'AREA_CAST')
    assert Counter(e['spell'] for e in areas)=={'SP_007':4,'SP_013':4}
    layout=[]
    for e in areas:
        ps=[p for p in items(block,'AREA_PULSE') if p['id']==e['id']]
        expected=3 if e['spell']=='SP_013' else 1
        assert sorted(int(p['pulse']) for p in ps)==list(range(1,expected+1))
        layout.append((e['spell'],e['source'],e['level'],e['x'],e['y'],e['radius'],e['trigger'],e['damage'],e['element1'],expected))
    flights=items(block,'CAST_COMMITTED')
    assert {x['source'] for x in flights}==set('1234')
    children=[x for x in flights if int(x['generation'])==1]
    split=single(block,'ORB_SPLIT')
    assert len(children)==int(split['count']) and all(x['parent']==split['parent'] for x in children)
    assert any(x['source']=='1' and x['shot']=='2' for x in flights)
    amounts={}
    health=[]
    for i,targetkey in [(1,'primary'),(2,'nearby')]:
        target=end[targetkey]
        dam=[e for e in items(block,'DAMAGE_APPLIED') if e['target']==target]
        assert dam and len({d['key'] for d in dam})==len(dam)
        previous=float(end['before'+str(i)])
        details=Counter()
        for d in dam:
            assert abs(float(d['before'])-previous)<.03,(target,d,previous)
            previous=float(d['actual'])
            details[(d['kind'],d['source'],d['spell'],d['amount'])]+=1
        assert abs(previous-float(end['after'+str(i)]))<.03
        amounts[targetkey]=sorted((list(k),v) for k,v in details.items())
        health.append(round(float(end['before'+str(i)])-float(end['after'+str(i)]),3))
    hits=sum(int(e['hits']) for e in items(block,'AREA_END'))
    assert hits==int(end['hits']) and len(items(block,'AREA_PULSE'))==int(end['pulses'])
    return {'范围与相性':sorted(layout),'每种实扣伤害次数':amounts,'目标生命差':health,
            '地面命中':hits,'脉冲':int(end['pulses']),'灼烧实例':int(end['burns']),'减速实例':int(end['slows']),
            '父子弹代数和数量':sorted(Counter(int(s['generation']) for s in flights).items())}

def client(events,id):
    assert events and {int(e['client']) for e in events}=={id}
    full,low=[wave(events,mode) for mode in ('full','low')]
    assert all(full[k]==low[k] for k in full if k!='目标生命差') and all(abs(a-b)<.01 for a,b in zip(full['目标生命差'],low['目标生命差']))
    assert full['灼烧实例'] and full['减速实例']
    assert any(e.get('reason')=='clear' for e in items(events,'ELEMENT_KNOCK'))
    mix=single(events,'ART_MIX')
    assert int(mix['hidden'])>0 and int(mix['suppressed'])>0 and int(mix['badges'])==4
    aud=items(events,'FEEDBACK_AUDIO')
    assert aud and all(int(e['viewer'])==id and e['native']=='1' and e['path'] in ('3d','2d') for e in aud)
    assert max(map(lambda e:int(e['ordinary']),aud))==2 and max(map(lambda e:int(e['loops']),aud))==1
    active_loops=set()
    critical={}
    for e in events:
        ev=e['event']
        if ev=='FEEDBACK_AUDIO':
            if e['bus']=='loop':
                assert not active_loops
                active_loops.add(e['token'])
            if e['kind'] in ('rescue_wait','rescue_done','barrage'):
                assert not active_loops and e['ordinary']=='0'
                stops=[s['kind'] for s in items(events,'FEEDBACK_STOP') if s['frame']==e['frame'] and s['reason']=='priority']
                critical[e['kind']]={'控制拍':int(e['frame']),'战斗拍':int(e['tick']),'原生播放号':int(e['sound']),'让位':stops}
        if ev=='FEEDBACK_STOP' and e['bus']=='loop':
            assert e['token'] in active_loops
            active_loops.remove(e['token'])
        if ev=='FEEDBACK_CLEAR': assert not active_loops
    assert not active_loops and {'rescue_wait','rescue_done','barrage'}<=set(critical)
    assert 'vortex' in critical['rescue_wait']['让位'] and 'vortex' in critical['barrage']['让位']
    assert critical['rescue_done']['战斗拍']==int(single(events,'RESCUE_COMPLETE')['tick'])
    assert any(e['tick']==str(critical['barrage']['战斗拍']) for e in items(events,'BOSS_WARN'))
    confirmed=[e for e in items(events,'CHOICE_INPUT_SYNC') if e.get('accepted')=='1' and e.get('origin')=='ui']
    assert {int(e['source']) for e in confirmed}=={1,2,3,4}
    assert any(e['kind']=='result_win' for e in aud) and any(e['kind']=='choice_confirm' for e in aud)
    assert {int(e['player']) for e in items(events,'TRAINING_SAVE') if e['status']=='saved'}=={1,2,3,4}
    assert items(events,'FEEDBACK_CLEAR')[-1]['reason']=='reset'
    assert single(events,'ART_TEST_END')['failures']=='0' and not items(events,'FEEDBACK_STOP_ERROR')
    return {'完整':full,'精简':low,'本席隐藏装饰累计':int(mix['hidden']),'普通音并发峰值':2,'涡循环并发峰值':1,
        '各声音原生回执':dict(Counter(e['kind'] for e in aud)),'关键回执':critical,'停止循环后的残留':0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('logs',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    files=sorted(a.logs.glob('*.log'));assert len(files)==4
    seen={};runs=set();ref=None
    for path in files:
        events=parse(path);id=int(events[0]['client'])
        data=client(events,id);runs.update(e['run'] for e in events)
        if ref: assert ref['完整']==data['完整'] and ref['精简']==data['精简']
        ref=data
        assert id not in seen
        seen[id]={**data,'源日志':str(path.resolve()),'SHA256':hashlib.sha256(path.read_bytes()).hexdigest()}
    assert set(seen)=={1,2,3,4} and len(runs)==1
    report={'结果':'通过','run':runs.pop(),'方法':'按每波的原生DAMAGE_APPLIED目标生命链、AREA_CAST/脉冲/结束、父子弹和状态重算；按本席每条原生声音播放与停止追踪循环及关键预警。','客户端':seen}
    a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('verified all four logs, both spell densities, native audio priority and round clear')
if __name__=='__main__':main()

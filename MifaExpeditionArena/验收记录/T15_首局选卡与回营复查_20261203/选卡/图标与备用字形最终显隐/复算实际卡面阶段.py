"""Measure the card build, image updates, request and visible frame from the same seat and offer."""
from pathlib import Path
import argparse
import json
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/'playtest_assets'))
from party_soak_performance import FIELD


def measurements(room,seat,log,early,first_only=False):
    current=None
    records={}
    for line in log.open('rb'):
        if b' event=NATURAL_CARD_TRACE ' not in line or b' action=prepare_' in line:
            continue
        row={k.decode():v.decode() for k,v in FIELD.findall(line)}
        assert row['client']==seat and row['run']==room
        if first_only and int(row['round'])>1:
            break
        action=row['action']
        now=int(row['counter_ns'])
        if action=='CHOICE_INPUT_SYNC' and row['source']==seat and row['accepted']=='1':
            ident=(int(row['round']),row['batch'],row['reward'])
            span=records.get(ident)
            if span and 'touch_end' in span:
                assert row['origin']=='ui' and row['option']==span['picked']
                span['accepted_ns']=now
                if early and ident[0]==1 and ident[1]=='r1.level5':
                    break
        if action=='rebuild_begin':
            rnd,batch,reward=row['token'].split('/')
            current={'round':int(rnd),'seat':seat,'batch':batch,'reward':reward,'images':[],'rebuild_begin':now}
        if not current:
            continue
        if action in ('mode_begin','mode_end','rebuild_end','layout_begin','layout_end','layout_reused','cards_visible',
                      'touch_begin','request_begin','request_end','touch_end'):
            if action in current:
                continue
            current[action]=now
            if action=='cards_visible':
                current['options']=row['options'].split(',')
                ident=(current['round'],current['batch'],current['reward'])
                records.setdefault(ident,current)
        if action=='image_begin' and row.get('context')=='offer':
            current['images'].append({'icon':row['icon'],'start':now})
        elif action=='image_end' and row.get('context')=='offer':
            img=current['images'][-1]
            assert img['icon']==row['icon'] and 'end' not in img
            img['end']=now
        elif action=='CHOICE_INPUT_SENT' and row['source']==seat and current.get('reward')==row['reward']:
            assert row['origin']=='ui'
            current['picked']=row['option']
    required=['rebuild_begin','rebuild_end','mode_begin','mode_end','cards_visible','touch_begin','request_begin','request_end','touch_end']
    result=[]
    for span in records.values():
        if 'accepted_ns' not in span:
            continue
        assert all(k in span for k in required) and span['picked'] in [s.split(':')[0] for s in span['options']]
        def duration(a,b):return (span[b]-span[a])/1e6
        calculated={'build_to_visible_ms':duration('rebuild_begin','cards_visible'),'mode_ms':duration('mode_begin','mode_end'),
                    'image_calls':len(span['images']),'image_ms':sum(r['end']-r['start'] for r in span['images'])/1e6,
                    'request_ms':duration('request_begin','request_end'),'visible_to_touch_ms':duration('cards_visible','touch_begin')}
        assert min(calculated.values())>=0
        span.update(calculated)
        result.append(span)
    return result


def process(room,early,verify_only=False,first_only=False):
    owner=json.loads((room/'performance/seat_processes.json').read_text('utf8'))
    assert owner['run']==room.name
    rows=[r for s,p in owner['seats'].items() for r in measurements(room.name,s,room/p['log'],early,first_only)]
    if early:
        for r in rows:
            if r['round']==1 and r['batch']=='r1.level5':
                print('P'+r['seat'],r['picked'],'build/mode/images/request ms',*[r[k] for k in ('build_to_visible_ms','mode_ms','image_ms','request_ms')])
        return
    if first_only:
        for s in sorted(owner['seats']):
            measured=[r for r in rows if r['seat']==s]
            print('P'+s,len(measured),'accepted. Peaks build/mode/images/request ms',
                  *[max(r[k] for r in measured) for k in ('build_to_visible_ms','mode_ms','image_ms','request_ms')])
        return
    dest=HERE.parents[1]/room.name
    native=json.loads((dest/'选卡长帧取栈与内存原生对时.json').read_text('utf8'))
    windows=json.loads((dest/'逐局逐席原生帧时.json').read_text('utf8'))
    expected={(c['cycle'],r['seat'],r['batch'],r['reward']):r for c in windows['cycles'] for r in c['local_windows'] if not r['diagnostic_overlap']}
    eligible=[r for r in rows if (r['round'],r['seat'],r['batch'],r['reward']) in expected]
    assert len(eligible)==len(expected)
    for r in eligible:
        w=expected[r['round'],r['seat'],r['batch'],r['reward']]
        assert r['options']==w['cards'] and r['picked']==w['picked'] and abs(r['cards_visible']/1e9-w['begin'])<.000001
        r['complete_slow']=[{'duration_ms':ms,'qpc':[a,b],'after_visible_ms':(a-r['cards_visible']/1e9)*1e3,
                             'before_touch_ms':(r['touch_begin']/1e9-b)*1e3}
                            for a,b,ms in w['inside_over_150']]
    assert native['run']==room.name
    doc={'room':room.name,'windows':eligible,'by_period':{}}
    for label,first in [('cold',True),('warm',False)]:
        group=[r for r in eligible if (r['round']==1)==first]
        doc['by_period'][label]={'windows':len(group),'slow_frames':sum(len(r['complete_slow']) for r in group),
                                 'max_ms':{k:max(r[k] for r in group) for k in ('build_to_visible_ms','mode_ms','image_ms','request_ms')}}
    if not verify_only:
        (dest/'同席实际卡面同步阶段.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        md=['# 各席实际卡面同步阶段与完整慢帧','',
            '每个窗口都已在本机显示、触摸、提交，并收到同席的同步接受回执。用原生计数器核对实际埋点，换图用时为本窗口各次更换图标的时间之和。'
            '[各窗原始时间](同席实际卡面同步阶段.json) · [原生帧及相同奖励比较](首局与暖局选卡.md)','',
            '| 局次 | 实际窗口 | 完整 ≥150 ms 帧 | 最大构建至可选 ms | 最大模式构建 ms | 最大换图合计 ms | 最大请求 ms |',
            '|---|---:|---:|---:|---:|---:|---:|']
        for key,title in [('cold','首局'),('warm','后续局')]:
            info=doc['by_period'][key]
            peak=info['max_ms']
            md.append(f"| {title} | {info['windows']} | {info['slow_frames']} | {peak['build_to_visible_ms']:.4f} | "
                      f"{peak['mode_ms']:.4f} | {peak['image_ms']:.4f} | {peak['request_ms']:.4f} |")
        md.extend(['','| 席位 · 批次 | 实际提交 | 构建至可选 ms | 换图合计 ms | 请求 ms | 可选至慢帧起点 ms | 慢帧 ms | 慢帧结束至触摸 ms |',
                   '|---|---|---:|---:|---:|---:|---:|---:|'])
        for r in eligible:
            for slow in r['complete_slow']:
                md.append(f"| P{r['seat']} · {r['batch']} | {r['picked']} | {r['build_to_visible_ms']:.4f} | "
                          f"{r['image_ms']:.4f} | {r['request_ms']:.4f} | {slow['after_visible_ms']:.4f} | "
                          f"{slow['duration_ms']:.4f} | {slow['before_touch_ms']:.4f} |")
        (dest/'各席真实构建换图与慢帧.md').write_text('\n'.join(md)+'\n',encoding='utf8')
    print(doc['by_period'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('room',type=Path)
    parser.add_argument('--early',action='store_true')
    parser.add_argument('--verify-only',action='store_true')
    parser.add_argument('--first-only',action='store_true')
    args=parser.parse_args()
    process(args.room.resolve(),args.early,args.verify_only,args.first_only)

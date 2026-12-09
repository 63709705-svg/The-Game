"""按每席原始日志重建二阶段首次追踪的锁定、声音调用与实际发射。"""
import json
import re
import sys
from pathlib import Path

def inspect(log):
    rows=[]
    for line in log.read_text(encoding='utf-8-sig',errors='replace').splitlines():
        if '[MIFA] ' in line:
            rows.append(dict(re.findall(r'(\w+)=([^\s]+)',line.split('[MIFA] ',1)[1])))
    def select(evt,**fields):
        return [r for r in rows if r.get('event')==evt and all(r.get(k)==v for k,v in fields.items())]
    def one(evt,**fields):
        found=select(evt,**fields)
        assert len(found)==1,(evt,fields,len(found),log)
        return found[0]
    done=one('ART_TEST_END')
    assert done['failures']=='0' and done['owners']=='4'
    w=select('BOSS_WARN',stage='2',kind='tracking')[0]
    key,group=w['key'],w['group']
    shot=one('BOSS_FIRE',key=key,stage='2',kind='tracking')
    token='r'+w['round']+'.boss.'+group
    cue=one('FEEDBACK_AUDIO',kind='tracking',token=token)
    cue_clock=one('ART_AUDIO_CLOCK',source_event='FEEDBACK_AUDIO',kind='tracking',token=token)
    result=one('ART_TRACK_RESULT',key=key)
    t0,t1=int(w['at']),int(shot['fired'])
    assert t0==int(cue['tick'])==int(w['tick']) and t1==int(shot['tick'])==int(w['fire_at'])==t0+36
    assert result['target']==shot['target']==w['target'] and result['life']==w['life']==shot['life']
    assert not select('BOSS_WARN_CANCEL',key=key) and cue['sound']=='134299891' and cue['native']=='1'
    assert select('BOSS_PHASE',to='2')
    area_ends=select('AREA_END',round=w['round'],spell='SP_013')
    full_flight=bool(select('ART_TEST_CASE',name='tracking_four_areas_during_turn',**{'pass':'1'}))
    frames=[]
    for row in select('ART_TRACK_FRAME',key=key):
        tick=int(row['tick'])
        area=[a for a in area_ends if int(a['began'])<=tick<int(a['tick'])]
        casters=sorted({int(a['source']) for a in area})
        if full_flight or row['label'] in ('track2_lock','track2_12','track2_moved'):
            assert casters==[1,2,3,4] and row['density']=='full'
        file='art_'+done['run']+'_p'+done['client']+'_'+row['label']+'.png'
        frames.append({'标记':row['label'],'拍差':tick-t0,'生效中区域数':int(row['areas']),
                       '涡来源':casters,'玩家弹体数':int(row['shots']),'落盘原图':file if (log.parent/file).is_file() else None})
    assert [f['拍差'] for f in frames]==[0,12,28,40,49]
    for name in ('tracking_still_warning_at35','tracking36_native_fire','tracking_initial_direction','tracking_turns_to_moved_target'):
        one('ART_TEST_CASE',name=name,**{'pass':'1'})
    clocks={r['source_event']:int(r['time_ns']) for r in select('ART_TRACK_CLOCK',key=key)}
    return {'席位':int(done['client']),'房间':done['run'],'通过项':int(done['cases']),
            '实例':key,'组号':int(group),'目标':int(w['target']),'目标生命序号':int(w['life']),
            '预警拍':t0,'实际发射拍':t1,'拍差':t1-t0,'飞行取样全程四席有涡':full_flight,'起始直线长度厘米':float(w['span']),
            '碰撞半径厘米':float(w['radius']),'提示音对象':int(cue['sound']),'播放方式':cue['path'],
            '提示音调用QPC纳秒':int(cue_clock['audio_qpc_ns']),'预警与发射QPC纳秒':clocks,'画面':frames,'轨迹':result}

if __name__=='__main__':
    folder=Path(sys.argv[1])
    all_seats=[inspect(f) for f in sorted(folder.glob('lua_player*.log'))]
    assert [x['席位'] for x in all_seats]==[1,2,3,4]
    assert len({(x['房间'],x['实例'],x['预警拍'],x['实际发射拍'],x['目标'],x['目标生命序号']) for x in all_seats})==1
    (folder/'四席时序与施法.json').write_text(json.dumps(all_seats,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print([(r['席位'],r['预警拍'],r['实际发射拍'],r['拍差'],r['通过项']) for r in all_seats])

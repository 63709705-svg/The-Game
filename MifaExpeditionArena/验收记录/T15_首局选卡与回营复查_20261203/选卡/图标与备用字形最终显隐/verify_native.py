"""Read the original third-level public Tracy calls; verify the SDK and GameAPI setters actually ran."""
from pathlib import Path
import json
import sys
from collections import Counter

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]
sys.path.insert(0,str(HERE.parent/'营地可见预览候选/真实选卡短窗'))
sys.path.insert(0,str(HERE.parent))
from 复核目标短窗 import card_source_coverage,select
from 复核坐标版四席 import menu_layouts,read,save

data=read(HERE/'历史逐局显隐与慢窗.json')
slows=[];exposures={}
for label,entry in data.items():
    room=BASE/entry['room'];layouts=menu_layouts(room)
    source=read(room/'选卡长帧取栈与内存原生对时.json')
    local={(m['round'],m['seat'],m['batch']):m for m in source['all_menus']}
    for w in entry['windows']:
        prev=w['previous_same_mode']
        shape='初次该模式' if not prev else '上次全图' if set(prev['shape'])=={'I'} else '上次字形'
        shape+='→'+('本次全图' if set(w['final_shape'])=={'I'} else '本次字形')
        category=exposures.setdefault('首局' if w['round']==1 else '暖局',{}).setdefault(shape,Counter())
        mem=local[w['round'],w['seat'],w['batch']]['reserves_ge_1MiB_in_own_window']
        near=any(n*(1<<20)<=v['requested_B']<=n*(1<<20)+131072 for v in mem for n in (4,8))
        category.update(windows=1,slow=len(w['slow_frames']),windows_with_near_4_or_8_MiB=int(near))
        if not w['slow_frames']:continue
        l=layouts[w['seat'],w['round'],w['batch'],w['reward']]
        n=l['rebuild_ns']+l['rebuild_to_visible_ms']*1e6
        for a,b,ms in w['slow_frames']:
            slows.append(dict(room=label,seat=w['seat'],batch=w['batch'],ms=ms,
                         layout=l['kind'],build_to_visible_ms=l['rebuild_to_visible_ms'],
                         since_visible_ms=(a-n/1e9)*1000,frame_qpc=[a,b]))

rid='8d4e9a7616e74e3c8348066d6f438f4b'
room=BASE/rid;t=room/'P1真实目标短窗';trace=t/'p1.tracy'
menu=next(m for m in read(room/'实卡与原生帧.json')['all_menus'] if m['seat']=='1' and m['batch']=='r1.level3')
cover=card_source_coverage(room,trace,read(t/'官方相对时钟至原生QPC.json'),menu)
markers={m['action']:m['official_zone'] for m in cover['records']}
lo=markers['mode_begin']['export_start_ns']+markers['mode_begin']['export_duration_ns']
hi=markers['mode_end']['export_start_ns']
records={}
for name,file in [('set_visible',r'y3\object\scene_object\ui.lua'),('set_ui_comp_visible','=[C]')]:
    records[name]=[dict(start_ns=a,duration_ns=d) for a,d in select(trace,name,file) if lo<=a<=a+d<=hi]
assert len(records['set_visible'])==len(records['set_ui_comp_visible'])==38
assert all(v['start_ns']<=n['start_ns']<=n['start_ns']+n['duration_ns']<=v['start_ns']+v['duration_ns']
           for v,n in zip(records['set_visible'],records['set_ui_comp_visible']))
save(HERE/'三级官方调用及历史慢窗时间.json',dict(real_cold_slow=slows,history_by_actual_display=exposures,
    official=dict(room=rid,seat='1',batch=menu['batch'],cards=menu['cards'],inside_mode_ns=[lo,hi],
                  markers=cover['records'],calls=records,
                  c_boundary_total_ms=sum(v['duration_ns'] for v in records['set_ui_comp_visible'])/1e6)))
print('official_in_build',len(records['set_ui_comp_visible']),sum(v['duration_ns'] for v in records['set_ui_comp_visible'])/1e6)
for w in slows:print(w['room'],w['seat'],w['batch'],round(w['build_to_visible_ms'],4),round(w['since_visible_ms'],4))

"""Report which observed sound arms shared the same level and/or exactly ordered offers."""
from collections import defaultdict
import json
from pathlib import Path
import re
import sys


def offers(room):
    out={}
    for line in (room/'lua_player01_test_account1.log').open('rb'):
        if b' event=CHOICE_OFFER ' not in line or b' player=1 ' not in line:continue
        f={k.decode():v.decode() for k,v in re.findall(rb'\b(\w+)=([^\s]+)',line)}
        assert f['run']==room.name and f['client']=='1'
        token='/'.join([f['round'],f['batch'],f['reward']])
        assert token not in out
        out[token]=f['options'].split(',')
    return out


def measure(room):
    primary=json.loads((room/'实际开牌音交叉.json').read_text('utf-8'))
    cards=offers(room)
    assert primary['run']==room.name
    cols={'same_level':defaultdict(list),'same_ordered_offers':defaultdict(list),'same_level_and_ordered_offers':defaultdict(list)}
    for case in primary['cases']:
        token=case['token'];opts=tuple(cards[token]);level=case['level']
        row=dict(token=token,round=case['cycle'],level=level,arm=case['arm'],ordered_options=opts,
                 rebuild_to_sound_ms=case['rebuild_to_native_end_ms'],
                 selected_requests=[dict(size_B=e['extent_B'],after_card_ms=e['after_rebuild_ms'],
                     after_sound_ms=e['after_actual_audio_return_ms'],near=e['near_anchor'])
                     for e in case['signature_requests'] if e['selected_by_cold']])
        for typ,key in [('same_level',str(level)),('same_ordered_offers',','.join(opts)),('same_level_and_ordered_offers',str(level)+'/'+','.join(opts))]:
            cols[typ][key].append(row)
    return dict(run=room.name,eligible=len(primary['cases']),comparisons={k:[
        dict(key=key,observations=rows) for key,rows in values.items() if {r['arm'] for r in rows}=={'normal','delayed'}]
        for k,values in cols.items()})


if __name__=='__main__':
    room,out=map(Path,sys.argv[1:])
    d=measure(room);out.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print({k:len(v) for k,v in d['comparisons'].items()})


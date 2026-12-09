"""Extract each local player's first twelve reward menus and the genuine layout timing before cards_visible."""
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ROOM = '5707854b1277437ea52c8f065cac29ec'
SOURCE = HERE.parents[1] / 'T15_四人连续长压_20261202' / ROOM
KV = re.compile(rb'(\w+)=([^\s]+)')


def menu_sequence(seat):
    rows, timing = {}, []
    active, mode, start = None, None, None
    with (SOURCE / f'lua_player0{seat}_test_account{seat}.log').open('rb') as log:
        for line in log:
            if b'event=CHOICE_OFFER batch=r1.level13 ' in line:
                break
            if not any(word in line for word in (b'event=CHOICE_OFFER ', b'event=CHOICE_APPLIED ', b'event=NATURAL_CARD_TRACE ')):
                continue
            r = {k.decode():v.decode() for k,v in KV.findall(line)}
            if r['round'] != '1':
                continue
            event = r['event']
            if event=='CHOICE_OFFER' and int(r['player'])==seat:
                rows[r['reward']] = dict(seat=seat,batch=r['batch'],tick=int(r['tick']),reward=r['reward'],kind=r['kind'],options=r['options'])
            elif event=='CHOICE_APPLIED' and int(r['player'])==seat:
                rows[r['reward']]['picked'] = r['option']
            elif event=='NATURAL_CARD_TRACE':
                action=r['action']
                if action=='rebuild_begin':
                    active=r['token'].split('/')[2]
                elif action=='mode_begin':
                    mode=r['mode']
                    cached=r['cached']=='true'
                elif action=='layout_begin':
                    start=int(r['counter_ns'])
                elif action=='layout_end' and active in rows and start is not None:
                    timing.append(dict(seat=seat,batch=rows[active]['batch'],mode=mode,cached=cached,
                                       start_ns=start,end_ns=int(r['counter_ns'])))
                elif action=='cards_visible' and active in rows:
                    rows[active]['mode']=mode
                    rows[active]['visible_ns']=int(r['counter_ns'])
    for row in rows.values():
        assert row['picked'] in row['options'].split(',') and 'mode' in row
    return list(rows.values()),timing


if __name__=='__main__':
    offers, markers = [], []
    for seat in range(1,5):
        rows, times = menu_sequence(seat)
        offers.extend(rows)
        markers.extend(times)
    (HERE/'首局实机卡序与布局.json').write_text(json.dumps(dict(room=ROOM,offers=offers,layout=markers), ensure_ascii=False,indent=2)+'\n','utf8')
    with (HERE/'offers.tsv').open('w',encoding='utf8') as dest:
        for row in offers:
            print(*(row[k] for k in ('seat','batch','tick','reward','mode','options','picked')),sep='\t',file=dest)
    print('offers',len(offers),'layouts',len(markers))

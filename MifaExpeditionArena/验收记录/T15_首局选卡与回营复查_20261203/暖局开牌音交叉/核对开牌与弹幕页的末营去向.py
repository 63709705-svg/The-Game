"""Join specific menu and independently selected barrage source operations to the final-camp actions."""
from collections import Counter
import json
from pathlib import Path
import sys


def load(p):
    return json.loads(p.read_text(encoding='utf-8'))


def measure(room):
    audio=load(room/'实际开牌音交叉.json')
    barrage=load(room/'弹幕预警与结算留存页.json')
    p=load(room/'P1暖局提交来源.json')['final_camp_warm_positions']
    assert p['scope']['verified_P1_vm'] and audio['run']==barrage['room']==p['run']==room.name
    keys={}
    for c in audio['cases']:
        for e in c['signature_requests']:
            if e['selected_by_cold']:
                keys[e['native_qpc'],e['tid']]=c['token']
    for item in barrage['barrage_matched_positions']:
        keys[item['qpc'],item['tid']]='barrage'
    sums=Counter();detail=[]
    for row in p['positions']:
        k=keys.get((row.get('source_qpc'),row.get('source_tid')))
        if k and row['capacity_B']==16580608:
            sums[k,row['between_origin_and_final'],row['first_observed_post_camp_action']]+=row['bytes']
            detail.append(dict(source_kind=k,**row))
    return dict(run=room.name,source_operations=len(keys),terminal_scopes=p['scope'],
                totals=[dict(source=k,through_final=state,first_action=a,bytes=n) for (k,state,a),n in sorted(sums.items())],positions=detail)


if __name__=='__main__':
    room,out=map(Path,sys.argv[1:])
    d=measure(room)
    out.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


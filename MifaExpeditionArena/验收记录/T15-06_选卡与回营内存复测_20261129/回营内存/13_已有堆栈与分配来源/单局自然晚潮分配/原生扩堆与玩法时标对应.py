"""Bracket each ETW heap commit with independent native game-log QPC receipts."""
from bisect import bisect_right
from collections import Counter
import argparse
import json
from pathlib import Path
import re

OUT=Path(__file__).resolve().parent
FOCUS={'ENEMY_CREATED','AREA_CAST','CAST_COMMITTED','CHOICE_OPEN','CHOICE_CLOSE','CHOICE_APPLIED','UNIT_ACTION','XP_ORB_DROP','UNIT_DIED'}


def main(room):
    records=[]
    anchors=[]
    with next(room.glob('lua_player01_*.log')).open('rb') as f:
        for line in f:
            if b'[MIFA] ' not in line:continue
            r={k.decode():v.decode(errors='replace') for k,v in re.findall(rb'(\w+)=([^\s]+)',line.split(b'[MIFA] ',1)[1])}
            if r['round']!='1':continue
            if r.get('counter_ns'):
                anchors.append((int(r['counter_ns']),len(records)))
            records.append(r)
    assert all(a[0]<=b[0] for a,b in zip(anchors,anchors[1:]))
    ticks=[t for t,i in anchors]
    commits=json.loads((OUT/'自然晚潮逐笔真实扩堆调用栈.json').read_text('utf8'))
    assert commits['run']==room.name
    hz=commits['header']['qpc_frequency_hz']
    output=[]
    for row in commits['events']:
        at=(row['qpc']*1_000_000_000+hz//2)//hz
        i=bisect_right(ticks,at)
        assert i and i<len(ticks)
        (left,a),(right,b)=anchors[i-1],anchors[i]
        counts=Counter(r['event'] for r in records[a+1:b] if r['event'] in FOCUS)
        details=[]
        for ev in records[a+1:b]:
            if ev['event'] in ('ENEMY_CREATED','AREA_CAST','CAST_COMMITTED','CHOICE_OPEN','CHOICE_CLOSE','CHOICE_APPLIED'):
                details.append({k:ev[k] for k in ('tick','event','spell','model','reused','option','batch','source','target') if k in ev})
        output.append(dict(qpc=row['qpc'],op=row['op'],tid=row['tid'],committed_B=row['size_B'],stack_id=row.get('stack_id'),
             before=dict(event=records[a]['event'],tick=records[a]['tick'],ms=(at-left)/1e6),
             after=dict(event=records[b]['event'],tick=records[b]['tick'],ms=(right-at)/1e6),intervening_counts=counts,
             intervening_loads=details))
    (OUT/'每笔扩堆所处时标与玩法区间.json').write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n','utf8')
    print('commits',len(output))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('room',type=Path)
    main(p.parse_args().room)

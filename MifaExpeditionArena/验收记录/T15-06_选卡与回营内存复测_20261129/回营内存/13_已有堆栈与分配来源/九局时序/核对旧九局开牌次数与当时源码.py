"""Count the original nine in-game cards and verify the archived card dimensions by source hash."""
from collections import Counter,defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
from statistics import median

OUT=Path(__file__).resolve().parent
DATA=OUT.parents[1]/'11_西北预放单位修正后十局'/'第二轮中断_第十局野外'
BASE=OUT.parent/'单局自然晚潮分配'
oldhash=json.loads((BASE/'已有九局和本房玩法源码校验.json').read_text('utf8'))['mifa_choice_view.lua']['old']
choices=OUT.parents[2]/'四席选卡'
path=next(p for p in sorted(choices.glob('*/choice_sources/mifa_choice_view.lua')) if hashlib.sha256(p.read_bytes()).hexdigest()==oldhash)
native=path.read_text('utf8')
fingerprints=["CARD_SPACING,LEVEL_WIDTH,EVENT_WIDTH=278,904,624","p.texts.subtitle=text(hud,'',0,91,20,width-100,MUTED)",
              "p.texts.members=text(hud,'',0,submitted and -50 or -138,20,width-59,MUTED)",
              "('队伍 %d 级 · 选择你的升级'):format(s.level)"]
assert all(v in native for v in fingerprints)
with (DATA/'performance/process.csv').open(encoding='utf-8-sig') as f:
    points=[(float(r['qpc_s']),int(r['private_B'])) for r in csv.DictReader(f)]
rinfo={i:dict(level_offers=0,three_card_level_offers=0,counted_native_ui_level_clicks=0,actual_menus=[]) for i in range(1,10)}
ticks={}
clock={}
with next(DATA.glob('lua_player01_*.log')).open('rb') as stream:
    for line in stream:
        if not any(k in line for k in (b'event=CHOICE_OFFER ',b'event=CHOICE_APPLIED ',b'event=SOAK30_SAMPLE ')):continue
        v={k.decode():w.decode() for k,w in re.findall(rb'(\w+)=([^\s]+)',line.split(b'[MIFA] ',1)[1])}
        i=int(v['round'])
        if i not in rinfo:continue
        slot=rinfo[i]
        if v['event']=='SOAK30_SAMPLE':
            tick=int(v['tick'])
            if v['phase']=='field' and tick>=8520 and i not in clock:clock[i]=int(v['counter_ns'])/1e9
            if v['phase']=='choice' and (i,tick) in ticks and 'choice_qpc_s' not in ticks[i,tick]:
                ticks[i,tick]['choice_qpc_s']=int(v['counter_ns'])/1e9
            continue
        m=re.fullmatch(r'r\d+\.level(\d+)',v['batch'])
        if not m:continue
        level=int(m[1]);tick=int(v['tick'])
        if v['event']=='CHOICE_OFFER':
            slot['level_offers']+=1
            slot['three_card_level_offers']+=v['options'].count(',')==2
            if level in (25,26):
                rec=dict(level=level,tick=tick,options=v['options'])
                ticks[i,tick]=rec;slot['actual_menus'].append(rec)
        elif v['origin']=='ui':
            slot['counted_native_ui_level_clicks']+=1
            if level in (25,26):ticks[i,tick]['selected']=v['option']
for i,slot in rinfo.items():
    for r in slot['actual_menus']:
        q=r['choice_qpc_s'];r['sec_from_preselected_marker']=round(q-clock[i],3)
        def selected(lo,hi):
            pool=[b for t,b in points if q+lo<=t<=q+hi]
            return median(pool) if pool else None
        a=selected(-4,-1);b=selected(1,4)
        r['process_median_before_minus4_minus1_B']=a
        r['process_median_after_plus1_plus4_B']=b
        r['process_delta_B']=int(b-a) if a is not None and b is not None else None
meta=json.loads((DATA/'performance/target.json').read_text('utf8'))
out=dict(run=meta['run'],pid=meta['pid'],original_source_sha256=oldhash,
         matching_source_path=path.relative_to(OUT.parents[2]).as_posix(),
         verified_lines=fingerprints,rounds=rinfo)
(OUT/'旧九局两行卡面来源和复现次数.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n','utf8')
print(sum(r['three_card_level_offers'] for r in rinfo.values()),[(i,r['three_card_level_offers'],[(m['level'],m['tick']) for m in r['actual_menus']]) for i,r in rinfo.items()])


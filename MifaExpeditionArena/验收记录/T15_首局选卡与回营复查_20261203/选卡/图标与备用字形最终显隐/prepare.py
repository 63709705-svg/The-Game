"""Prepare a single candidate from the checked, accepted choice view and extract the real four-seat menus."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]
ROOMS={'G':'d0899f7c2233412db82149b098de70d2','H':'669f0b3256474085a6741a72b4408994'}

def build():
    original=(HERE.parent/'mifa_choice_view.lua').read_bytes()
    assert hashlib.sha256(original).hexdigest()=='e6fd5838698c30f833da26f8c6a3263d5d54fd0dd70311d55cbec4f1885255db'
    candidate=original
    for old,new in [
        (b'kind=kind,nodes={},buttons={}',b'kind=kind,nodes={},option_visuals={},buttons={}'),
        (b'entry.image:set_intercepts_operations(false)',
         b'entry.image:set_intercepts_operations(false)\n                p.option_visuals[entry.icon],p.option_visuals[entry.image]=true,true'),
        (b'for _,n in ipairs(p.nodes) do n.w:set_visible(true) end',
         b'-- The image and its text fallback receive their final visibility together below.\n        for _,n in ipairs(p.nodes) do\n            if not p.option_visuals[n.w] then n.w:set_visible(true) end\n        end'),
    ]:
        assert candidate.count(old)==1
        candidate=candidate.replace(old,new)
    (HERE/'mifa_choice_view.lua').write_bytes(candidate)
    return hashlib.sha256(candidate).hexdigest()

def census():
    rooms={}
    for label,rid in ROOMS.items():
        path=BASE/rid
        doc=json.loads((path/'逐局逐席原生帧时.json').read_text('utf8'))
        ats={}
        for line in next(path.glob('lua_player01_*')).open('rb'):
            if b' event=ATTUNE_QUEUED ' in line:
                row={a.decode():v.decode() for a,v in re.findall(rb'(\w+)=([^\s]+)',line)}
                ats[row['reward']]=(row['spell'],row['node'],row['level'])
        groups={};all_rows=[];previous={};tsv=[]
        for cycle in doc['cycles']:
            for w in sorted(cycle['local_windows'],key=lambda v:(v['seat'],v['begin'])):
                options=[option.split(':') for option in w['cards']]
                key=(w['seat'],w['mode']);prev=previous.get(key)
                shape=''.join('I' if int(icon) else 'T' for _,icon in options)
                description=dict(round=cycle['cycle'],seat=w['seat'],batch=w['batch'],reward=w['reward'],mode=w['mode'],
                                 cards=w['cards'],picked=w['picked'],previous_same_mode=prev,final_shape=shape,
                                 skipped_true=2*len(options),shown_then_hidden=len(options),duplicate_true=len(options),
                                 max_own_ms=w['max_ms'],slow_frames=w['inside_over_150'],diagnostic=w['diagnostic_overlap'])
                previous[key]=dict(batch=w['batch'],cards=w['cards'],shape=shape)
                group=groups.setdefault('首局' if cycle['cycle']==1 else '暖局',Counter())
                group.update(windows=1,skipped_true=2*len(options),shown_then_hidden=len(options),duplicate_true=len(options),
                             unwanted_text=shape.count('I'),unwanted_image=shape.count('T'),complete_slow=len(w['inside_over_150']))
                if prev:
                    group.update(previous_actual_text_now_image=sum(a=='T' and b=='I' for a,b in zip(prev['shape'],shape)))
                all_rows.append(description)
                spell,node,level=ats.get(w['reward'],('-',0,w['batch'].split('level')[-1] if 'level' in w['batch'] else 11))
                tsv.append('\t'.join(map(str,[cycle['cycle'],w['seat'],w['batch'],w['reward'],w['mode'],
                         ','.join(v[0] for v in options),w['picked'],spell,node,level])))
        (HERE/(label+'_offers.tsv')).write_text('\n'.join(tsv)+'\n',encoding='utf8')
        rooms[label]=dict(room=rid,groups=groups,windows=all_rows)
    return rooms

if __name__=='__main__':
    sha=build()
    data=census()
    (HERE/'历史逐局显隐与慢窗.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    print(sha,{k:v['groups'] for k,v in data.items()})

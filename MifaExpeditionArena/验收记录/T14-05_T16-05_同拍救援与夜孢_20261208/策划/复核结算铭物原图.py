from pathlib import Path
from hashlib import sha256
from PIL import Image, ImageChops, ImageStat
import json
import re

root=Path(__file__).resolve().parent/'双席结算原图'
states={'p1':['closed','page1','page1','page2','page2','page1','closed'],'p2':['closed','closed','page1','page1','page2','page2','page2']}
stages=['closed','open_p1','open_p2','next_p1','next_p2','back_p1','collapse_p1','camp']
rows={}
sha=lambda p:sha256(p.read_bytes()).hexdigest()
for k,expected in states.items():
    seat=int(k[-1])
    log=next(root.glob('lua_player0'+str(seat)+'*.log'))
    events=[]
    for line in log.read_text(encoding='utf-8-sig').splitlines():
        if '[MIFA]' in line:events.append(dict(re.findall(r'(\w+)=([^\s]+)',line.split('[MIFA]',1)[1])))
    end,=[e for e in events if e['event']=='REFINEPAIR_END']
    assert end['cases']=='22' and end['failures']=='0'
    cards=[e['option'] for e in events if e['event']=='CHOICE_APPLIED' and e['player']==str(seat)]
    snap,=[e for e in events if e['event']=='REFINEPAIR_CASE' and e.get('name')=='snap_'+k]
    assert len(cards)==len(set(cards))==4 and set(cards)==set(snap['ids'].split(','))
    frames={tag:root/f'{k}_{tag}.png' for tag in stages}
    assert all(Image.open(p).size==(1280,720) for p in frames.values())
    def textcrop(p):return Image.open(p).convert('RGB').crop((480,475,800,580))
    def err(p1,p2):return sum(ImageStat.Stat(ImageChops.difference(textcrop(p1),textcrop(p2))).mean)/3
    refs={status:frames[stages[expected.index(status)]] for status in set(expected)}
    observations={}
    for tag,expected_state in zip(stages,expected):
        distances={s:round(err(frames[tag],ref),3) for s,ref in refs.items()}
        assert min(distances,key=distances.get)==expected_state,(seat,tag,distances)
        observations[tag]={'matching_view':expected_state,'mean_abs_rgb_deltas':distances}
    loaded=[e for e in events if e['event']=='META_VIEW' and e.get('round')=='2' and e.get('status')=='ready' and e.get('player')==str(seat)]
    assert loaded
    rows[k]={'choices_in_order':cards,'held_catalog_order':snap['ids'],'cases':end['cases'],
             'camp_balance':loaded[-1]['balance'],'log_sha256':sha(log),'screens':{t:sha(f) for t,f in frames.items()},'page_comparison':observations}
cleanup=json.loads((root/'cleanup.json').read_text(encoding='utf-8-sig'));assert cleanup['remaining']==0
(root/'逐席复核.json').write_text(json.dumps({'room':cleanup['run'],'seats':rows,'remaining':0},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('PASS 16 screenshots, real choices and 22 checks per player, page changes private, both players returned, no live clients.')


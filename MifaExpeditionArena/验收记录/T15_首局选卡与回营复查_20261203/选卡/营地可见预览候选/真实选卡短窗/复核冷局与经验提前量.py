"""Cross-check P1's actual selectable stalls and pre-level experience margins in every disclosed room."""
from pathlib import Path
import json
import sys
HERE=Path(__file__).resolve().parent
BASE=HERE.parents[2]
sys.path.insert(0,str(HERE.parents[4]/'playtest_assets'))
from party_soak_performance import FIELD
ROOMS={'E':'3b6e1edfd0cb465ca826cc75f6f099bc','F中止':'b7a3874119564a9b9ca9fb59c50a5860',
       'G':'d0899f7c2233412db82149b098de70d2','H暖音':'669f0b3256474085a6741a72b4408994',
       'odd预览':'92ffa81f5ab54e9a9dd4ba6824022f23','even预览':'de504d12ac9345bc8c1eea8ca93a12da',
       '160秒官方':'d99a654ba0634bdcb32eb559cc062ece','三级官方':'8d4e9a7616e74e3c8348066d6f438f4b',
       '五级官方':'b8c57aa6562d42e29fe0e0e638ab92c0'}
def read(p):return json.loads(p.read_text('utf8'))
def performance(room):
    file=room/'逐局逐席原生帧时.json'
    if file.exists():
        local=[w for w in read(file)['cycles'][0]['local_windows'] if w['seat']=='1' and not w['diagnostic_overlap']]
        return {w['batch']:w['max_ms'] for w in local}
    file=room/'营地实卡与原生帧.json'
    if file.exists():
        r=read(file)['seats']['1']
        # The per-menu maximum for all retained windows is available in the same originally decoded frame source.
        raw=read(room/'真实选卡原生慢帧与内存.json')
    else:
        raw=read(next(f for f in [room/'早期真实选卡原生帧.json',room/'实卡与原生帧.json'] if f.exists()))
    return {w['batch']:w['own_max_ms'] for w in raw['all_menus'] if w['round']==1 and w['seat']=='1' and w['selected']}
def experience(room):
    source=next(room.glob('lua_player01_*.log'),None)
    if not source:source=next((HERE.parents[4]/'maps/EntryMap/script/.log'/room.name).glob('lua_player01_*.log'))
    events=[];last=None;openq={}
    for line in source.open('rb'):
        if b'[MIFA]' not in line or not any(k in line for k in (b'counter_ns=',b' event=XP_TEAM ')):continue
        r={k.decode():v.decode('utf8','replace') for k,v in FIELD.findall(line)}
        if r['round']!='1':break
        if 'counter_ns' in r:
            q=int(r['counter_ns'])
            for e in reversed(events):
                if 'q_after' in e:break
                e['q_after']=q
            last=q
        if r['event']=='XP_TEAM' and last is not None:
            events.append(dict(tick=int(r['tick']),level=int(r['level']),remaining=int(r['threshold'])-int(r['xp']),q_before=last))
        if r['event']=='NATURAL_CARD_TRACE' and r.get('action')=='CHOICE_OPEN' and r['batch'].startswith('r1.level'):
            openq[int(r['batch'][8:])]=(int(r['counter_ns']),int(r['tick']))
    result={}
    for target in (3,5,7,15):
        if target not in openq:continue
        q,tick=openq[target];arms={}
        for margin in (4,8,12,16):
            e=next((e for e in events if e['level']==target-1 and e['remaining']<=margin),None)
            if e and 'q_after' in e:
                arms[str(margin)]=dict(tick=e['tick'],remaining=e['remaining'],battle_ticks=tick-e['tick'],
                    lead_s_lower=max(0.,(q-e['q_after'])/1e9),lead_s_upper=(q-e['q_before'])/1e9)
        result[str(target)]=dict(tick=tick,open_qpc_ns=q,thresholds=arms)
    return result
def main():
    data={}
    for name,rid in ROOMS.items():
        room=BASE/rid;windows=performance(room);xp=experience(room)
        data[name]=dict(room=rid,menus=windows,slow={k:v for k,v in windows.items() if v and v>=150},xp=xp)
    (HERE/'P1各房真实冷卡与经验提前量.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    for name,d in data.items():
        print(name,list(d['slow'].items()),[(l,[(m,round(x['lead_s_lower'],2),round(x['lead_s_upper'],2)) for m,x in a['thresholds'].items()]) for l,a in d['xp'].items() if l in ('5','7','15')])
if __name__=='__main__':main()

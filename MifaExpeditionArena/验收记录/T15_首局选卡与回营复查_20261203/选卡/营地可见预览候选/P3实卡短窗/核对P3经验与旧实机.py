"""Check the proposed threshold against P3's own XP and the previous P3 physics samples."""
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[2]
sys.path.insert(0,str(HERE.parents[4]/'playtest_assets'))
from party_soak_performance import FIELD


def experience(log):
    last=None
    qualified=None
    visible=None
    expected=False
    for line in log.open('rb'):
        if b'[MIFA]' not in line or not (b'counter_ns=' in line or b' event=XP_TEAM ' in line):
            continue
        info={k.decode():v.decode('utf8','replace') for k,v in FIELD.findall(line)}
        assert info['client']=='3'
        if info['round']!='1':
            continue
        if 'counter_ns' in info:
            last=int(info['counter_ns'])
            if qualified and 'after_ns' not in qualified:
                qualified['after_ns']=last
        if not qualified and last and info['event']=='XP_TEAM' and info['level']=='4':
            remaining=int(info['threshold'])-int(info['xp'])
            if remaining<=16:
                qualified=dict(tick=int(info['tick']),remaining=remaining,before_ns=last)
        if info['event']=='NATURAL_CARD_TRACE':
            if info.get('action')=='rebuild_begin':
                expected='/r1.level5/' in info.get('token','')
            if expected and info.get('action')=='cards_visible':
                visible=int(info['counter_ns'])
                break
    if not (qualified and visible and 'after_ns' in qualified):
        return None
    return dict(threshold=qualified,visible_ns=visible,lead_min_s=(visible-qualified['after_ns'])/1e9,
                lead_max_s=(visible-qualified['before_ns'])/1e9)


def run():
    rooms=['3b6e1edfd0cb465ca826cc75f6f099bc','b7a3874119564a9b9ca9fb59c50a5860','d0899f7c2233412db82149b098de70d2',
           '669f0b3256474085a6741a72b4408994','92ffa81f5ab54e9a9dd4ba6824022f23','de504d12ac9345bc8c1eea8ca93a12da',
           'd99a654ba0634bdcb32eb559cc062ece','b8c57aa6562d42e29fe0e0e638ab92c0','48585a8020f74d90a474423dfb8f61b6',
           'fa615257bce54dcfa4395d7fc8d9b816']
    result={}
    for rid in rooms:
        raw=HERE.parents[4]/'maps/EntryMap/script/.log'/rid
        log=next(raw.glob('lua_player03_*.log'))
        result[rid]=experience(log)
        assert result[rid] and 0<result[rid]['lead_min_s']<=result[rid]['lead_max_s']<16,rid
    test=BASE/'48585a8020f74d90a474423dfb8f61b6'
    orig=json.loads((test/'实卡与原生帧.json').read_text('utf8'))
    menu=next(w for w in orig['all_menus'] if w['seat']=='3' and w['batch']=='r1.level5')
    assert menu['own_max_ms']==913.2557
    result['previous_p3_native_window']={k:menu[k] for k in ('seat','batch','cards','selected','own_max_ms','own_range')}
    (HERE/'P3真实经验提前量.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('P3 level 5, ten rooms, qualifying XP to visible bounds',
          min(result[r]['lead_min_s'] for r in rooms),max(result[r]['lead_max_s'] for r in rooms))


if __name__=='__main__':
    run()

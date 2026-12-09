"""从两进程账户记录和双端原生战斗日志独立核对 AU_009。"""
import json
import re
from decimal import Decimal
from pathlib import Path


here = Path(__file__).resolve().parent
archive = here.parent.parent
progression = archive / '局外成长与跨局继承_20261126'
room = archive / '逐影珠消散与新术专属升级_20261206' / 'c1060c6c942d44a5b6ddca717a5eb8e5'


def events(path):
    return [dict(re.findall(r'(\w+)=([^\s]+)', row.split('[MIFA] ', 1)[1]))
            for row in path.read_text(encoding='utf-8-sig').splitlines() if '[MIFA] ' in row]


def select(row, *fields):
    return {field: row[field] for field in fields}


account = json.loads((progression / '两局成长实机对照.json').read_text(encoding='utf-8-sig'))
first, following = account['首局'], account['第二局']
assert first['对局'] == following['读取首局对局'] and first['实机编号'] != following['独立实机进程']
assert first['封像奖励'] == 60 and first['结余'] == following['读取余额']
assert 'AU_009' not in first['封像选项'] and 'AU_009' in following['封像选项']
assert account['专项']['珠猎解锁'] is False
unlocks = [r for r in events(progression / '第二进程取档与珠猎_原生.log')
           if r['event'] == 'CHOICE_INPUT_SYNC' and r.get('option') == 'AU_009']
assert len(unlocks) == 1
unlock = unlocks[0]
assert unlock['accepted'] == '1' and unlock['origin'] == 'ui' and unlock['run'] == following['独立实机进程']


def check_client(path):
    history = events(path)
    choices = {r['player']: r for r in history if r['event'] == 'CHOICE_APPLIED' and r['batch'] == 'r1.EV_002'}
    assert {p: r['option'] for p, r in choices.items()} == {'1': 'AU_009', '2': 'AU_008'}
    assert all(r['origin'] == 'ui' and r['rank'] == '1' and r['tick'] == '448' for r in choices.values())
    assert Decimal(choices['1']['before']) == Decimal('12.1') and Decimal(choices['1']['after']) == Decimal('15.95')
    casts = {r['key']: r for r in history if r['event'] == 'CAST_COMMITTED' and r['round'] == '1'
             and r.get('spell') == 'SP_003' and r['generation'] == '0' and int(r['tick']) > 448}
    hits = []
    for r in history:
        if r['event'] != 'DAMAGE_APPLIED' or r.get('relation') != 'enemy' or r['key'] not in casts:
            continue
        cast = casts[r['key']]
        assert r['source'] == cast['source'] and r['round'] == '1' and cast['level'] == '2'
        expected = {'1': Decimal('15.95'), '2': Decimal('12.10')}[r['source']]
        assert Decimal(r['amount']) == Decimal(r['before']) - Decimal(r['actual']) == Decimal(cast['damage']) == expected
        hits.append(select(r, 'tick', 'source', 'target', 'key', 'before', 'actual', 'amount'))
    assert {r['source'] for r in hits} == {'1', '2'}
    cases = {r['name']: r for r in history if r['event'] == 'BUILD_CASE' and r['round'] == '2'}
    high, tie = cases['hunt_highest_current_hp'], cases['hunt_tie_stable_id']
    assert high['pass'] == tie['pass'] == '1'
    assert high['aim'] == high['expected'] == '11' and high['near'] == '10'
    assert high['near_hp'] == '100' and high['far_hp'] == '160'
    assert tie['aim'] == tie['expected'] == '10' and tie['other'] == '11' and tie['hp'] == '130'
    return {'选卡': [select(choices[p], 'player', 'option', 'origin', 'tick', 'before', 'after') for p in ('1', '2')],
            '命中': hits, '双靶': [select(high, 'aim', 'expected', 'near', 'near_hp', 'far_hp'),
                                 select(tie, 'aim', 'expected', 'other', 'hp')]}


reports = [check_client(room / f'lua_player0{p}_test_account{p}.log') for p in (1, 2)]
assert reports[0] == reports[1]
result = {'跨局': {'首局': first['实机编号'], '次局': following['独立实机进程'], '次局已读首局': True,
                   '首局候选': first['封像选项'], '次局候选': following['封像选项'], '失败局解锁': False,
                   '次局领取': select(unlock, 'tick', 'option', 'origin', 'accepted')},
          '双端房': room.name, '双端逐条一致': True, **reports[0]}
(here / '珠猎跨局与双端回执.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print('AU_009 archive checks passed, matching post-choice enemy hits per client:', len(result['命中']))

"""按原房间日志核对正常生成、退役与 SP_003 / SP_006 的逻辑关闭。"""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import re

HERE = Path(__file__).resolve().parent
RAW = HERE.parent / '四人原始房'
ROOMS = ('4e29acd327c24612a6e47ca0048cb678', '70ee6c7740a6492b9aaedf6b1500a98a')
END = 1960
HEADER = re.compile(r'\[MIFA\] client=\d+ round=1 mode=manual tick=(\d+) event=(\w+) (.*)')
FIELD = re.compile(r'(\w+)=([^\s]+)')


def analyze(src):
    actors, occupancy, casts, closed = {}, {}, {}, {}
    issues, recent, removals, pop, unit_history = [], [], [], [], []
    first_counts, late_counts = Counter(), Counter()
    cancel_reasons = Counter()
    seat_checks = ('UNIT_ACTION', 'UNIT_DIED', 'DAMAGE_APPLIED', 'ENEMY_TARGET')
    check_field = dict(zip(seat_checks, ('actor', 'target', 'target', 'enemy')))
    for i, line in enumerate(src.read_text('utf-8-sig').splitlines(), 1):
        match = HEADER.search(line)
        if not match:
            continue
        tick, event, fields = int(match[1]), match[2], dict(FIELD.findall(match[3]))
        if tick > END:
            break
        def note(reason):
            issues.append({'tick':tick,'line':i,'event':event,'reason':reason})
        if event == 'ENEMY_CREATED':
            actor, unit = int(fields['target']), int(fields['unit'])
            old = occupancy.get(unit)
            reused = fields['reused']=='1'
            if actor in actors or (reused and (old is None or not actors[old].get('retained'))):
                note('重复演员或未从已回池旧生命复用')
            if old is not None and not actors[old].get('removed'):
                note('一个原生单位同时绑定两名演员')
            if old is not None and reused and fields['model']!=actors[old]['model']:
                note('复用时模型改变')
            occupancy[unit] = actor
            actors[actor]={'unit':unit,'born':tick,'reused':reused,'model':fields['model']}
            first_counts['created']+=1
            first_counts['reused']+=reused
            if unit==10000022: unit_history.append([tick,'reused' if reused else 'created',actor])
        elif event=='UNIT_DIED' and fields['team']=='enemy':
            actor=int(fields['target'])
            if actor not in actors or 'died' in actors[actor]:
                note('未知演员或重复死亡')
            else:
                actors[actor]['died']=tick
                first_counts['died']+=1
                if actors[actor]['unit']==10000022: unit_history.append([tick,'died',actor])
        elif event=='ACTOR_REMOVED' and fields['team']=='enemy':
            actor, unit = int(fields['target']),int(fields['unit'])
            retained=fields['retained']=='1'
            if actor not in actors or 'removed' in actors[actor] or occupancy.get(unit)!=actor:
                note('二次退役或原生单位不符')
            else:
                state=actors[actor]
                if retained and (state.get('died') is None or tick-state['died']!=20):
                    note('回池与预期死亡间隔不符')
                state.update(removed=tick,retained=retained)
                first_counts['retired']+=1
                first_counts['retained']+=retained
                if unit==10000022: unit_history.append([tick,'retained' if retained else 'removed',actor])
                if 1940<=tick: removals.append({'tick':tick,'actor':actor,'unit':unit,'retained':retained})
        if event in check_field:
            actor=int(fields[check_field[event]])
            if actor in actors and actors[actor].get('removed') is not None:
                note('已退役演员仍有动作、受伤、死亡或 AI 目标事件')
        if event=='CAST_COMMITTED' and fields['spell'] in ('SP_003','SP_006'):
            shot=int(fields['cast'])
            if shot in casts: note('弹体重复提交')
            casts[shot]=fields['spell']
            if tick>=1940:
                recent.append([tick,'cast',shot,int(fields['target'])])
                late_counts['cast']+=1
        elif event in ('SHOT_CANCEL','SPELL_CONTACT') and int(fields['cast']) in casts:
            shot=int(fields['cast'])
            if shot in closed: note('非穿透弹体重复关闭')
            reason='contact' if event=='SPELL_CONTACT' else fields['reason']
            closed[shot]=reason
            cancel_reasons[reason]+=1
            if tick>=1940:
                recent.append([tick,reason,shot,int(fields.get('target',0))])
                late_counts[reason]+=1
        elif event=='NATURAL_POP' and tick>=1940:
            pop.append({'tick':tick,'mobs':int(fields['mobs']),'hero_shots':int(fields['hero_shots']),
                        'enemy_shots':int(fields['enemy_shots']),'areas':int(fields['areas']),
                        'open_003_006':len(casts)-len(closed)})
    if pop[-1]['tick']!=END or any(x['open_003_006']!=x['hero_shots'] for x in pop):
        raise ValueError(f'未取得完整边界，或弹体数与独立采样不符: {src}')
    public={'actors':dict(first_counts), 'cast_spells':dict(Counter(casts.values())),
            'closed':len(closed),'projectile_outcomes':dict(cancel_reasons),
            'still_flying':sorted(set(casts)-set(closed)),
            'unit_10000022':unit_history,'1940_through_1960':{'removed':removals,'shots':recent,
                'totals':dict(late_counts),'population_crosscheck':pop},'violations':issues}
    return public,sha256(src.read_bytes()).hexdigest()


def main():
    result={'范围':'两个房间第1至1960拍，原生日志中出现的 ENEMY_CREATED / UNIT_DIED / ACTOR_REMOVED 条目和普通 SP_003/SP_006 投射物，1940–1960两端均计入。',
            '限制':'核对逻辑注册与日志中的投射物关闭。未记录的引擎内部引用、实际显存/内存释放、真实回调次数不由此推断。',
            'rooms':{}}
    for room in ROOMS:
        per_seat={}
        for src in sorted((RAW/room).glob('lua_player0*_test_account*.log')):
            row,signature=analyze(src)
            if row['violations']:
                raise ValueError(row['violations'])
            per_seat[src.name]=(row,signature)
        assert len(per_seat)==4
        first=next(iter(per_seat.values()))[0]
        assert all(row==first for row,_ in per_seat.values())
        result['rooms'][room]={'identical_seats':4,'log_sha256':{key:s for key,(_,s) in per_seat.items()},'shared':first}
    target=HERE/'P1怪物与弹体生命周期核对.json'
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for room,data in result['rooms'].items():
        row=data['shared']
        print(room, row['actors'],row['cast_spells'],row['closed'],row['1940_through_1960']['totals'],row['still_flying'])


if __name__=='__main__':
    main()


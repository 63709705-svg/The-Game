"""复跑现行目标 HUD 与奖励入口，并从历史 Y3 逐席日志重新生成验收回执。"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PROJECT = next(p for p in HERE.parents if (p / 'header.project').exists())
ARCHIVE = PROJECT / '验收记录'
sys.path.insert(0, str(PROJECT / 'playtest_assets'))
from verify_card_actions import verify as verify_card
from verify_chest_pin_rights import verify as verify_chest
from verify_reward_pool_reroll import verify as verify_reroll


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lua(dll, suite, custom=None):
    runner = ARCHIVE / 'T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py'
    cmd = [sys.executable, '-B', '-X', 'utf8', str(runner), str(PROJECT), suite, str(dll)]
    if custom:
        cmd.extend(['--external', str(HERE / custom)])
    run = subprocess.run(cmd, cwd=PROJECT, capture_output=True, encoding='utf8', errors='replace')
    if run.returncode:
        raise RuntimeError(run.stdout + run.stderr)
    return run.stdout.splitlines()


def archive_room(result, folder):
    return {
        'room': folder.relative_to(ARCHIVE).as_posix(),
        'log_hashes': {p.name: sha(p) for p in sorted(folder.glob('lua_player*.log'))},
        'recomputed': result,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('dll', type=Path)
    dll = parser.parse_args().dll.resolve(strict=True)
    wards = lua(dll, 'objective_text', '目标栏三态.lua')
    choice = lua(dll, 'choice_chest', '三种选卡请求与铭物全池.lua')
    suite_names = [
        'test_field_event_rewards_offline', 'test_fire_rite_offline', 'test_seal_release_offline',
        'test_banish_offline', 'test_reroll_offline', 'test_reward_pool_reroll_offline',
        'test_event_pin_offline', 'test_choice_pin_round_offline', 'test_relic_chest_pin_offline',
        'test_relic_queue_offline', 'test_relic_chest_offline', 'test_party_relic_eligibility_offline',
    ]
    suites = {s: lua(dll, s) for s in suite_names}
    early = ARCHIVE / '屏蔽与固定卡牌_20261206'
    late = ARCHIVE / '长期回执归档与奖励池重抽_20261207'
    rights = ARCHIVE / '铭物匣固定与永久资格_20261207'
    rooms = []
    for folder, action in [(early/'屏蔽/8c374ce14b544f4692e1bb910a4e9acc','banish'),
                           (early/'固定/1bdbc3fdb44147de842ee8d590b11be6','pin')]:
        rooms.append(archive_room(verify_card(folder,action),folder))
    natural = late/'普通升级双人/6875eda5cd5e4e9bb5b74be45c8d6521'
    objective = late/'任务奖励双人/476ccf14b35d44c389246dfe40d45fc9'
    draws = verify_reroll(objective,natural)
    rooms.append(archive_room(draws,natural))
    rooms.append(archive_room({'see':'同一次双房复算，结果在普通升级双人回执。'},objective))
    for folder,suite in [
        (rights/'单人/2e339895054a4cb89c7d4923a2246072','chestpinsolo'),
        (rights/'双人/1da2603489f2452ea4572469ad9a5bd8','chestpinpair'),
        (rights/'三人/2aed270245994d3ab1d0b7d5b97e1fef','chestpintrio'),
    ]:
        rooms.append(archive_room(verify_chest(folder,suite),folder))
    scripts = PROJECT / 'maps/EntryMap/script'
    sources = ['mifa_flow_text.lua','mifa_seal_view.lua','mifa_seal.lua','mifa_nightspores.lua',
               'mifa_fire_rite.lua','mifa_progression.lua','mifa_relics.lua','mifa_account.lua']
    report = dict(objective=wards,choices=choice,current_regressions=suites,original_rooms=rooms,
                  sources={n:sha(scripts/n) for n in sources},lua_dll_sha256=sha(dll))
    output = HERE / '目标与选卡原件复核.json'
    output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(wards[-1],choice[-2:],len(suites),'suites,',len(rooms),'rooms,',
          sum(len(room['log_hashes']) for room in rooms),'original client logs')


if __name__ == '__main__':
    main()


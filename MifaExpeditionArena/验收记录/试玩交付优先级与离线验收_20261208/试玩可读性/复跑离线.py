"""Run the archived diagnostic and the released collision regression sequentially in the local Y3 Lua VM."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dll', type=Path)
    args = parser.parse_args()
    evidence = Path(__file__).resolve().parent
    project = evidence.parents[2]
    baseline = project / '验收记录/T15_首局选卡与回营复查_20261203/41221381f1a2427881b1641e54fcbbf6/受测声音源码/mifa_boss_attacks_view.lua'
    runner = project / '验收记录/T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py'
    source = project / 'maps/EntryMap/script/mifa_boss_attacks_view.lua'
    assert source.read_bytes() == baseline.read_bytes()
    print('Production SHA-256:', hashlib.sha256(source.read_bytes()).hexdigest(), flush=True)
    with tempfile.TemporaryDirectory(prefix='mifa_boss_view_', dir=project) as temp:
        folder = Path(temp)
        for original, name in [(baseline, 'original.lua'), (evidence/'第四版候选.lua', 'candidate.lua'),
                               (evidence/'测量夹具.lua', 'probe.lua')]:
            shutil.copyfile(original, folder/name)
        for label, variable, name in [('修前', 'BOSS_WARNING_BASELINE', 'original.lua'),
                                      ('第四版候选', 'BOSS_WARNING_CANDIDATE', 'candidate.lua'),
                                      ('正式还原', None, None), ('碰撞回归', None, None)]:
            env = dict(os.environ, PYTHONIOENCODING='utf-8')
            for key in ('BOSS_WARNING_BASELINE', 'BOSS_WARNING_CANDIDATE'):
                env.pop(key, None)
            if variable:
                env[variable] = (folder/name).relative_to(project).as_posix()
            is_probe = label != '碰撞回归'
            case = 'probe' if is_probe else 'test_boss_attacks_offline'
            command = [sys.executable, '-B', '-X', 'utf8', str(runner), str(project), case, str(args.dll.resolve())]
            if is_probe:
                command.extend(['--external', str(folder/'probe.lua')])
            result = subprocess.run(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            body = result.stdout.decode('utf-8').replace('\r\n', '\n')
            if result.returncode:
                raise RuntimeError(body)
            (evidence/(label+'.log')).write_text(body, encoding='utf-8')
            print(label, body.splitlines()[-1], flush=True)


if __name__ == '__main__':
    main()

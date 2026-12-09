"""按策划 08 独立核对营地可见文本、原版选人同步与五个已有流程。"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PROJECT = next(p for p in HERE.parents if (p / 'header.project').is_file())
SOURCE = next(PROJECT.parent.glob('秘法远征_策划资料包_*/策划正文/08_*.md'))
RUNNER = PROJECT / '验收记录/T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(dll, name, external=None):
    args = [sys.executable, '-B', '-X', 'utf8', str(RUNNER), str(PROJECT), name, str(dll)]
    if external:
        args.extend(['--external', str(external)])
    result = subprocess.run(args, capture_output=True)
    output = (result.stdout + result.stderr).decode('utf-8', errors='replace')
    if result.returncode:
        raise RuntimeError(output)
    return output.splitlines()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('dll', type=Path)
    dll = parser.parse_args().dll.resolve(strict=True)
    expected = {key: (name, body) for key, name, body in re.findall(
        r'^\| (CH_\d{3}) \| ([^|]+?) \| ([^|]+?) \|$', SOURCE.read_text('utf-8'), re.M)}
    assert len(expected) == 16
    logs = run(dll, 'bios', HERE / '双席人物资料.lua')
    seen = {}
    for row in logs:
        if not row.startswith('PAGE|'):
            continue
        _, seat, key, name, status, body = row.split('|')
        assert (name, body) == expected[key], row
        assert status == ('可选角色' if key in ('CH_001', 'CH_002') else '暂未开放')
        seen.setdefault(key, []).append({'seat': int(seat), 'name': name, 'status': status, 'text': body})
    assert seen.keys() == expected.keys() and logs[-1].startswith('PASS')
    flow = PROJECT / '验收记录/T14-05_06_首领预警时序与提示音_20261208/策划与归档/营地与结算/五键流程复核.lua'
    regressions = {'roles': run(dll, 'test_duo_roles_offline'), 'flow': run(dll, 'flow', flow)}
    sources = [SOURCE, PROJECT/'maps/EntryMap/script/mifa_role_bios.lua',
               PROJECT/'maps/EntryMap/script/mifa_meta_view.lua', PROJECT/'maps/EntryMap/script/mifa_roles.lua']
    report = {'source_sha256': {str(f.relative_to(PROJECT.parent).as_posix()): digest(f) for f in sources},
              'pages': seen, 'regressions': regressions, 'assertions': logs[-1]}
    (HERE / '双席资料回执.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(logs[-1], len(seen), 'IDs;', len(regressions['flow']), 'existing flow output lines')


if __name__ == '__main__':
    main()

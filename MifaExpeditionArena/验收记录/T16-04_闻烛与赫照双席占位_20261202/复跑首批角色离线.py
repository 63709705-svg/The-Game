"""Load the archived role changes over the project's existing fixtures in the Y3 Lua DLL."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dll', type=Path, required=True)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    archive = Path(__file__).resolve().parent
    snapshot = archive / '首批实现快照'
    project = archive.parents[1]
    runner = project / '验收记录/T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py'
    manifest = json.loads((archive / '暂存源码指纹.json').read_text(encoding='utf-8'))
    for row in manifest:
        assert digest(archive / row['archive_path']) == row['staged_sha256'], row['project_path']
    loader = """
local fallback=require
local root=[==[SNAPSHOT_DIR]==]
function require(name)
    if package.loaded[name] then return package.loaded[name] end
    local path=root..'/maps/EntryMap/script/'..name:gsub('%.','/')..'.lua'
    local f=io.open(path,'r')
    if not f then return fallback(name) end
    f:close()
    local result=assert(loadfile(path))()
    package.loaded[name]=result
    return result
end
""".replace('SNAPSHOT_DIR', snapshot.as_posix())
    for row in manifest:
        if row['project_path'].startswith('maps/'):
            loader += "assert(loadfile(root..'/" + row['project_path'] + "'))\n"
    names = ['test_duo_roles_offline', 'test_expanded_cardinal_offline', 'test_lampfield_offline',
             'test_piercing_missile_offline']
    results = []
    with TemporaryDirectory(dir=archive) as temp_dir:
        driver = Path(temp_dir) / 'run.lua'
        for index, name in enumerate(names):
            path = (snapshot if index == 0 else project) / 'playtest_assets' / (name + '.lua')
            driver.write_text(loader + 'assert(loadfile([==[' + path.as_posix() + ']==]))()\n', encoding='utf-8')
            run = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(runner), str(project), name,
                                  str(args.dll.resolve()), '--external', str(driver)], capture_output=True,
                                 encoding='utf-8', errors='replace')
            results.append({'test': name, 'test_sha256': digest(path), 'exit_code': run.returncode,
                            'stdout': run.stdout.splitlines(), 'stderr': run.stderr.splitlines()})
    report = {'lua_dll_sha256': digest(args.dll), 'runner_sha256': digest(runner),
              'source_manifest_sha256': digest(archive / '暂存源码指纹.json'), 'tests': results}
    payload = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    if args.out:
        args.out.write_text(payload, encoding='utf-8')
    print(payload, end='')
    return int(any(row['exit_code'] for row in results))


if __name__ == '__main__':
    sys.exit(main())

"""Build a fresh private two-seat project using the installed field modules and native supervisor."""
from pathlib import Path
import json
import shutil
import sys

HERE = Path(__file__).resolve().parent
PROJECT = next(parent for parent in HERE.parents if (parent / 'header.project').is_file())
sys.path.insert(0, str(PROJECT / 'playtest_assets'))
from prepare_capacity_project import prepare


def substitute(path, edits):
    data = path.read_bytes()
    for old, new in edits:
        if old.encode() not in data:
            raise ValueError(f'{path.name}: missing {old!r}')
        data = data.replace(old.encode(), new.encode())
    path.write_bytes(data)


def main():
    room = prepare(empty=True)
    archive = room / 'archive/archive_storage.json'
    fresh = json.loads(archive.read_text(encoding='utf-8-sig'))
    assert set(fresh) == {'test_account1'}
    fresh['test_account2'] = {'archive': {'2': {'data_type': 4, 'data_value': '{}'}},
                              'platform_prop': {}, 'role_id': 2}
    archive.write_text(json.dumps(fresh, ensure_ascii=False, indent=2), encoding='utf-8')
    assets = room / 'playtest_assets'
    scripts = room / 'maps/EntryMap/script'
    substitute(room / 'Playtest.ps1', [('Nightspores', 'Firerite'), ('nightspores', 'firerite')])
    substitute(assets / 'run_check.py', [
        ('nightspores', 'firerite'), ('NIGHTSPORES_END', 'FIRERITE_END'),
        ('"open", "last", "awards", "timeout", "restart"', '"open", "three", "awards", "after", "restart"'),
        ('timeout = {"campmemory":', 'timeout = {"firerite": 820, "campmemory":'),
    ])
    # Reuse the tuned two-seat scenario path. Ordinary gameplay modules and event clock are byte-identical.
    substitute(scripts / 'mifa_arena.lua', [
        ('lua_mifa_nightspores', 'lua_mifa_firerite'), ('mifa_nightspores_check', 'mifa_firerite_check'),
        ('input_context.spores=spores', 'input_context.spores=spores; input_context.fire_rite=fire_rite'),
    ])
    shutil.copy2(HERE / 'mifa_firerite_check.lua', scripts)
    shutil.copy2(HERE / 'verify_firerite.py', assets)
    print(room)


if __name__ == '__main__':
    main()

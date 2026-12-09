"""Run five archived Lua checks against the supplied production map, without starting Y3."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from verify_piercing import verify


SUITE = Path(__file__).resolve().parent
NATIVE_ROOM = 'effceaaf4c7d4cc39e3022cbf91fd3b3'
TRACES = {
    'default_integration_regression': (1261, '16caf533320ea3180fef9ef4c0c57225fb9af93de60cf04ccfddfdf5223ffb70'),
    'test_expanded_cardinal_offline': (372, 'd27a6edf1f2b6e8c80b50f8b7fdd36c3589156d7f07cd497bbfb656f1467390c'),
}
TESTS = (*TRACES, 'test_piercing_missile_offline', 'test_piercing_room_offline', 'test_boss_attacks_offline')


def replay(dll, project, scratch):
    source = project / 'maps/EntryMap/script'
    script_dir = scratch / 'maps/EntryMap/script'
    script_dir.mkdir(parents=True)
    for file in source.glob('mifa*.lua'):
        shutil.copyfile(file, script_dir / file.name)
    test_dir = scratch / 'playtest_assets'
    test_dir.mkdir()
    for test in TESTS:
        shutil.copyfile(SUITE / (test + '.lua'), test_dir / (test + '.lua'))
    runs = {}
    for test in TESTS:
        args = [sys.executable, '-B', '-X', 'utf8', str(SUITE / 'run_lua54.py'), str(scratch), test, str(dll)]
        if test in TRACES:
            args.append('--trace')
        proc = subprocess.run(args, capture_output=True)
        stdout = proc.stdout.replace(b'\r\n', b'\n')
        if proc.returncode:
            raise RuntimeError(f'{test}: {stdout.decode("utf-8", "replace")} {proc.stderr.decode("utf-8", "replace")}')
        lines = stdout.decode('utf-8').splitlines()
        runs[test] = {'checks': [line for line in lines if not line.startswith('TRACE ')]}
        if test in TRACES:
            events = sum(line.startswith('TRACE ') for line in lines)
            digest = hashlib.sha256(stdout).hexdigest()
            if (events, digest) != TRACES[test]:
                raise ValueError(f'{test} historical trace differs: {events} events, {digest}')
            runs[test].update(events=events, sha256=digest)
    return runs


def check_receipts(source, scratch):
    positive = verify(source, 2)
    copied = scratch / NATIVE_ROOM
    copied.mkdir()
    for log in source.glob('lua_player*.log'):
        shutil.copyfile(log, copied / log.name)
    second = next(copied.glob('lua_player02*.log'))
    raw = second.read_bytes()
    corrupted = raw.replace(b'actual=506.00', b'actual=505.00', 1)
    if corrupted == raw:
        raise ValueError('Missing P2 damage receipt for the negative control')
    second.write_bytes(corrupted)
    try:
        verify(copied, 2)
    except ValueError as exc:
        return {'archived_room': positive, 'rejected_altered_p2_damage': str(exc)}
    raise ValueError('The verifier accepted the altered P2 damage receipt')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dll', type=Path, help='Y3 Engine/Binaries/Win64/lua54.dll')
    parser.add_argument('--project', type=Path, help='Production folder containing header.project')
    parser.add_argument('--output', type=Path, help='Optional result JSON path')
    args = parser.parse_args()
    project = args.project or next(p for p in SUITE.parents if (p / 'header.project').is_file())
    if not (project / 'maps/EntryMap/script/mifa_combat.lua').is_file():
        parser.error('Production project has no mifa_combat.lua')
    dll = args.dll.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='mifa_sp011_replay_') as tmp:
        scratch = Path(tmp)
        result = {'lua54_sha256': hashlib.sha256(dll.read_bytes()).hexdigest(),
                  'tests': replay(dll, project, scratch),
                  'receipts': check_receipts(SUITE.parent / NATIVE_ROOM, scratch)}
    text = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(text, encoding='utf-8')
    print(text, end='')


if __name__ == '__main__':
    main()

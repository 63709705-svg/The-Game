"""Exercise the real installer and launcher's preparation branch using an isolated, offline game directory."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@contextmanager
def replace(path, value):
    previous = path.read_bytes()
    if value is None:
        path.unlink()
    else:
        path.write_bytes(value)
    try:
        yield
    finally:
        path.write_bytes(previous)


def mutate(path, edit):
    data = json.loads(path.read_bytes())
    edit(data)
    return replace(path, json.dumps(data).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--shell', default='powershell')
    args = parser.parse_args()
    assets = Path(__file__).resolve().parent
    catalog = json.loads((assets / 'resource_dependencies.json').read_bytes())
    expected_ids = {}
    edge_count = 0
    for bundle in catalog['bundles'].values():
        for kind, rows in bundle.items():
            expected_ids.setdefault(kind, set()).update(map(int, rows))
            edge_count += sum(map(len, rows.values()))
    file_count = len(catalog['files'])
    with tempfile.TemporaryDirectory(prefix='MifaResourcePreflight-') as work:
        project = Path(work, 'project')
        bundles = project / 'playtest_assets'
        bundles.mkdir(parents=True)
        game = Path(work, 'game')
        cache = game / 'LocalData/OfficialShopResource'
        engine_marker = game / 'Engine/Binaries/Win64/Game_x64h.exe'
        engine_marker.parent.mkdir(parents=True)
        engine_marker.touch()
        shutil.copy2(assets.parent / 'Playtest.ps1', project)
        shutil.copy2(assets.parent / 'header.project', project)
        map_file = project / 'maps/EntryMap/script/mifa_resource_catalog.lua'
        map_file.parent.mkdir(parents=True)
        shutil.copy2(assets.parent / map_file.relative_to(project), map_file)
        for name in ('resource_dependencies.json', 'resource_preflight.ps1', 'initialize_resources.ps1', 'y3_local.ps1'):
            shutil.copy2(assets / name, bundles)
        for name in catalog['bundles']:
            shutil.copytree(assets / name, bundles / name)

        def exercise(case, command, expected=(), *, reject=False):
            entry = bundles / 'initialize_resources.ps1' if command == '-VerifyOnly' else project / 'Playtest.ps1'
            params = command if command == '-VerifyOnly' else '-GameDir $env:MIFA_TEST_GAME ' + command
            ps = ("[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
                  "$ErrorActionPreference='Stop'; try { & $env:MIFA_TEST_ENTRY " + params +
                  " } catch { [Console]::WriteLine($_.Exception.Message); exit 1 }")
            result = subprocess.run([args.shell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ps],
                                    env={**os.environ, 'MIFA_TEST_ENTRY': str(entry), 'MIFA_TEST_GAME': str(game)},
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
            output = result.stdout.decode('utf-8')
            print(f'\n[{case}] {entry.name} {params} -> exit {result.returncode}\n{output.strip()}', flush=True)
            assert (result.returncode != 0) == reject and all(text in output for text in expected)
            if reject:
                assert not cache.exists(), 'bad package created a target cache'
                print('target_cache=absent', flush=True)

        exercise('verify', '-VerifyOnly', [f"{len(catalog['bundles'])} bundles",
                                           f'{edge_count} resource dependencies', f'{file_count} files'])
        assert not cache.exists()
        audio = bundles / 'feedback_audio/manifest.json'
        sound_row = json.loads(audio.read_bytes())['objects']['134299892']
        manifest = bundles / 'en_005/manifest.json'
        fx = '101743'
        # Use a file with only one physical provider, although other resources may depend on it.
        unique_file = next(f for f in catalog['bundles']['en_005']['effect_id'][fx]
                           if sum((bundles / b / f).is_file() for b in catalog['bundles']) == 1)
        with replace(bundles / 'en_005' / unique_file, None):
            exercise('missing-file', '-PrepareOnly', [f'en_005.files[{unique_file}]', f'effect_id[{fx}].dependencies'], reject=True)
            with mutate(manifest, lambda data: data['files'].pop(unique_file)):
                exercise('missing-dependency-and-manifest-row', '-Solo -GameCamera',
                         [f'en_005.effect_id[{fx}].dependencies[{unique_file}]'], reject=True)
        with mutate(manifest, lambda data: data['effect_id'].remove(int(fx))):
            exercise('missing-resource-id', '-PrepareOnly', [f'en_005.effect_id[{fx}]', 'missing required resource ID'], reject=True)
        with mutate(manifest, lambda data: data['files'].__setitem__(unique_file, ['0' * 32, 1])):
            exercise('bad-signature', '-PrepareOnly', [f'en_005.files[{unique_file}]', 'differs from official'], reject=True)
        with mutate(audio, lambda data: data['objects']['134299892'].update(source=999999)):
            with mutate(audio, lambda data: data['aliases'].update(hurt='missing_cue')):
                exercise('two-sound-dependency-errors', '-PrepareOnly',
                         ['objects[134299892].source', '999999', 'aliases[hurt]', 'missing_cue'], reject=True)
        wrong_sound = json.loads(audio.read_bytes())['objects']['134299893']['file']
        with mutate(audio, lambda data: data['objects']['134299892'].update(file=wrong_sound)):
            exercise('sound-file-from-different-source', '-PrepareOnly',
                     ['objects[134299892].file', str(sound_row['source'])], reject=True)
        map_text = map_file.read_text('utf-8')
        wrong_kind = map_text.replace('        [101743] = true,\n', '').replace(
            '    icon_id = {\n', '    icon_id = {\n        [101743] = true,\n')
        with replace(map_file, wrong_kind.encode()):
            exercise('map-id-in-wrong-kind', '-PrepareOnly',
                     ['mifa_resource_catalog.lua.effect_id[101743]', 'mifa_resource_catalog.lua.icon_id[101743]'], reject=True)
        with replace(map_file, map_text.replace('    effect_id = {', '    EFFECT_ID = {').encode()):
            exercise('map-kind-case-sensitive', '-PrepareOnly', ['mifa_resource_catalog.lua.EFFECT_ID', 'unknown resource kind'], reject=True)
        exercise('clean-install', '-PrepareOnly', [f'installed {file_count} new files'])
        for file, (md5, length) in catalog['files'].items():
            dest = (cache if file.startswith(('Char/', 'Sounds/LooseFiles/')) else cache / 'OfficialShop.local') / file
            content = dest.read_bytes()
            assert len(content) == length and hashlib.md5(content).hexdigest() == md5, file
        mapping = json.loads((cache / 'res_map').read_bytes())
        assert {kind: set(values) for kind, values in mapping.items()} == expected_ids
        id_count = sum(map(len, expected_ids.values()))
        assert sum(map(len, mapping.values())) == id_count
        patch = json.loads((cache / 'patchlist_windows64_normal.txt').read_bytes())['common']
        assert patch == catalog['files']
        print(f'disk_verified files={file_count} resource_ids={id_count} dependency_edges={edge_count}')
        before = {p.relative_to(cache): digest(p) for p in cache.rglob('*') if p.is_file()}
        exercise('idempotent-install', '-PrepareOnly', ['installed 0 new files'])
        after = {p.relative_to(cache): digest(p) for p in cache.rglob('*') if p.is_file()}
        assert before == after
        print(f'reinstall_files_and_indexes_unchanged={len(before)}')
        print('PASS 11 cases')


if __name__ == '__main__':
    main()

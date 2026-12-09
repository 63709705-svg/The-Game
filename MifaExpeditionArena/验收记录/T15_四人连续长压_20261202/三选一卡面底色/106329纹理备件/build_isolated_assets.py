"""Rebuild the standalone 106329 bundle and rehearse the existing project installer in a disposable game directory."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
ASSETS = PROJECT / 'playtest_assets'
STAGE = PROJECT.parent / '.mifa_106329_resources'
TEXTURE = '5c/5c09fd9b-7cf7-51b4-b064-bf1e353df7a7.6'
BUNDLES = ('stone_rail_100491', 'mp_001', 'mp_001_props', 'mp_001_scenery', 'en_005', 'ob_009',
           'area_spells', 'spell_icons', 'element_art', 'boss_art', 'boss_attack_audio', 'feedback_audio')


def read_json(path):
    return json.loads(path.read_text('utf-8-sig'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(game):
    cache = game / 'LocalData/OfficialShopResource'
    mapping = cache / 'res_map'
    patch = cache / 'patchlist_windows64_normal.txt'
    texture = cache / 'OfficialShop.local' / TEXTURE
    roles = read_json(mapping)
    files = read_json(patch)['common']
    return dict(icons=roles['icon_id'], patch_files=len(files), role_sha256=sha(mapping), patch_sha256=sha(patch),
                texture_patch_entry=files.get(TEXTURE), texture_sha256=sha(texture) if texture.exists() else None)


def install(initializer, scratch):
    argv = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(initializer), '-GameDir', str(scratch)]
    return subprocess.run(argv, check=True, capture_output=True, encoding='utf8', errors='replace').stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('installed_game', type=Path, help='Reference installation used read-only to identify the pre-test cache.')
    game = parser.parse_args().installed_game.resolve(strict=True)
    assert game != STAGE and game not in STAGE.parents
    source = snapshot(game)
    before = read_json(ASSETS / 'spell_icons/manifest.json')
    after = read_json(HERE / 'manifest.json')
    assert (ASSETS / 'spell_icons/manifest.json').read_bytes() == (HERE / 'manifest-before.json').read_bytes()
    assert after == dict(before, icon_id=before['icon_id'] + [106329],
                          files={**before['files'], TEXTURE: ['c8db79cbaaeeed1f082570e15e50d304', 240]})
    STAGE.mkdir(exist_ok=True)
    initializer = STAGE / 'initialize_resources.ps1'
    shutil.copyfile(ASSETS / initializer.name, initializer)
    files = {}
    for bundle in BUNDLES:
        dest = STAGE / bundle
        dest.mkdir(exist_ok=True)
        manifest_path = (HERE if bundle == 'spell_icons' else ASSETS / bundle) / 'manifest.json'
        shutil.copyfile(manifest_path, dest / 'manifest.json')
        for rel, sig in read_json(manifest_path)['files'].items():
            target = (dest / rel).resolve()
            assert dest in target.parents
            target.parent.mkdir(parents=True, exist_ok=True)
            src = (HERE if rel == TEXTURE else ASSETS / bundle) / rel
            shutil.copyfile(src, target)
            box = target.read_bytes()
            assert sig == [hashlib.md5(box).hexdigest(), len(box)]
            assert rel not in files or files[rel] == sig
            files[rel] = sig
    baseline_files = set().union(*(read_json(ASSETS / bundle / 'manifest.json')['files'] for bundle in BUNDLES))
    assert set(files) == baseline_files | {TEXTURE} and TEXTURE not in baseline_files
    assert sha(initializer) == sha(ASSETS / initializer.name)
    with tempfile.TemporaryDirectory(prefix='.mifa_106329_sim_', dir=PROJECT.parent) as directory:
        scratch = Path(directory).resolve()
        assert PROJECT.parent == scratch.parent and game != scratch
        base_receipt = install(ASSETS / initializer.name, scratch)
        cache = scratch / 'LocalData/OfficialShopResource'
        base_map = read_json(cache / 'res_map')
        base_patch = read_json(cache / 'patchlist_windows64_normal.txt')
        base = snapshot(scratch)
        applied_receipt = install(initializer, scratch)
        new_map = read_json(cache / 'res_map')
        new_patch = read_json(cache / 'patchlist_windows64_normal.txt')
        expected_map = dict(base_map, icon_id=base_map['icon_id'] + [106329])
        expected_patch = dict(base_patch, common={**base_patch['common'], TEXTURE: files[TEXTURE]})
        assert new_map == expected_map and new_patch == expected_patch
        changed = snapshot(scratch)
        repeat_receipt = install(initializer, scratch)
        assert snapshot(scratch) == changed
        assert changed['texture_sha256'] == sha(HERE / TEXTURE)
        assert 'installed 1 new files.' in applied_receipt and 'installed 0 new files.' in repeat_receipt
    assert source == snapshot(game)
    compact = {key: value for key, value in source.items() if key != 'icons'}
    compact.update(icons=len(source['icons']), registered_106329=106329 in source['icons'], registered_901142=901142 in source['icons'],
                   registered_905073=905073 in source['icons'])
    report = dict(real_install_read_only=compact, installer_sha256=sha(initializer), bundles=len(BUNDLES), unique_files=len(files),
                  existing_game_assets_changed=False, worktree_scratch=dict(baseline=base_receipt, first=applied_receipt, second=repeat_receipt,
                  new_icon=106329, added_patch_file=TEXTURE, file_sha256=changed['texture_sha256'],
                  old_files=base['patch_files'], new_files=changed['patch_files'], other_indices_equal=True,
                  old_spell_icons_manifest_sha256=sha(HERE / 'manifest-before.json'), new_spell_icons_manifest_sha256=sha(HERE / 'manifest.json')))
    (HERE / '本地隔离预演.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', 'utf8')
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()

"""One reversible native 106329 experiment. The CLI accepts no installation or backup path."""
import argparse
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_isolated_assets as stage


GAME = Path(r'D:\Program Files\y3\games\2.0\game')
RECEIPT = stage.HERE / '本机106329试验备份'
INDEXES = ('res_map', 'patchlist_windows64_normal.txt')
TEXTURE_SHA = '6ce8e2e1bf8d5545a2eef9e416eecf2af59edf5300625031582c3374c642a9d6'
TEXTURE_SIG = ['c8db79cbaaeeed1f082570e15e50d304', 240]
INSTALLER_SHA = '93e065c1492e054feefda3066b881a7e707f9f048f118418ff7c5824c1328bc1'


def demand(condition, error):
    if not condition:
        raise RuntimeError(error)


def ensure_stopped():
    query = """$ErrorActionPreference='Stop'
    $names=@('Game_x64h','Game_x64','game','Editor','EditorLauncher','EngineLauncher')
    Get-Process | Where-Object { $_.ProcessName -in $names } | ForEach-Object {
      $exe=$_.Path
      if (!$exe -or $exe.StartsWith('D:\\Program Files\\y3\\',[StringComparison]::OrdinalIgnoreCase)) {
        Write-Output ($_.ProcessName+' '+$_.Id)
      }
    }"""
    output = subprocess.run(['powershell', '-NoProfile', '-Command', query],
                            check=True, capture_output=True, text=True).stdout.strip()
    demand(not output, f'Close the matching Y3 game/editor processes first: {output}')


@contextmanager
def installation_lock(cache):
    # Identical namespace and key to initialize_resources.ps1. Never hold it when invoking that initializer.
    tag = hashlib.sha256(str(cache).upper().encode('utf8')).hexdigest().upper()
    lib = ctypes.WinDLL('kernel32', use_last_error=True)
    lib.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    lib.CreateMutexW.restype = wintypes.HANDLE
    lib.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    lib.WaitForSingleObject.restype = wintypes.DWORD
    lib.ReleaseMutex.argtypes = lib.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = lib.CreateMutexW(None, False, 'Local\\MifaOfficialResources_' + tag)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        result = lib.WaitForSingleObject(handle, 10000)
        demand(result in (0, 128), 'Resource initializer is busy')
        try:
            yield
        finally:
            lib.ReleaseMutex(handle)
    finally:
        lib.CloseHandle(handle)


def atomically_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        tmp = Path(temp.name)
        temp.write(data)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def file_sha(path):
    return stage.sha(path) if path.is_file() else None


class Trial:
    def __init__(self, game, receipt, stopped):
        self.game, self.receipt, self.stopped = game, receipt, stopped
        self.cache = game / 'LocalData/OfficialShopResource'
        self.texture = self.cache / 'OfficialShop.local' / stage.TEXTURE
        for path in (game, self.cache, self.texture, receipt, *(self.cache / name for name in INDEXES)):
            demand(path.resolve() == path, 'Unexpected link or redirected installation or evidence directory')
        self.record = receipt / '试验状态.json'

    def fingerprints(self):
        return {name: file_sha(self.cache / name) for name in INDEXES} | {'texture': file_sha(self.texture)}

    def save(self, state):
        atomically_write(self.record, (json.dumps(state, indent=2, ensure_ascii=False) + '\n').encode('utf8'))

    def state(self):
        value = stage.read_json(self.record)
        demand(value['game'] == str(self.game), 'Saved trial points to another game')
        for name in INDEXES:
            backup = self.receipt / name
            demand(backup.resolve() == backup and file_sha(backup) == value['before'][name], 'Index backup changed')
        return value

    def baseline(self):
        roles = stage.read_json(self.cache / INDEXES[0])
        patch = stage.read_json(self.cache / INDEXES[1])['common']
        demand(not self.texture.exists() and not self.texture.is_symlink() and 106329 not in roles['icon_id']
               and stage.TEXTURE not in patch, '106329 already allocated by another source')
        for bundle in stage.BUNDLES:
            manifest = stage.read_json(stage.ASSETS / bundle / 'manifest.json')
            for kind in ('model_id', 'terrain_id', 'effect_id', 'icon_id', 'sound_id'):
                expected = manifest.get(kind, [])
                demand(set(expected if isinstance(expected, list) else [expected]) <= set(roles.get(kind, [])),
                       'Original project IDs are incomplete')
            for rel, sig in manifest['files'].items():
                root = self.cache if rel.startswith(('Char/', 'Sounds/LooseFiles/')) else self.cache / 'OfficialShop.local'
                dest = root / rel
                demand(dest.is_file() and dest.resolve() == dest and patch.get(rel) == sig and
                       len(box := dest.read_bytes()) == sig[1] and hashlib.md5(box).hexdigest() == sig[0],
                       f'Original project cache needs separate repair: {rel}')

    def backup(self):
        with installation_lock(self.cache):
            self.stopped()
            if self.record.exists():
                state = self.state()
                demand(state['status'] == 'backed_up' and self.fingerprints() == state['before'], 'Previous trial already recorded')
                return
            self.baseline()
            before = self.fingerprints()
            self.receipt.mkdir(exist_ok=True)
            for name in INDEXES:
                target, src = self.receipt / name, self.cache / name
                demand(target.resolve() == target, 'Redirected backup')
                if not target.exists():
                    with target.open('xb') as stream:
                        stream.write(src.read_bytes())
                demand(file_sha(target) == before[name], 'Existing backup differs')
            demand(self.fingerprints() == before, 'Game cache changed during backup')
            self.save({'game': str(self.game), 'status': 'backed_up', 'before': before})

    def verify_added(self):
        before_roles = stage.read_json(self.receipt / INDEXES[0])
        before_patch = stage.read_json(self.receipt / INDEXES[1])
        before_roles['icon_id'].append(106329)
        before_patch['common'][stage.TEXTURE] = TEXTURE_SIG
        demand(stage.read_json(self.cache / INDEXES[0]) == before_roles, 'Game resource map differs outside the one new ID')
        demand(stage.read_json(self.cache / INDEXES[1]) == before_patch, 'Game patchlist differs outside the one new texture')
        demand(file_sha(self.texture) == TEXTURE_SHA, 'Installed texture hash does not match the official original')

    def install(self):
        self.backup()
        with installation_lock(self.cache):
            state = self.state()
            self.stopped()
            demand(self.fingerprints() == state['before'], 'Cache changed after backup')
            initializer = stage.STAGE / 'initialize_resources.ps1'
            demand(file_sha(initializer) == INSTALLER_SHA and
                   file_sha(stage.STAGE / 'spell_icons' / stage.TEXTURE) == TEXTURE_SHA, 'Trial package differs')
            for bundle in stage.BUNDLES:
                original = (stage.HERE if bundle == 'spell_icons' else stage.ASSETS / bundle) / 'manifest.json'
                demand(file_sha(stage.STAGE / bundle / 'manifest.json') == file_sha(original), 'Trial manifest differs')
            self.save(dict(state, status='installing'))
        receipt = stage.install(initializer, self.game)
        with installation_lock(self.cache):
            self.stopped()
            self.verify_added()
            demand('installed 1 new files.' in receipt, 'Project installer received unexpected changes')
            self.save(dict(state, status='installed', after=self.fingerprints(), initializer=receipt))

    def perform(self, action):
        if action == 'install':
            return self.install()
        if action == 'backup':
            return self.backup()
        with installation_lock(self.cache):
            self.stopped()
            state = self.state()
            current = self.fingerprints()
            after = state.get('after')
            if action == 'verify':
                demand(state['status'] == 'installed' and current == after, 'Saved post-install fingerprints are unavailable or stale')
                self.verify_added()
                return
            demand(action == 'rollback' and state['status'] in ('installed', 'rolling_back', 'restored'), 'No validated trial to roll back')
            if state['status'] == 'restored':
                demand(current == state['before'], 'The game was updated after restoration')
                return
            if state['status'] == 'installed':
                demand(current == after, 'Cache changed after installation; preserving all current data')
                self.verify_added()
                self.save(dict(state, status='rolling_back'))
            for k in (*INDEXES, 'texture'):
                demand(current[k] in (after[k], state['before'][k]), 'Cache changed during rollback; preserving current data')
            for name in INDEXES:
                demand(self.fingerprints() == current, 'Cache changed concurrently')
                if current[name] != state['before'][name]:
                    data = (self.receipt / name).read_bytes()
                    demand(hashlib.sha256(data).hexdigest() == state['before'][name], 'Backup no longer matches')
                    atomically_write(self.cache / name, data)
                    current[name] = state['before'][name]
            demand(self.fingerprints() == current, 'Cache changed concurrently')
            if current['texture'] is not None:
                demand(current['texture'] == TEXTURE_SHA, 'Unrelated texture')
                self.texture.unlink()
            demand(self.fingerprints() == state['before'], 'Game cache did not return to original fingerprints')
            self.save(dict(state, status='restored'))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=['backup', 'install', 'verify', 'rollback'])
    action = ap.parse_args().action
    trial = Trial(GAME, RECEIPT, ensure_stopped)
    trial.perform(action)
    print(json.dumps(trial.state(), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()

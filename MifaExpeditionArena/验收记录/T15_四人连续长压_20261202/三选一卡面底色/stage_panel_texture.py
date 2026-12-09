"""Extract the verified 106329 stock tile into this evidence directory only."""
import argparse
import hashlib
import json
import struct
from pathlib import Path


ICON = 106329
FILE = '5c/5c09fd9b-7cf7-51b4-b064-bf1e353df7a7.6'
MD5 = 'c8db79cbaaeeed1f082570e15e50d304'
SHA256 = '6ce8e2e1bf8d5545a2eef9e416eecf2af59edf5300625031582c3374c642a9d6'


def locate(index):
    version, count = struct.unpack_from('<II', index)
    assert version == 1
    pos = 8
    for _ in range(count):
        length, = struct.unpack_from('<H', index, pos)
        name = index[pos + 2:pos + 2 + length].decode('utf8').removeprefix('Package/')
        offset, size, _ = struct.unpack_from('<III', index, pos + 2 + length)
        if name == FILE:
            return offset, size
        pos += 14 + length
    raise ValueError(f'{FILE} absent in this installation')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    game = parser.parse_args().game
    package = game / 'Package'
    manifest = json.loads((package / 'patchlist_windows64_normal.txt').read_text('utf-8-sig'))['common']
    assert manifest[FILE] == [MD5, 240]
    offset, length = locate((package / 'Resources.mpkinfo').read_bytes())
    assert length == 240
    for bundle in sorted(package.glob('Resources*.mpk')):
        with bundle.open('rb') as stream:
            stream.seek(offset)
            texture = stream.read(length)
        if hashlib.sha256(texture).hexdigest() == SHA256 and hashlib.md5(texture).hexdigest() == MD5:
            break
    else:
        raise ValueError('Installed texture does not match both reference digests')
    dest = Path(__file__).resolve().parent / '106329纹理备件'
    (dest / FILE).parent.mkdir(parents=True, exist_ok=True)
    (dest / FILE).write_bytes(texture)
    (dest / 'manifest-entry.json').write_text(json.dumps({'icon_id': [ICON], 'files': {FILE: [MD5, length]}}, indent=2) + '\n', 'utf8')
    project = Path(__file__).resolve().parents[3]
    current = (project / 'playtest_assets/spell_icons/manifest.json').read_bytes()
    merged = json.loads(current.decode('utf-8-sig'))
    assert ICON not in merged['icon_id'] and FILE not in merged['files']
    merged['icon_id'].append(ICON)
    merged['files'][FILE] = [MD5, length]
    (dest / 'manifest-before.json').write_bytes(current)
    (dest / 'manifest.json').write_text(json.dumps(merged, indent=2) + '\n', 'utf8')
    print(f'{ICON}: {bundle.name}, {length} bytes, SHA-256 {SHA256}')


if __name__ == '__main__':
    main()

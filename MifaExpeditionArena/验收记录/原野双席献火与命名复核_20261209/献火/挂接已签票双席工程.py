"""Temporarily attach a prepared pair check to an existing, stopped private editor project."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

def digest(data):
    return hashlib.sha256(data).hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('prepared',type=Path)
    parser.add_argument('room',type=Path)
    parser.add_argument('--restore',action='store_true')
    args=parser.parse_args()
    room,prepared=args.room.resolve(),args.prepared.resolve()
    assert room!=prepared and room.parent.name.startswith('MifaCapacity-') and prepared.parent.name.startswith('MifaCapacity-')
    assert (room/'.mifa-capacity-fixture.json').is_file() and (prepared/'.mifa-clean-playtest.json').is_file()
    folder=room/'.mifa-firerite-naming-round-backup'
    state=folder/'sources.json'
    if args.restore:
        rows=json.loads(state.read_text('utf8'))
        for relative, hashes in rows.items():
            target=room/relative
            original=folder/relative
            if digest(target.read_bytes())!=hashes['installed'] or digest(original.read_bytes())!=hashes['original']:
                raise RuntimeError(f'Unexpected source changed: {relative}')
        for relative in rows:
            shutil.copy2(folder/relative,room/relative)
        (folder/'restored').write_text('original private files restored',encoding='utf8')
        return
    if folder.exists():
        raise ValueError('Choose a new independent stage or rearm the completed private fixture explicitly')
    folder.mkdir()
    rows={}
    # The only existing files this test replaces get a byte-for-byte backup.
    for name in ('mifa_arena.lua','mifa_falling_view.lua','mifa_seal_view.lua','mifa_choice_view.lua'):
        relative='maps/EntryMap/script/'+name
        original=folder/relative
        original.parent.mkdir(exist_ok=True,parents=True)
        shutil.copy2(room/relative,original)
        shutil.copy2(prepared/relative,room/relative)
        rows[relative]={'installed':digest((room/relative).read_bytes()),'original':digest(original.read_bytes())}
    state.write_text(json.dumps(rows,indent=2),encoding='utf8')
    for sub,pattern in [('maps/EntryMap/script','*.lua'),('playtest_assets','*.py')]:
        for p in (prepared/sub).glob(pattern):
            dest=room/sub/p.name
            if not dest.exists():
                shutil.copy2(p,dest)
    shutil.copy2(prepared/'playtest_assets/run_check.py',room/'playtest_assets/run_firerite.py')
    shutil.copy2(prepared/'playtest_assets/verify_firerite.py',room/'playtest_assets/verify_firerite.py')
    shutil.copy2(prepared/'maps/EntryMap/script/mifa_firerite_check.lua',room/'maps/EntryMap/script/mifa_firerite_check.lua')
    ps=(prepared/'Playtest.ps1').read_bytes()
    assert ps.count(b"'run_check.py'")==1
    (room/'PlayFirerite.ps1').write_bytes(ps.replace(b"'run_check.py'",b"'run_firerite.py'"))
    print(room/'PlayFirerite.ps1')

if __name__=='__main__':
    main()

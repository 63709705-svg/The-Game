"""Attach the camera-hold fixture to an already authorized, stopped private pair project and undo it after the run."""
import argparse
from pathlib import Path
import hashlib
import json
import shutil

HERE=Path(__file__).resolve().parent
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('room',type=Path)
p.add_argument('--restore',action='store_true')
args=p.parse_args()
room=args.room.resolve()
assert room.parent.name.startswith('MifaCapacity-') and (room/'.mifa-capacity-fixture.json').exists()
backup=room/'.mifa-rite-camera-hold'
manifest=backup/'sources.json'
names=['maps/EntryMap/script/mifa_arena.lua','maps/EntryMap/script/mifa_firerite_check.lua',
       'playtest_assets/verify_firerite.py','playtest_assets/run_firerite.py']
if args.restore:
    saved=json.loads(manifest.read_text('utf8'))
    for name in names:
        assert hashlib.sha256((room/name).read_bytes()).hexdigest()==saved[name]['installed']
        assert hashlib.sha256((backup/name).read_bytes()).hexdigest()==saved[name]['original']
    for name in names:
        shutil.copy2(backup/name,room/name)
else:
    assert not backup.exists()
    src={name:(room/name).read_bytes() for name in names}
    arena=b'input_context.fire_rite=fire_rite'
    assert src[names[0]].count(arena)==1
    install={
        names[0]:src[names[0]].replace(arena,arena+b"""
                input_context.revisit_fire_window=function()
                    assert(round==1 and tick<120 and training.phase()=='battle' and fire_rite.state().phase=='waiting')
                    record('RITE_VISUAL_SEEK',('from=%d to=7990'):format(tick))
                    tick=7990
                end"""),
        names[1]:(HERE/'mifa_firerite_check.lua').read_bytes(),
        names[2]:(HERE/'verify_firerite.py').read_bytes(),
    }
    stage=b'"open", "three", "awards", "after", "restart"'
    assert src[names[3]].count(stage)==1
    install[names[3]]=src[names[3]].replace(stage,b'"open", "three", "three_hold", "awards", "after", "restart"')
    backup.mkdir()
    state={}
    for name in names:
        (backup/name).parent.mkdir(parents=True,exist_ok=True)
        (backup/name).write_bytes(src[name])
        state[name]={'original':hashlib.sha256(src[name]).hexdigest(),'installed':hashlib.sha256(install[name]).hexdigest()}
    manifest.write_text(json.dumps(state,indent=2),encoding='utf8')
    for name in names:
        (room/name).write_bytes(install[name])
print(room)

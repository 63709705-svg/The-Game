"""Install a reversible, isolated dual-client observer in a stopped Y3 capacity-test project."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
GAME = next(p for p in HERE.parents if (p/'Playtest.ps1').is_file())
REL = Path('maps/EntryMap/script')
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('room', type=Path)
p.add_argument('mode', choices=['baseline','production','restore'])
args = p.parse_args()
room = args.room.resolve()
assert room != GAME and room.parent.name.startswith('MifaCapacity-') and (room/'.mifa-capacity-fixture.json').is_file()
backup = room/'.mifa-projectile-cross'
manifest = backup/'sources.json'
digest = lambda data: hashlib.sha256(data).hexdigest()


def single(s, before, after):
    if s.count(before) != 1:
        raise ValueError(before)
    return s.replace(before, after)


def install(outputs):
    if not manifest.exists():
        assert not backup.exists()
        backup.mkdir()
        state = {}
        for name in outputs:
            target = room/name
            old = None
            if target.exists():
                (backup/name).parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(target,backup/name)
                old = digest(target.read_bytes())
            state[str(name)] = {'original':old, 'installed':old}
    else:
        state = json.loads(manifest.read_bytes())
    assert set(state) == {str(name) for name in outputs}
    for name,row in state.items():
        target = room/name
        assert (digest(target.read_bytes()) if target.exists() else None) == row['installed'], name
    for name, data in outputs.items():
        (room/name).write_bytes(data)
        state[str(name)]['installed'] = digest(data)
    manifest.write_text(json.dumps(state, indent=2), encoding='utf-8')


if args.mode == 'restore':
    state = json.loads(manifest.read_bytes())
    for name,row in state.items():
        target = room/name
        assert target.resolve().is_relative_to(room)
        current = digest(target.read_bytes()) if target.is_file() else None
        assert current in (row['installed'],row['original']), name
        if row['original'] is not None:
            assert digest((backup/name).read_bytes()) == row['original']
    for name,row in state.items():
        target = room/name
        if row['original'] is None:
            target.unlink(missing_ok=True)
        else:
            shutil.copy2(backup/name,target)
    assert all((digest((room/name).read_bytes()) if (room/name).is_file() else None) == row['original'] for name,row in state.items())
    for row in state.values():
        row['installed'] = row['original']
    manifest.write_text(json.dumps(state, indent=2), encoding='utf-8')
    print('Restored private integration:',len(state))
    raise SystemExit()

baseline = args.mode == 'baseline'
spitter = (HERE/'原版_mifa_spitter.lua' if baseline else GAME/REL/'mifa_spitter.lua').read_bytes()
if baseline:
    assert digest(spitter)=='5fdf4e71201fdd463034fce780f3794d013cc5ed67fa3c2031b312723f1c4494'
else:
    assert b"'clash'" in spitter
enemies = (GAME/REL/'mifa_enemy.lua').read_text(encoding='utf-8-sig')
anchor='    function api.spawn(x,y,opts)'
enemies=single(enemies,anchor,"""    function api.probe_lock(actor,hero)
        for _,mob in ipairs(active) do
            if mob.actor==actor then
                ranged.think(mob,ctx.tick(),hero,actor.unit:get_point():get_distance_with(hero.unit:get_point()))
                return assert(mob.spit_warning,'original warning not created').key
            end
        end
        error('fixture actor missing')
    end
"""+anchor)
ps=(GAME/'Playtest.ps1').read_text(encoding='utf-8-sig').replace('CheckDuoRoles','CheckCrossProjectiles')
ps=single(ps,"elseif ($CheckCrossProjectiles) { 'duoroles' }","elseif ($CheckCrossProjectiles) { 'crossprojectiles' }")
ps=single(ps,"'run_check.py'","'run_cross_projectiles.py'")
runner=(GAME/'playtest_assets/run_check.py').read_text(encoding='utf-8-sig')
runner=single(runner,'PARTY_FRAME_SUITES =',"SUITES['crossprojectiles']=('CROSS_END','cross','')\nPARTY_FRAME_SUITES =")
runner=single(runner,'SPELL_PAIR_SUITES = {','SPELL_PAIR_SUITES = {"crossprojectiles", ')
runner=single(runner,'if args.suite == "duoroles" else f"lua_mifa_{args.suite}@yes"','if args.suite in ("duoroles","crossprojectiles") else f"lua_mifa_{args.suite}@yes"')
runner=single(runner,'    elif args.suite == "duoroles":\n','    elif args.suite == "crossprojectiles":\n        names = [f"p{seat}_{stage}_{frame}" for seat in (1,2) for stage in ("head","offset","same") for frame in ("inbound","after")]\n    elif args.suite == "duoroles":\n')
install({REL/'mifa_spitter.lua':spitter, REL/'mifa_enemy.lua':enemies.encode(),
    REL/'mifa_duo_roles_check.lua':b"return require 'mifa_cross_projectiles_check'\n",
    REL/'mifa_cross_projectiles_check.lua':(HERE/'mifa_cross_projectiles_check.lua').read_bytes(),
    REL/'mifa_cross_expected_original.lua':('return '+('true' if baseline else 'false')+'\n').encode(),
    Path('playtest_assets/run_cross_projectiles.py'):runner.encode(),
    Path('PlayCrossProjectiles.ps1'):ps.encode('utf-8-sig')})
print(args.mode, digest(spitter))


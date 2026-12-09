"""Mount the normal meadow runtime plus a near-window scenario in a stopped private Y3 project."""
import argparse
from pathlib import Path
import hashlib
import json
import shutil

HERE=Path(__file__).resolve().parent
GAME=next(p for p in HERE.parents if (p/'Playtest.ps1').is_file())
REL=Path('maps/EntryMap/script')
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('room',type=Path)
p.add_argument('--restore',action='store_true')
p.add_argument('--natural',action='store_true')
p.add_argument('--visual',action='store_true')
p.add_argument('--quick-choices',action='store_true')
args=p.parse_args()
assert not args.quick_choices or args.natural
room=args.room.resolve()
assert room!=GAME and room.parent.name.startswith('MifaCapacity-') and (room/'.mifa-capacity-fixture.json').is_file()
backup=room/'.mifa-boss-crossover'
manifest=backup/'sources.json'
def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else None

def single(text,old,new):
    assert text.count(old)==1,old
    return text.replace(old,new)

if args.restore:
    rows=json.loads(manifest.read_bytes())
    for name,row in rows.items():
        target=room/name
        assert target.resolve().is_relative_to(room) and sha(target) in (row['installed'],row['original'])
        assert sha(backup/name)==row['original']
    for name,row in rows.items():
        if row['original']:
            shutil.copy2(backup/name,room/name)
        else:
            (room/name).unlink(missing_ok=True)
        assert sha(room/name)==row['original']
        row['installed']=row['original']
    manifest.write_text(json.dumps(rows,indent=2),encoding='utf8')
    print('Restored',len(rows))
    raise SystemExit

arena=(GAME/REL/'mifa_arena.lua').read_text(encoding='utf-8-sig')
anchor='            input_context.chest=world.chest\n'
arena=single(arena,anchor,anchor+"            input_context.handoff_natural="+('true' if args.natural else 'false')+"\n"+
    "            input_context.handoff_quick_choices="+('true' if args.quick_choices else 'false')+"\n"+
    "            input_context.handoff_visual="+('true' if args.visual else 'false')+"\n"+"""            input_context.boss_window=function()
                assert(training.phase()=='battle' and tick<120 and not growth.paused())
                record('HANDOFF_SEEK','from='..tick..' to=9569')
                tick=9569
            end
""")
enemy=(GAME/REL/'mifa_enemy.lua').read_text(encoding='utf-8-sig')
anchor='    function api.spawn(x,y,opts)'
enemy=single(enemy,anchor,"""    function api.probe_lock(actor,hero)
        for _,mob in ipairs(active) do
            if mob.actor==actor then
                ranged.think(mob,ctx.tick(),hero,actor.unit:get_point():get_distance_with(hero.unit:get_point()))
                return assert(mob.spit_warning,'original warning not created').key
            end
        end
        error('fixture actor missing')
    end
"""+anchor)
ps=(GAME/'Playtest.ps1').read_text(encoding='utf-8-sig').replace('CheckDuoRoles','CheckBossHandoff')
ps=single(ps,"elseif ($CheckBossHandoff) { 'duoroles' }","elseif ($CheckBossHandoff) { 'bosshandoff' }")
ps=single(ps,"'run_check.py'","'run_boss_handoff.py'")
runner=(GAME/'playtest_assets/run_check.py').read_text(encoding='utf-8-sig')
runner=single(runner,'PARTY_FRAME_SUITES =',"SUITES['bosshandoff']=('HANDOFF_END','handoff','')\nPARTY_FRAME_SUITES =")
runner=single(runner,'SPELL_PAIR_SUITES = {','SPELL_PAIR_SUITES = {"bosshandoff", ')
runner=single(runner,'if args.suite == "duoroles" else f"lua_mifa_{args.suite}@yes"','if args.suite in ("duoroles","bosshandoff") else f"lua_mifa_{args.suite}@yes"')
runner=single(runner,'    elif args.suite == "duoroles":\n','    elif args.suite == "bosshandoff":\n        names=[f"p{seat}_{mark}" for seat in (1,2) for mark in ("old_flying","entered","fan_warn","fan_fire","p2","lock_warn","lock_fire","p3","result")]\n    elif args.suite == "duoroles":\n')
base='("old_flying","entered","fan_warn","fan_fire","p2","lock_warn","lock_fire","p3","result")'
extra=(['picks_wait','restarted'] if args.natural else [])+(['fan_warn_late','fan_air_late'] if args.visual else [])
if extra: runner=single(runner,base,base[:-1]+''.join(',"'+mark+'"' for mark in extra)+')')
runner=single(runner,'timeout = {"campmemory":','timeout = {"bosshandoff":1280, "campmemory":')
outputs={REL/'mifa_arena.lua':arena.encode(),REL/'mifa_enemy.lua':enemy.encode(),
    REL/'mifa_duo_roles_check.lua':b"return require 'mifa_boss_handoff_check'\n",
    REL/'mifa_boss_handoff_check.lua':(HERE/'mifa_boss_handoff_check.lua').read_bytes(),
    Path('playtest_assets/run_boss_handoff.py'):runner.encode(),Path('PlayBossHandoff.ps1'):ps.encode('utf-8-sig')}
for name in ('spitter','choice_view','falling_view','meta_view','seal_view','boss','boss_attacks','boss_attacks_view','boss_view','combat','training','expedition'):
    name=REL/('mifa_'+name+'.lua')
    outputs[name]=(GAME/name).read_bytes()
if args.natural or (manifest.exists() and str(REL/'handoff_restart_audit.lua') in json.loads(manifest.read_bytes())):
    outputs[REL/'handoff_restart_audit.lua']=(HERE/'handoff_restart_audit.lua').read_bytes()
if manifest.exists():
    rows=json.loads(manifest.read_bytes())
    for name in outputs:
        if str(name) not in rows:
            assert args.natural and name.name=='handoff_restart_audit.lua' and not (room/name).exists()
            rows[str(name)]={'original':None,'installed':None}
    assert set(rows)=={str(n) for n in outputs}
else:
    assert not backup.exists()
    backup.mkdir()
    rows={}
    for name in outputs:
        file=room/name
        if file.exists():
            (backup/name).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(file,backup/name)
        rows[str(name)]={'original':sha(file),'installed':sha(file)}
for name in outputs:
    assert sha(room/name)==rows[str(name)]['installed'], name
for name,data in outputs.items():
    (room/name).write_bytes(data)
    rows[str(name)]['installed']=sha(room/name)
manifest.write_text(json.dumps(rows,indent=2),encoding='utf8')
print(room/'PlayBossHandoff.ps1')


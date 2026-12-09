from pathlib import Path
import argparse, ctypes, hashlib, json, os, shutil, subprocess, sys

ap=argparse.ArgumentParser()
mode=ap.add_mutually_exclusive_group(required=True)
mode.add_argument('--private',type=Path)
mode.add_argument('--new',action='store_true',help='Create an independent test project with the ordinary first-map runtime.')
ap.add_argument('--game-dir',type=Path,help='Installed Y3 game directory; otherwise reuse the project launcher discovery.')
a=ap.parse_args()
kit=Path(__file__).resolve().parent
source=next(p for p in kit.parents if (p/'Playtest.ps1').is_file())
if a.new:
    sys.path.insert(0,str(source/'playtest_assets'))
    from prepare_capacity_project import prepare
    stage=prepare(restart_only=True)
else:
    stage=a.private.resolve()
assert stage != source and (stage/'.mifa-capacity-fixture.json').is_file()
assert stage.parent.name.startswith('MifaCapacity-')
archive=stage/'archive/archive_storage.json'
accounts=json.loads(archive.read_text(encoding='utf-8-sig'))
# The generic template defines only seat one. Declare an empty native editor identity for P2 in this isolated archive.
if 'test_account2' not in accounts:
    accounts['test_account2']={'archive':{'2':{'data_type':4,'data_value':'{}'}},'platform_prop':{},'role_id':2}
    archive.write_text(json.dumps(accounts,ensure_ascii=False,indent=2),encoding='utf-8')
def single(s,old,new):
    if s.count(old)!=1: raise RuntimeError(old)
    return s.replace(old,new)

path=stage/'maps/EntryMap/script'
# Refresh the production systems exercised here in the existing independent project.
for name in ('arena','enemy','spitter','expedition','combat','progression','map_layout','relic_chest','training','native_scenario','choice_view','role_view'):
    f=source/'maps/EntryMap/script'/('mifa_'+name+'.lua')
    if f.exists() and (not (path/f.name).exists() or f.read_bytes()!=(path/f.name).read_bytes()):
        shutil.copyfile(f,path/f.name)
shutil.copyfile(source/'maps/EntryMap/script/mifa_natural_party_check.lua',path/'mifa_natural_party_check.lua')
# Capture synchronous startup failures in signed per-client logs before the synchronized scenario starts.
entry=(source/'maps/EntryMap/script/main.lua').read_text(encoding='utf-8-sig')
entry=single(entry,"require 'mifa_arena'.start {","local flower_ok,flower_issue=xpcall(function()\nrequire 'mifa_arena'.start {")
entry=single(entry,"\nif arg.lua_mifa_capture","\nend,debug.traceback)\nif not flower_ok then log.error('[FLOWER_BOOT] '..tostring(flower_issue)); error(flower_issue) end\nlog.info('[FLOWER_BOOT] ready')\nif arg.lua_mifa_capture")
(path/'main.lua').write_text(entry,encoding='utf-8')
shutil.copy2(kit/'mifa_flower_sentry_pair_check.lua',path)
(path/'mifa_duo_roles_check.lua').write_text("return require 'mifa_flower_sentry_pair_check'\n",encoding='utf-8')
(path/'mifa_common_upgrade_check.lua').write_text("return require 'mifa_flower_sentry_pair_check'\n",encoding='utf-8')
ps=(source/'Playtest.ps1').read_text(encoding='utf-8-sig').replace('CheckDuoRoles','CheckFlowerSentry')
ps=single(ps,"elseif ($CheckFlowerSentry) { 'duoroles' }","elseif ($CheckFlowerSentry) { 'flowersentry' }")
(stage/'PlayFlower.ps1').write_text(ps,encoding='utf-8-sig')
solo=(source/'Playtest.ps1').read_text(encoding='utf-8-sig').replace('CheckCommonUpgrades','CheckFlowerSolo')
solo=single(solo,"if ($CheckFlowerSolo -and (!$GameCamera","if ($CheckFlowerSolo -and $playerCount -ne 1) { throw 'This private flower suite requires one seat.' }\nif ($CheckFlowerSolo -and (!$GameCamera")
solo=single(solo,"elseif ($CheckFlowerSolo) { 'commonupgrades' }","elseif ($CheckFlowerSolo) { 'flowersolo' }")
solo=single(solo,"$manageSupervisor = $NaturalHeapWindow","$manageSupervisor = $CheckFlowerSolo -or $NaturalHeapWindow")
(stage/'PlayFlowerSolo.ps1').write_text(solo,encoding='utf-8-sig')
quick=single(solo,',lua_mifa_common_upgrades@yes,lua_mifa_pace@$playerCount',',lua_mifa_flower_quick@yes,lua_mifa_common_upgrades@yes,lua_mifa_pace@$playerCount')
(stage/'PlayFlowerQuick.ps1').write_text(quick,encoding='utf-8-sig')
arena=(source/'maps/EntryMap/script/mifa_arena.lua').read_text(encoding='utf-8-sig')
anchor="            input_context.chest=world.chest\n"
seam="""            if arg.lua_mifa_flower_quick=='yes' then
                input_context.flower_seek=function()
                    assert(training.phase()=='battle' and tick<50)
                    record('FLOWER_DIAGNOSTIC_SEEK','from='..tick..' to=4790')
                    tick=4790
                end
            end
"""
(path/'mifa_arena.lua').write_text(single(arena,anchor,anchor+seam),encoding='utf-8')
r=(source/'playtest_assets/run_check.py').read_text(encoding='utf-8-sig')
r=single(r,'PARTY_FRAME_SUITES =',"SUITES['flowersentry']=('FLOWER_END','flower','')\nSUITES['flowersolo']=('FLOWER_END','flower','')\nPARTY_FRAME_SUITES =")
r=single(r,'MONITORED_SUITES = {','MONITORED_SUITES = {"flowersolo", ')
solo_guard='''        elif args.suite == "flowersolo":
            opts={part for a in command if a.startswith("--python-args=") for part in a.split(",")}
            required={"subtype@editor_game","lua_mifa_common_upgrades@yes","lua_mifa_pace@1","lua_mifa_pace_profile@tuned",f"lua_mifa_run@{args.log_dir.name}"}
            if args.exe.name.lower()!="game_x64h.exe" or args.players!=1 or args.developer or not required.issubset(opts):
                raise ValueError("Flower solo requires the native single-client game camera, signed room and tuned field.")
'''
r=single(r,'        elif placed_probe:\n',solo_guard+'        elif placed_probe:\n')
r=single(r,'if args.peer_loss or args.suite in ("ordinaryentry", "peerrejoin", "frostcourt"','if args.peer_loss or args.suite in ("flowersolo", "ordinaryentry", "peerrejoin", "frostcourt"')
r=single(r,'SPELL_PAIR_SUITES = {','SPELL_PAIR_SUITES = {"flowersentry", ')
r=single(r,'if args.suite == "duoroles" else f"lua_mifa_{args.suite}@yes"','if args.suite in ("duoroles","flowersentry") else f"lua_mifa_{args.suite}@yes"')
(stage/'playtest_assets/run_check.py').write_text(r,encoding='utf-8')
print(stage)
print('fixture_sha256',hashlib.sha256((path/'mifa_flower_sentry_pair_check.lua').read_bytes()).hexdigest())
missing=[f.name for f in (source/'maps/EntryMap/script').glob('mifa_*.lua')
         if not f.name.endswith('_check.lua') and not (path/f.name).is_file()]
if missing: raise RuntimeError('Missing first-map runtime: '+', '.join(missing))
game=a.game_dir
if game is None:
    env=dict(os.environ,MIFA_FLOWER_DISCOVERY=str(source/'playtest_assets/y3_local.ps1'))
    command=". $env:MIFA_FLOWER_DISCOVERY; [Console]::OutputEncoding=[Text.Encoding]::UTF8; Resolve-MifaGameDir $env:Y3_GAME_DIR"
    shell=shutil.which('pwsh') or shutil.which('powershell')
    result=subprocess.run([shell,'-NoLogo','-NoProfile','-Command',command],env=env,capture_output=True)
    if result.returncode:
        raise RuntimeError('Could not resolve the local Y3 install with the project launcher; pass --game-dir.')
    game=Path(result.stdout.decode('utf-8-sig').strip())
dll=ctypes.CDLL(str(game/'Package/ExternalResource/mock_mls/lua54.dll'))
ptr=ctypes.c_void_p
def bind(name,rt,*params):
    f=getattr(dll,name);f.restype=rt;f.argtypes=list(params);return f
ls=bind('luaL_newstate',ptr)()
try:
    bind('luaL_openlibs',None,ptr)(ls)
    os.chdir(stage)
    code=b"package.path='maps/EntryMap/script/?.lua;'..package.path; assert(loadfile('maps/EntryMap/script/main.lua')); assert(require('mifa_arena').start); assert(require('mifa_spell_controllers').load().beam.new); assert(require('mifa_natural_party_check').room_accounts().read); assert(require('mifa_duo_roles_check').start and require('mifa_native_scenario').start); assert(require('mifa_enemy').new and require('mifa_relic_chest').new and require('mifa_progression').new); print('PASS private first-map modules and isolated account dependency')"
    failed=bind('luaL_loadstring',ctypes.c_int,ptr,ctypes.c_char_p)(ls,code)
    if not failed: failed=bind('lua_pcallk',ctypes.c_int,ptr,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_ssize_t,ptr)(ls,0,0,0,0,None)
    if failed: raise RuntimeError(bind('lua_tolstring',ctypes.c_char_p,ptr,ctypes.c_int,ptr)(ls,-1,None).decode('utf-8','replace'))
finally:
    bind('lua_close',None,ptr)(ls)

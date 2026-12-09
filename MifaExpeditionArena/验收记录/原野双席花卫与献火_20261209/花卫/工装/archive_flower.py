"""Archive only this run's signed gameplay logs, output PNGs and cleanup. Never copy editor credentials."""
import argparse, hashlib, json, re, shutil
from pathlib import Path
ap=argparse.ArgumentParser()
ap.add_argument('--room',type=Path,required=True)
ap.add_argument('--game',type=Path,required=True)
ap.add_argument('--login-log',type=Path)
ap.add_argument('--observed-fixture-sha',help='Launch receipt hash for an archived earlier fixture revision.')
ap.add_argument('--original-arena',type=Path,help='Original arena source for a run launched before the private diagnostic hook existed.')
args=ap.parse_args()
root=Path(__file__).resolve().parents[1]
room=args.room
assert re.fullmatch(r'[0-9a-f]{32}',room.name) and room.parent.name=='.log'
dest=root/'实机'/room.name
dest.mkdir(parents=True,exist_ok=True)
summary=json.loads((room/'cleanup.json').read_bytes())
assert summary['run']==room.name and summary['verified_after_supervisor_cleanup'] and summary['remaining']==0
for f in [room/'cleanup.json',room/'playtest-supervisor.log',*room.glob('lua_player*.log'),*(args.game/'LocalData/MifaArenaCaptures').glob(f'flower_{room.name}_*.png')]:
    shutil.copyfile(f,dest/f.name)
stage=room.parents[4]
files=[stage/'PlayFlower.ps1',stage/'PlayFlowerSolo.ps1',stage/'playtest_assets/run_check.py',room.parent.parent/'main.lua']
files+= [room.parent.parent/('mifa_'+s+'.lua') for s in ('arena','enemy','spitter','expedition','combat','progression','relic_chest','map_layout','natural_party_check','duo_roles_check','common_upgrade_check','flower_sentry_pair_check')]
manifest={str(f.relative_to(stage) if f.is_relative_to(stage) else f.name):hashlib.sha256(f.read_bytes()).hexdigest() for f in files if f.is_file()}
if args.observed_fixture_sha:
    assert re.fullmatch(r'[0-9a-f]{64}',args.observed_fixture_sha)
    manifest[str(Path('maps/EntryMap/script/mifa_flower_sentry_pair_check.lua'))]=args.observed_fixture_sha
if args.original_arena:
    manifest[str(Path('maps/EntryMap/script/mifa_arena.lua'))]=hashlib.sha256(args.original_arena.read_bytes()).hexdigest()
(dest/'工装与玩法指纹.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf-8')
if args.login_log:
    payload=args.login_log.read_bytes()
    detail=('start multi battle failed, error code 50' if b'start multi battle failed, error code 50' in payload else 'on_login_fail, error_code 50')
    assert re.search(rb'error_code:\s+50\b',payload) and (b'on_login_fail' in payload or detail.startswith('start multi')) and not list(room.glob('lua_player*.log'))
    diagnosis={'run':room.name,'original_log':args.login_log.name,'original_sha256':hashlib.sha256(payload).hexdigest(),'message':detail,'native_lua_logs':0,'remaining_processes':summary['remaining']}
    (dest/'登录诊断.json').write_text(json.dumps(diagnosis,ensure_ascii=False,indent=2),encoding='utf-8')
print(dest.name)

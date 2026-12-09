"""Prepare a private one-seat ordinary meadow with a deterministic three-relic chest."""
import argparse
from pathlib import Path
import shutil
import sys

parser = argparse.ArgumentParser()
parser.add_argument('--stage', type=Path, help='Reuse a private MifaCapacity project with the synthetic marker.')
args = parser.parse_args()
here = Path(__file__).resolve().parent
src = next(p for p in here.parents if (p/'Playtest.ps1').is_file())
sys.path.insert(0, str(src/'playtest_assets'))
from prepare_capacity_project import prepare

stage = args.stage.resolve() if args.stage else prepare(empty=True, restart_only=True)
assert stage != src and stage.parent.name.startswith('MifaCapacity-') and (stage/'.mifa-clean-playtest.json').exists()
def change(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old,new)

def copy(name):
    shutil.copyfile(src/'maps/EntryMap/script'/name, stage/'maps/EntryMap/script'/name)

for name in ('mifa_choice_view.lua','mifa_native_scenario.lua','mifa_natural_party_check.lua'):
    copy(name)
private = stage/'maps/EntryMap/script'
shutil.copyfile(here/'relic_face_check.lua', private/'mifa_common_upgrade_check.lua')
arena = (src/'maps/EntryMap/script/mifa_arena.lua').read_text(encoding='utf-8-sig')
arena = change(arena,"relic_pool=original_chest_check and", "relic_pool=arg.lua_mifa_common_upgrades=='yes' and {'RL_004','RL_010','RL_015'} or original_chest_check and")
(private/'mifa_arena.lua').write_text(arena,encoding='utf-8')
# Keep the original single-seat launcher, load its fixture via the dedicated copied project.
ps=(src/'Playtest.ps1').read_text(encoding='utf-8-sig').replace('CheckCommonUpgrades','CheckRelicFace')
ps=change(ps,"elseif ($CheckRelicFace) { 'commonupgrades' }","elseif ($CheckRelicFace) { 'relicface' }")
ps=change(ps,"if ($CheckRelicFace -and (!$GameCamera","if ($CheckRelicFace -and $playerCount -ne 1) { throw 'Use one test seat for this relic UI check.' }\nif ($CheckRelicFace -and (!$GameCamera")
ps=change(ps,"$manageSupervisor = $NaturalHeapWindow","$manageSupervisor = $CheckRelicFace -or $NaturalHeapWindow")
(stage/'PlayRelicFace.ps1').write_text(ps,encoding='utf-8-sig')
run=(src/'playtest_assets/run_check.py').read_text(encoding='utf-8-sig')
run=change(run,'PARTY_FRAME_SUITES =',"SUITES['relicface']=('RELICFACE_END','relicface','')\nPARTY_FRAME_SUITES =")
run=change(run,'MONITORED_SUITES = {','MONITORED_SUITES = {"relicface", ')
run=change(run,'if args.peer_loss or args.suite in ("ordinaryentry", "peerrejoin", "frostcourt"','if args.peer_loss or args.suite in ("relicface", "ordinaryentry", "peerrejoin", "frostcourt"')
run=change(run,'        elif placed_probe:\n','''        elif args.suite == "relicface":
            opts={p for a in command if a.startswith("--python-args=") for p in a.split(",")}
            required={"subtype@editor_game","lua_mifa_common_upgrades@yes","lua_mifa_pace@1",f"lua_mifa_run@{args.log_dir.name}"}
            if args.exe.name.lower()!="game_x64h.exe" or args.players!=1 or args.developer or not required.issubset(opts):
                raise ValueError("A signed solo ordinary editor camera and one test seat are required.")
        elif placed_probe:
''')
(stage/'playtest_assets/run_check.py').write_text(run,encoding='utf-8')
print(stage)

"""Run the frozen old/new Lua panels with a stubbed Y3 UI boundary. No Y3 game is started."""
from pathlib import Path
import argparse
import shutil
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('dll', type=Path, help='Y3 Engine/Binaries/Win64/lua54.dll')
args = parser.parse_args()
project = next(parent for parent in here.parents if (parent / 'header.project').is_file())
with tempfile.TemporaryDirectory(prefix='mifa_card_rects_') as tmp:
    root = Path(tmp)
    game = root / 'project'
    scripts = game / 'maps/EntryMap/script'
    assets = game / 'playtest_assets'
    scripts.mkdir(parents=True)
    assets.mkdir()
    for name in ('mifa_spell_build.lua','mifa_spell_icons.lua'):
        shutil.copyfile(project / 'maps/EntryMap/script' / name, scripts / name)
    shutil.copyfile(here / 'production_choice_view.lua',root / 'production_choice_view.lua')
    shutil.copyfile(here / 'mifa_choice_view.lua',scripts / 'mifa_choice_view.lua')
    shutil.copyfile(here / 'compare_boxes.lua',assets / 'compare_boxes.lua')
    result = subprocess.run([sys.executable,'-B','-X','utf8',str(here / 'run_lua54.py'),str(game),
                             'compare_boxes',str(args.dll.resolve(strict=True))])
    raise SystemExit(result.returncode)

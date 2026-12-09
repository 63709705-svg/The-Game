"""Run the SP_001 camera and HUD fixture against the production view, without opening Y3."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('dll',type=Path,help='Installed Y3 Engine/Binaries/Win64/lua54.dll')
args=parser.parse_args()
tests=Path(__file__).resolve().parent
project=next(p for p in tests.parents if (p/'header.project').is_file())
driver=project/'验收记录/T16-02_贯烛矢穿透与构筑_20261130/离线复跑/run_lua54.py'
with tempfile.TemporaryDirectory(prefix='mifa_beam_view_replay_') as tmp:
    root=Path(tmp)
    module=Path('maps/EntryMap/script/mifa_beam_view.lua')
    (root/module.parent).mkdir(parents=True)
    (root/'playtest_assets').mkdir()
    shutil.copyfile(project/module,root/module)
    shutil.copyfile(tests/'view_replay.lua',root/'playtest_assets/view_replay.lua')
    result=subprocess.run([sys.executable,'-B','-X','utf8',str(driver),str(root),'view_replay',str(args.dll.resolve(strict=True))])
raise SystemExit(result.returncode)

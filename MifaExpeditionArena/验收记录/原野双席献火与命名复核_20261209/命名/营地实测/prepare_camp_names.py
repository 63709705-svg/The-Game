"""Create a disposable, empty-editor-account, single-client project using the ordinary meadow UI."""
from pathlib import Path
import subprocess
import shutil
import sys

here=Path(__file__).resolve().parent
project=next(p for p in here.parents if (p/'Playtest.ps1').is_file())
base=project/'验收记录/原野双席花卫与献火_20261209/铭物卡面/prepare_relic_face.py'
result=subprocess.run([sys.executable,'-X','utf8','-B',str(base)],capture_output=True,check=True,encoding='utf-8')
stage=Path(result.stdout.strip().splitlines()[-1])
assert stage!=project and (stage/'.mifa-clean-playtest.json').is_file() and stage.parent.name.startswith('MifaCapacity-')
def once(s,old,new):
    assert s.count(old)==1,old
    return s.replace(old,new)
lua=stage/'maps/EntryMap/script'
shutil.copyfile(here/'camp_names_check.lua',lua/'mifa_common_upgrade_check.lua')
shutil.copyfile(project/'maps/EntryMap/script/mifa_meta_view.lua',lua/'mifa_meta_view.lua')
arena=(project/'maps/EntryMap/script/mifa_arena.lua').read_text(encoding='utf-8-sig')
# The slot is the synthetic project's original native account. All keys use this room's test namespace.
anchor="                backend=require('mifa_natural_party_check').room_accounts()"
arena=once(arena,anchor,"""                local Account=require 'mifa_account'
                backend=Account.native
                assert(Account.seed_legacy(y3.player.get_by_id(1),'T'..run_id,
                    {balance=40,rank=0,hunt_unlocked=true,paid={}},backend))""")
(lua/'mifa_arena.lua').write_text(arena,encoding='utf-8')
ps=(stage/'PlayRelicFace.ps1').read_text(encoding='utf-8-sig').replace('CheckRelicFace','CheckCampNames').replace("'relicface'","'campnames'")
(stage/'PlayCampNames.ps1').write_text(ps,encoding='utf-8-sig')
supervisor=stage/'playtest_assets/run_check.py'
supervisor.write_text(supervisor.read_text(encoding='utf-8').replace('RELICFACE_END','CAMPNAMES_END').replace('relicface','campnames'),encoding='utf-8')
print(stage)

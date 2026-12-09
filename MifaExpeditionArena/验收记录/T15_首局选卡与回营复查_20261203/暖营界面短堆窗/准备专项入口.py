"""Prepare a local copy of the ordinary playtest launcher pointing to the return-to-camp observer."""
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parents[2]
original = (root/'Playtest.ps1').read_text(encoding='utf-8-sig')
anchor = ". (Join-Path $PSScriptRoot 'playtest_assets\\y3_local.ps1')"
entry = "(Join-Path $assetDir 'run_check.py')"
assert original.count(anchor) == original.count(entry) == 1
source = original.replace('$PSScriptRoot','$mifaProjectDir')
assert source.count(anchor.replace('$PSScriptRoot','$mifaProjectDir')) == 1
source = source.replace(anchor.replace('$PSScriptRoot','$mifaProjectDir'),
    "$mifaProjectDir = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path\n"+
    anchor.replace('$PSScriptRoot','$mifaProjectDir'))
source = source.replace(entry,"(Join-Path $PSScriptRoot '回营短窗主管.py')")
(here/'Playtest_第三次回营.ps1').write_text(source,encoding='utf-8-sig')
print('Prepared launcher for',root)

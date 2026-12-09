param([ValidateSet('38bf8d15f2b04cc2a9a007dcbf84e36f','633d306c19364460a4fda681c78f0a8c')][string]$PreviousRun='38bf8d15f2b04cc2a9a007dcbf84e36f')
$ErrorActionPreference='Stop'
& (Join-Path $PSScriptRoot '核验启动失败房退出.ps1') -Run $PreviousRun
$base=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../../../..')).Path
$fixture=Join-Path $base '.mifa_choice_stacks_5dzuenx6/MifaExpeditionArena'
$profile=(Get-FileHash -LiteralPath (Join-Path $fixture 'archive/archive_storage.json')).Hash
$panel=(Get-FileHash -LiteralPath (Join-Path $fixture 'maps/EntryMap/script/mifa_choice_view.lua')).Hash
if ($profile -ne 'dc52a86d52ddefe5f8ec7ce2c042c707a89c7c9afdd43c7b6d6a27a3772dc5d8' -or
    $panel -ne 'e88b79be11b13f993391f1bbec633a45c5f3214c43526c37940cb69d58ac42b3') {throw 'Frozen fixture changed'}
& (Join-Path $fixture 'Playtest.ps1') -CheckNaturalParty -Players 4 -GameCamera -IndependentPartyMovement -TraceChoiceStacks
exit $LASTEXITCODE

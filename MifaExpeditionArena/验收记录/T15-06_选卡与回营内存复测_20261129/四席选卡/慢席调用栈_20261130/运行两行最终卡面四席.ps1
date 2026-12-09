$ErrorActionPreference = 'Stop'
$base = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../../../..')).Path
$fixture = Join-Path $base '.mifa_choice_stacks_5dzuenx6/MifaExpeditionArena'
$items = @{
    'archive/archive_storage.json' = 'dc52a86d52ddefe5f8ec7ce2c042c707a89c7c9afdd43c7b6d6a27a3772dc5d8'
    'maps/EntryMap/script/mifa_choice_view.lua' = '39c15d313692da9e7718c5250191ef9f37e8ef8916c221c3584398b1d7381b21'
    'playtest_assets/choice_stack_observer.py' = '13b4587fc694169d91646c589bcef439e47e6b7d61864c260c66092a05532533'
    'playtest_assets/choice_stack_fast.py' = 'b86d54094a4eee0e39d605b5c53bb230a87f09f6a1194fdd01d455305031c373'
    'Playtest.ps1' = 'd24253837e703b0852d52fec2f208545a5eb4d7788a6795190ec55c069988718'
}
foreach ($name in $items.Keys) {
    if ((Get-FileHash -LiteralPath (Join-Path $fixture $name)).Hash -ne $items[$name]) {
        throw "Frozen file changed: $name"
    }
}
$games = @(Get-CimInstance -ClassName Win32_Process -Filter "Name='Game_x64h.exe'")
if ($games.Count -gt 0) { throw 'Another native game is active' }
& (Join-Path $fixture 'Playtest.ps1') -CheckNaturalParty -Players 4 -GameCamera -IndependentPartyMovement -TraceChoiceStacks
exit $LASTEXITCODE

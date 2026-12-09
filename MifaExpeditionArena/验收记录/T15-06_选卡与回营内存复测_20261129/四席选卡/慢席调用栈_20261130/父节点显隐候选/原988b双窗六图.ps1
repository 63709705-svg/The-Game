$ErrorActionPreference='Stop'
$base=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../../../../..')).Path
$fixture=Join-Path $base '.mifa_cardinal_parent_20261130/MifaExpeditionArena'
$manifest=Get-Content -Encoding UTF8 -Raw -LiteralPath (Join-Path $PSScriptRoot '原988b双人截图台架来源.json') | ConvertFrom-Json
foreach ($entry in $manifest.source_and_candidate) {
    if ((Get-FileHash -LiteralPath (Join-Path $fixture $entry.file)).Hash -ne $entry.after) {
        throw "Changed Cardinal fixture file: $($entry.file)"
    }
}
$games=@(Get-CimInstance -ClassName Win32_Process -Filter "Name='Game_x64h.exe'")
if ($games.Count) { throw 'Existing native game present; wait for release' }
& (Join-Path $fixture 'Playtest.ps1') -CheckCardinal -ExpandedSpells -Players 2 -GameCamera -Capture
exit $LASTEXITCODE

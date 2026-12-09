param([Parameter(Mandatory)][ValidateSet('CheckOnly','Input','Four')][string]$Stage)
$ErrorActionPreference='Stop'
$base=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../../../../..')).Path
$fixture=Join-Path $base '.mifa_choice_stacks_5dzuenx6/MifaExpeditionArena'
$manifest=Get-Content -LiteralPath (Join-Path $PSScriptRoot '隔离台架文件.json') -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($entry in $manifest.PSObject.Properties) {
    $relative=$entry.Name
    $file=Join-Path $fixture $relative
    if ((Get-FileHash -LiteralPath $file).Hash -ne $entry.Value.after) {
        throw "Unexpected fixture file: $relative"
    }
}
$launcher=Join-Path $fixture 'Playtest.ps1'
if ((Get-FileHash -LiteralPath $launcher).Hash -ne 'd24253837e703b0852d52fec2f208545a5eb4d7788a6795190ec55c069988718') {
    throw 'Unexpected isolated launcher'
}
$steps=@{
    Input=@('-CheckInputPair','-Players','2','-GameCamera','-AutoWindowInput','-Capture')
    Four=@('-CheckNaturalParty','-Players','4','-GameCamera','-IndependentPartyMovement','-TraceChoiceStacks')
}
if ($Stage -eq 'CheckOnly') {
    & $launcher -CheckEnvironment
    [pscustomobject]@{Fixture=$fixture;Input=$steps.Input -join ' ';Four=$steps.Four -join ' '} | Format-List
    return
}
$games=@(Get-CimInstance -ClassName Win32_Process -Filter "Name='Game_x64h.exe'")
if ($games.Count) {throw 'Existing native game present; wait for its owner to release the slot'}
if ($Stage -eq 'Input') {
    & $launcher -CheckInputPair -Players 2 -GameCamera -AutoWindowInput -Capture
} else {
    & $launcher -CheckNaturalParty -Players 4 -GameCamera -IndependentPartyMovement -TraceChoiceStacks
}
exit $LASTEXITCODE

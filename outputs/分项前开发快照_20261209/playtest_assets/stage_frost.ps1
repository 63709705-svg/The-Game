# Y3 resolves the entry map and archives from the project root. Share gameplay and saves,
# and give this terrain its own project view so a frost launch cannot replace the meadow.
param([Parameter(Mandatory=$true)][string]$ProjectRoot)
$ErrorActionPreference='Stop'
$source=(Resolve-Path -LiteralPath $ProjectRoot).Path
$stage=Join-Path $source '.frost-room'
$map=Join-Path $source 'maps/EntryMap'
$terrain=Join-Path $source 'playtest_assets/mp_002_scene'
$targetMap=Join-Path $stage 'maps/EntryMap'
if (!(Test-Path -LiteralPath (Join-Path $terrain 'terrain.json'))) {throw 'Frost terrain is missing.'}
[void](New-Item -ItemType Directory -Force -Path $targetMap)
function Mount-Directory($from,$to) {
    if (!(Test-Path -LiteralPath $to)) { [void](New-Item -ItemType Junction -Path $to -Target $from) }
    $link=Get-Item -LiteralPath $to
    if ($link.LinkType -ne 'Junction' -or [IO.Path]::GetFullPath([string](@($link.Target)[0])) -ne [IO.Path]::GetFullPath($from)) {
        throw "Unexpected map mount: $to"
    }
}
function Copy-Changed($from,$to) {
    if (!(Test-Path -LiteralPath $to) -or (Get-Item -LiteralPath $to).Length -ne $from.Length -or
        (Get-Item -LiteralPath $to).LastWriteTimeUtc -ne $from.LastWriteTimeUtc) {
        Copy-Item -LiteralPath $from.FullName -Destination $to -Force
    }
}
foreach ($name in 'archive','custom','editor_table','global_script','global_trigger','plugins','store_all','playtest_assets') {
    if (Test-Path -LiteralPath (Join-Path $source $name)) { Mount-Directory (Join-Path $source $name) (Join-Path $stage $name) }
}
Get-ChildItem -LiteralPath $source -File | Where-Object {$_.Extension -in '.project','.json','.py'} | ForEach-Object {
    Copy-Changed $_ (Join-Path $stage $_.Name)
}
Get-ChildItem -LiteralPath $map -Directory | ForEach-Object { Mount-Directory $_.FullName (Join-Path $targetMap $_.Name) }
Get-ChildItem -LiteralPath $map -File | ForEach-Object {
    $from=$_
    $override=Join-Path $terrain $_.Name
    if (Test-Path -LiteralPath $override -PathType Leaf) { $from=Get-Item -LiteralPath $override }
    Copy-Changed $from (Join-Path $targetMap $_.Name)
}
Get-ChildItem -LiteralPath $terrain -File | Where-Object { !(Test-Path -LiteralPath (Join-Path $map $_.Name)) } | ForEach-Object {
    Copy-Changed $_ (Join-Path $targetMap $_.Name)
}
return $stage

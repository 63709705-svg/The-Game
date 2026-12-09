[CmdletBinding(DefaultParameterSetName='Install')]
param(
    [Parameter(Mandatory=$true,ParameterSetName='Install')][string]$GameDir,
    [Parameter(Mandatory=$true,ParameterSetName='Verify')][switch]$VerifyOnly
)
$ErrorActionPreference = 'Stop'
$assets = $PSScriptRoot
. (Join-Path $assets 'resource_preflight.ps1')
$plan = Get-MifaResourcePlan $assets
if ($VerifyOnly) {
    Write-Output "Verified $($plan.Bundles) bundles, $($plan.Dependencies) resource dependencies and $($plan.Sources.Count) files."
    return
}
$cache = Join-Path $GameDir 'LocalData\OfficialShopResource'
$utf8 = New-Object Text.UTF8Encoding($false)
function Convert-CacheJson($Value) {
    return ConvertTo-Json -InputObject $Value -Compress -Depth 100
}
function Get-CacheText([string]$Path) {
    if ([IO.File]::Exists($Path)) { return [IO.File]::ReadAllText($Path) }
}
function Set-CacheIndex([string]$Path,$Snapshot,$Value) {
    if ((Get-CacheText $Path) -cne $Snapshot) { throw 'Y3 updated its resource index. Close the editor and retry initialization.' }
    $temp = Join-Path $cache ([IO.Path]::GetRandomFileName())
    $backup = Join-Path $cache ([IO.Path]::GetRandomFileName())
    try {
        [IO.File]::WriteAllText($temp,(Convert-CacheJson $Value),$utf8)
        if ([IO.File]::Exists($Path)) { [IO.File]::Replace($temp,$Path,$backup) }
        else { [IO.File]::Move($temp,$Path) }
    } finally {
        [IO.File]::Delete($temp)
        [IO.File]::Delete($backup)
    }
}

# Serialize project installers for this installation; Y3's own index writes
# are detected by comparing each index snapshot before replacement.
$hasher = [Security.Cryptography.SHA256]::Create()
try { $key = [BitConverter]::ToString($hasher.ComputeHash($utf8.GetBytes([IO.Path]::GetFullPath($cache).ToUpperInvariant()))).Replace('-','') }
finally { $hasher.Dispose() }
$mutex = New-Object Threading.Mutex($false, "Local\MifaOfficialResources_$key")
$held = $false
try {
    try { $held = $mutex.WaitOne(60000) } catch [Threading.AbandonedMutexException] { $held = $true }
    if (!$held) { throw 'Another resource initializer is still running. Retry when it finishes.' }
    $ids = $plan.Ids
    $sources = $plan.Sources
    $signatures = $plan.Signatures
    $patchPath = Join-Path $cache 'patchlist_windows64_normal.txt'
    $mapPath = Join-Path $cache 'res_map'
    $patchText = Get-CacheText $patchPath
    $mapText = Get-CacheText $mapPath
    $patch = if ($null -eq $patchText) { @{ file_sections=@('common'); common=@{} } } else { Read-CacheJson $patchText }
    $map = if ($null -eq $mapText) { @{} } else { Read-CacheJson $mapText }
    if ($patch['common'] -isnot [Collections.IDictionary] -or $map -isnot [Collections.IDictionary]) { throw 'Invalid Y3 resource index.' }
    $patchChanged = $false
    $mapChanged = $false
    $missing = @{}
    foreach ($file in $sources.Keys) {
        $sig = $signatures[$file]
        if ($patch['common'].ContainsKey($file)) {
            if (($patch['common'][$file] -join '|') -ne ($sig -join '|')) { throw "Existing Y3 index conflicts with bundled resource: $file" }
        } else { $patch['common'][$file]=$sig; $patchChanged=$true }
        $root = if ($file.StartsWith('Char/') -or $file.StartsWith('Sounds/LooseFiles/')) { $cache } else { Join-Path $cache 'OfficialShop.local' }
        $dest = Join-Path $root $file
        if ([IO.File]::Exists($dest)) {
            if (!(Test-Signature $dest $sig)) { throw "Existing Y3 file conflicts with bundled resource: $file" }
        } else { $missing[$file]=$dest }
    }
    foreach ($kind in $ids.Keys) {
        $existing = @($map[$kind] | Where-Object { $null -ne $_ })
        $add = @($ids[$kind] | Where-Object { $_ -notin $existing } | Sort-Object)
        if ($add.Count -or !$map.ContainsKey($kind)) { $map[$kind]=$existing+$add; $mapChanged=$true }
    }
    [void][IO.Directory]::CreateDirectory($cache)
    $staged = @{}
    try {
        # Verify every staged copy before publishing any of the game-visible names.
        foreach ($file in $missing.Keys) {
            $temp = Join-Path $cache ([IO.Path]::GetRandomFileName())
            $staged[$file] = $temp
            [IO.File]::Copy($sources[$file],$temp)
            if (!(Test-Signature $temp $signatures[$file])) { throw "Resource changed during initialization: $file" }
        }
        foreach ($file in $missing.Keys) {
            $dest = $missing[$file]
            $temp = $staged[$file]
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dest))
            try { [IO.File]::Move($temp,$dest) }
            catch [IO.IOException] { if (!(Test-Signature $dest $signatures[$file])) { throw } }
        }
    } finally {
        foreach ($temp in $staged.Values) { [IO.File]::Delete($temp) }
    }
    if ($patchChanged) { Set-CacheIndex $patchPath $patchText $patch }
    if ($mapChanged) { Set-CacheIndex $mapPath $mapText $map }
    Write-Output "Verified $($sources.Count) bundled resources; installed $($missing.Count) new files."
} finally {
    if ($held) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}

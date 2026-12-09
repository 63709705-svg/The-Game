# Shared by installation and the read-only -VerifyOnly entry. Compatible with Windows PowerShell 5.1.
if ($PSVersionTable.PSVersion.Major -lt 6) {
    Add-Type -AssemblyName System.Web.Extensions
    $serializer = New-Object Web.Script.Serialization.JavaScriptSerializer
    $serializer.MaxJsonLength = [int]::MaxValue
}
function Read-CacheJson([string]$Json) {
    if ($serializer) { return ,$serializer.DeserializeObject($Json) }
    return ,(ConvertFrom-Json -InputObject $Json -AsHashtable)
}
function Test-Signature([string]$Path, $Signature) {
    if (![IO.File]::Exists($Path) -or (Get-Item -LiteralPath $Path).Length -ne $Signature[1]) { return $false }
    $stream = [IO.File]::OpenRead($Path)
    $md5 = [Security.Cryptography.MD5]::Create()
    try { return [BitConverter]::ToString($md5.ComputeHash($stream)).Replace('-','') -eq $Signature[0] }
    finally { $md5.Dispose(); $stream.Dispose() }
}
function Test-ResourceInteger($Value) {
    return $Value -is [int] -or $Value -is [long]
}
function Test-SoundDependencies($Manifest, $Expected, $Issues) {
    $prefix = 'feedback_audio.objects'
    $objects = $Manifest['objects']
    if ($objects -isnot [Collections.IDictionary] -or !$objects.Count) {
        $Issues.Add("$prefix - missing sound object table")
        return
    }
    $cues = New-Object 'Collections.Generic.HashSet[string]'
    foreach ($key in $objects.Keys) {
        $row = $objects[$key]
        if ($key -notmatch '^[1-9][0-9]*$' -or $row -isnot [Collections.IDictionary]) {
            $Issues.Add("$prefix[$key] - expected numeric object ID and record")
            continue
        }
        $cue = $row['cue']
        if ($cue -isnot [string] -or [string]::IsNullOrWhiteSpace($cue) -or !$cues.Add($cue)) {
            $Issues.Add("$prefix[$key].cue - missing or duplicate cue")
        }
        $sourceId = $row['source']
        $file = $row['file']
        if (!(Test-ResourceInteger $sourceId) -or $sourceId -notin @($Manifest['sound_id'])) {
            $Issues.Add("$prefix[$key].source - undeclared sound_id $sourceId")
        }
        if ($file -isnot [string] -or $file -cnotin @($Expected[[string]$sourceId])) {
            $Issues.Add("$prefix[$key].file - not a dependency of sound_id $sourceId ($file)")
        }
    }
    if ($Manifest['aliases'] -isnot [Collections.IDictionary]) {
        $Issues.Add('feedback_audio.aliases - missing cue alias table')
        return
    }
    foreach ($alias in $Manifest['aliases'].Keys) {
        $target = $Manifest['aliases'][$alias]
        if ($target -isnot [string] -or !$cues.Contains($target) -or $cues.Contains($alias)) {
            $Issues.Add("feedback_audio.aliases[$alias] - invalid cue target $target")
        }
    }
}

function Test-MapResourceCatalog([string]$Assets, $Ids, $Issues) {
    $name = 'mifa_resource_catalog.lua'
    $path = Join-Path (Split-Path -Parent $Assets) "maps/EntryMap/script/$name"
    if (![IO.File]::Exists($path)) { $Issues.Add("$name - missing map resource table"); return }
    $seen = @{}
    $kind = $null
    $state = 'before'
    foreach ($line in [IO.File]::ReadAllLines($path)) {
        if ($line -match '^\s*(--(?!\[).*)?$') { continue }
        if ($state -eq 'before' -and $line -cmatch '^\s*return\s*\{\s*$') {
            $state = 'inside'
        } elseif ($state -ne 'inside') {
            $Issues.Add("$name - expected a single literal Lua return table")
        } elseif (!$kind -and $line -match '^\s*([a-z_]+_id)\s*=\s*\{\s*$') {
            $kind = $Matches[1]
            if ($seen.ContainsKey($kind) -or $kind -cnotin @($Ids.Keys)) { $Issues.Add("$name.$kind - duplicate or unknown resource kind") }
            $seen[$kind] = New-Object 'Collections.Generic.HashSet[string]'
        } elseif ($kind -and $line -match '^\s*\},\s*$') {
            $kind = $null
        } elseif (!$kind -and $line -match '^\s*\}\s*$') {
            $state = 'after'
        } elseif ($kind -and $line -cmatch '^\s*\[([1-9][0-9]*)\]\s*=\s*true,\s*$') {
            $id = $Matches[1]
            if (!$seen[$kind].Add($id)) { $Issues.Add("$name.$kind[$id] - duplicate resource ID") }
            $number = 0
            if (![int]::TryParse($id, [ref]$number) -or !$Ids.ContainsKey($kind) -or !$Ids[$kind].Contains($number)) {
                $Issues.Add("$name.$kind[$id] - no matching bundle ID of this kind")
            }
        } else {
            $Issues.Add("$name.$kind - invalid Lua resource entry '$line'")
        }
    }
    if ($state -ne 'after') { $Issues.Add("$name - incomplete Lua resource table") }
    foreach ($kind in $Ids.Keys) {
        foreach ($id in $Ids[$kind]) {
            if (!$seen.ContainsKey($kind) -or !$seen[$kind].Contains([string]$id)) {
                $Issues.Add("$name.$kind[$id] - bundle ID missing from map")
            }
        }
    }
}

function Get-MifaResourcePlan([string]$Assets) {
    $catalogFile = Join-Path $Assets 'resource_dependencies.json'
    try {
        $catalog = Read-CacheJson ([IO.File]::ReadAllText($catalogFile))
    } catch { throw "resource_dependencies.json - cannot read official dependency catalog: $($_.Exception.Message)" }
    if ($catalog['bundles'] -isnot [Collections.IDictionary] -or !$catalog['bundles'].Count -or
        $catalog['files'] -isnot [Collections.IDictionary] -or !$catalog['files'].Count) {
        throw 'resource_dependencies.json - missing official bundle IDs or file signatures'
    }
    $ids = @{}
    foreach ($kind in @('model_id','terrain_id','effect_id','icon_id','sound_id')) {
        $ids[$kind] = New-Object 'Collections.Generic.HashSet[int]'
    }
    $issues = New-Object 'Collections.Generic.List[string]'
    $sources = @{}
    $signatures = @{}
    $dependencies = 0
    foreach ($name in $catalog['bundles'].Keys) {
        $base = Join-Path $Assets $name
        $expected = $catalog['bundles'][$name]
        try { $manifest = Read-CacheJson ([IO.File]::ReadAllText((Join-Path $base 'manifest.json'))) }
        catch { $issues.Add("$name.manifest.json - cannot read manifest"); continue }
        if ($manifest -isnot [Collections.IDictionary]) { $issues.Add("$name.manifest.json - expected object"); continue }
        foreach ($field in $manifest.Keys) {
            if ($field -match '_id$' -and !$ids.ContainsKey($field)) { $issues.Add("$name.$field - unknown resource kind") }
        }
        foreach ($kind in $ids.Keys) {
            $declared = @($manifest[$kind] | Where-Object { $null -ne $_ })
            $wanted = $expected[$kind]
            $seen = New-Object 'Collections.Generic.HashSet[int]'
            foreach ($id in $declared) {
                if (!(Test-ResourceInteger $id) -or $id -le 0 -or $id -gt [int]::MaxValue) {
                    $issues.Add("$name.$kind - invalid resource ID '$id'")
                } elseif ($null -eq $wanted -or !$wanted.ContainsKey([string]$id)) {
                    $issues.Add("$name.$kind[$id] - unknown official resource for bundle")
                } elseif (!$seen.Add([int]$id)) {
                    $issues.Add("$name.$kind[$id] - duplicate resource ID")
                } else { [void]$ids[$kind].Add([int]$id) }
            }
            foreach ($required in $wanted.Keys) {
                if ([int]$required -notin $declared) { $issues.Add("$name.$kind[$required] - missing required resource ID") }
            }
        }
        if ($name -eq 'feedback_audio') { Test-SoundDependencies $manifest $expected['sound_id'] $issues }
        $files = $manifest['files']
        if ($files -isnot [Collections.IDictionary] -or !$files.Count) { $issues.Add("$name.files - missing file signatures"); continue }
        foreach ($file in $files.Keys) {
            $label = "$name.files[$file]"
            # Official paths are case-sensitive and relative to the cache layout.
            if (!$catalog['files'].ContainsKey($file) -or $file -match '(^/|[:\\]|(^|/)\.{0,2}(/|$))') {
                $issues.Add("$label - invalid or unknown official file path")
                continue
            }
            $sig = $files[$file]
            if ($sig -isnot [array] -or $sig.Count -ne 2 -or $sig[0] -isnot [string] -or
                $sig[0] -notmatch '^[0-9A-Fa-f]{32}$' -or !(Test-ResourceInteger $sig[1]) -or $sig[1] -lt 0) {
                $issues.Add("$label - expected [MD5, nonnegative byte count]")
                continue
            }
            $official = $catalog['files'][$file]
            if ($sig[0] -ne $official[0] -or $sig[1] -ne $official[1]) {
                $issues.Add("$label - signature differs from official dependency")
                continue
            }
            $src = Join-Path $base $file
            if (!(Test-Signature $src $sig)) { $issues.Add("$label - missing file or bytes differ from manifest"); continue }
            $sources[$file] = $src
            $signatures[$file] = $sig
        }
    }
    # Resolve after all packages have been read: several model files are delivered by a sibling bundle.
    foreach ($name in $catalog['bundles'].Keys) {
        $expected = $catalog['bundles'][$name]
        foreach ($kind in $expected.Keys) {
            foreach ($id in $expected[$kind].Keys) {
                $paths = $expected[$kind][$id]
                if ($paths -isnot [array] -or !$paths.Count) { $issues.Add("$name.$kind[$id].dependencies - missing official file list"); continue }
                foreach ($file in $paths) {
                    $dependencies++
                    if (!$sources.ContainsKey($file)) { $issues.Add("$name.$kind[$id].dependencies[$file] - no verified bundle file") }
                }
            }
        }
    }
    Test-MapResourceCatalog $Assets $ids $issues
    if ($issues.Count) { throw ("Resource preflight failed:`n" + (($issues | Sort-Object -Unique) -join "`n")) }
    return [pscustomobject]@{ Ids=$ids; Sources=$sources; Signatures=$signatures; Dependencies=$dependencies; Bundles=$catalog['bundles'].Count }
}

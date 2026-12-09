# Shared by the editor, ordinary play and supervised playtest entry points.
function Resolve-MifaGameDir([string]$Requested) {
    $engine = 'Engine\Binaries\Win64\Game_x64h.exe'
    $locations = @()
    if ($Requested) { $locations += $Requested }
    elseif ($env:Y3_GAME_DIR) { $locations += $env:Y3_GAME_DIR }
    else {
        foreach ($key in @('HKCU:\Software\Reckfeng\Y3Editor\2.0',
                'HKLM:\Software\Reckfeng\Y3Editor\2.0','HKLM:\Software\WOW6432Node\Reckfeng\Y3Editor\2.0')) {
            $value = (Get-ItemProperty -LiteralPath $key -Name EditorPath -ErrorAction SilentlyContinue).EditorPath
            if ($value) { $locations += $value }
        }
        foreach ($drive in [IO.DriveInfo]::GetDrives()) {
            if ($drive.DriveType -ne 'Fixed' -or !$drive.IsReady) { continue }
            foreach ($name in @('Program Files\y3','Program Files (x86)\y3','y3')) {
                $locations += Join-Path $drive.RootDirectory.FullName $name
            }
        }
    }
    foreach ($location in $locations) {
        $root = [Environment]::ExpandEnvironmentVariables($location.Trim().Trim('"'))
        foreach ($suffix in @('', 'games\2.0\game', '2.0\game','game')) {
            $candidate = [IO.Path]::Combine($root,$suffix)
            if ([IO.File]::Exists([IO.Path]::Combine($candidate,$engine))) {
                return (Get-Item -LiteralPath $candidate).FullName
            }
        }
    }
    throw 'Y3 2.0 was not found. Supply -GameDir "D:\path\to\y3" or set Y3_GAME_DIR to the installation directory.'
}

function Find-MifaPython([string]$Project) {
    $candidates = @([pscustomobject]@{ File=(Join-Path (Split-Path -Parent $Project) 'tools\python\python.exe'); Args=@() })
    foreach ($name in @('python.exe','py.exe')) {
        $app = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (!$app -or $app.Source -match '\\Microsoft\\WindowsApps\\python\.exe$') { continue }
        $prefix = if ($name -eq 'py.exe') { '-3' }
        $candidates += [pscustomobject]@{ File=$app.Source; Args=@($prefix | Where-Object { $_ }) }
    }
    foreach ($candidate in $candidates) {
        if (!(Test-Path -LiteralPath $candidate.File -PathType Leaf)) { continue }
        $prefix = $candidate.Args
        try {
            $version = & $candidate.File @prefix -B -c 'import sys, ctypes, msvcrt; print(sys.version.split()[0]); sys.exit(sys.version_info < (3,8))' 2>$null
            if ($LASTEXITCODE -eq 0) {
                $candidate | Add-Member -NotePropertyName Version -NotePropertyValue $version
                return $candidate
            }
        } catch { continue }
    }
}

function Wait-MifaEditor([string]$MapPath,[DateTimeOffset]$Started) {
    $instances = Join-Path $env:LOCALAPPDATA 'Y3Editor\instances'
    $deadline = [DateTime]::UtcNow.AddSeconds(90)
    while ([DateTime]::UtcNow -lt $deadline) {
        foreach ($file in Get-ChildItem -LiteralPath $instances -Filter '*.json' -File -ErrorAction SilentlyContinue) {
            try {
                $state = [IO.File]::ReadAllText($file.FullName) | ConvertFrom-Json
                if ($state.hasMap -and $state.updatedAt -ge $Started.ToUnixTimeMilliseconds()/1000.0 -and
                    [IO.Path]::GetFullPath($state.mapPath) -eq [IO.Path]::GetFullPath($MapPath)) {
                    Write-Output 'Y3 confirmed that the project map is open.'
                    return
                }
            } catch { continue }
        }
        Start-Sleep -Milliseconds 500
    }
    throw 'Y3 was started, but did not confirm opening this project map within 90 seconds.'
}

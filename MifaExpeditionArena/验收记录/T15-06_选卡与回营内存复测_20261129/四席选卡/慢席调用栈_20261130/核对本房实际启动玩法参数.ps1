param([switch]$BoundReader)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../../../..')).Path
$room = Join-Path $root '.mifa_choice_stacks_5dzuenx6/MifaExpeditionArena/maps/EntryMap/script/.log/f046de4525244b269f7277738602ce30'
$perf = Join-Path $room 'performance'
$out = Join-Path $perf 'verified_gameplay_options.json'
if (Test-Path -LiteralPath $out) { throw 'This room already has a receipt' }
if (!(Test-Path -LiteralPath (Join-Path $perf 'choice-stacks/armed.json')) -or
    (Test-Path -LiteralPath (Join-Path $perf 'seat_exits.json'))) { throw 'Expected this active four-seat room' }
if (!$BoundReader) {
    $proc = Start-Process -FilePath 'powershell.exe' -WindowStyle Hidden -Verb RunAs -Wait -PassThru -ArgumentList @('-NoProfile','-File',('"' + $PSCommandPath + '"'),'-BoundReader')
    if ($proc.ExitCode -ne 0) { throw "Bound gameplay metadata reader exited $($proc.ExitCode)" }
    Get-Item -LiteralPath $out | Select-Object Name,Length
    return
}
$meta = Get-Content -LiteralPath (Join-Path $perf 'seat_processes.json') -Raw | ConvertFrom-Json
if ($meta.run -ne 'f046de4525244b269f7277738602ce30' -or $meta.players -ne 4) { throw 'Room identity mismatch' }
$hasher = [Security.Cryptography.SHA256]::Create()
$begin = [Diagnostics.Stopwatch]::GetTimestamp()/[double][Diagnostics.Stopwatch]::Frequency
$receipts = foreach ($entry in $meta.seats.psobject.Properties) {
    $seat = $entry.Name
    $gameId = [int]$entry.Value.pid
    $process = Get-Process -Id $gameId -ErrorAction Stop
    if ($process.ProcessName -ne 'Game_x64h' -or $process.StartTime.ToFileTimeUtc() -ne [long]$entry.Value.process_start_filetime) { throw 'Bound renderer changed' }
    $record = Get-CimInstance -ClassName Win32_Process -Filter ('ProcessId = '+$gameId)
    if ($record.Name -ne 'Game_x64h.exe' -or [Math]::Abs($record.CreationDate.ToFileTimeUtc() - [long]$entry.Value.process_start_filetime) -gt 9) { throw 'CIM birth mismatch' }
    $line = $record.CommandLine
    if ([string]::IsNullOrWhiteSpace($line)) { throw 'No actual command line returned' }
    $safe = @([regex]::Matches($line,'(?i)\blua_mifa_[a-z0-9_]+@[a-z0-9_.-]+') | ForEach-Object {$_.Value})
    [pscustomobject]@{seat=$seat; pid=$gameId; created=[long]$entry.Value.process_start_filetime; image=$record.Name;
        complete_command_line_sha256=[BitConverter]::ToString($hasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($line))).Replace('-','').ToLowerInvariant();
        gameplay_options=$safe}
}
$hasher.Dispose()
$end = [Diagnostics.Stopwatch]::GetTimestamp()/[double][Diagnostics.Stopwatch]::Frequency
$json=[pscustomobject]@{run=$meta.run;begin_qpc=$begin;end_qpc=$end;observed_utc=[DateTime]::UtcNow.ToString('o');source='Win32_Process.CommandLine, four bound images and creation times; only lua_mifa options retained';seats=@($receipts)} | ConvertTo-Json -Depth 5
[IO.File]::WriteAllText($out,$json,[Text.UTF8Encoding]::new($false))

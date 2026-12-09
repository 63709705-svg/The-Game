param(
    [Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{32}$')][string]$RunId,
    [Parameter(Mandatory)][int]$GamePid,
    [Parameter(Mandatory)][long]$StartTicks,
    [Parameter(Mandatory)][ValidatePattern('^Log_[0-9_]+\.log$')][string]$NativeLog
)
$ErrorActionPreference='Stop'
$project=(Get-Item -LiteralPath $PSScriptRoot).Parent.Parent.FullName
$room=Join-Path $project ('maps/EntryMap/script/.log/'+$RunId)
$folder=Join-Path $PSScriptRoot $RunId
$native=Join-Path 'D:/Program Files/y3/games/2.0/game/LocalData/LocalLog' $NativeLog
if (!(Test-Path -LiteralPath $room -PathType Container) -or !(Test-Path -LiteralPath $folder -PathType Container)) {throw 'Unknown test run'}
if (@(Get-ChildItem -LiteralPath $room -File -Filter 'lua_player*').Count) {throw 'The map has already started'}
if (!(Select-String -LiteralPath $native -Pattern 'in on_login_fail' -Quiet) -or !(Select-String -LiteralPath $native -Pattern '^\s*error_code:\s*50\s*$' -Quiet)) {throw 'No matching Y3 login failure'}
$child=Get-CimInstance Win32_Process -Filter "ProcessId = $GamePid"
if (!$child -or $child.Name -ne 'Game_x64h.exe') {throw 'Game launcher unavailable'}
$parent=Get-CimInstance Win32_Process -Filter "ProcessId = $($child.ParentProcessId)"
if (!$parent -or $parent.Name -ne 'python.exe' -or $parent.CommandLine -notlike '*run_check.py*' -or $parent.CommandLine -notlike ('*'+$RunId+'*')) {throw 'Supervisor identity mismatch'}
$game=Get-Process -Id $GamePid
if ($game.StartTime.Ticks -ne $StartTicks -or (Get-Item $native).LastWriteTime -lt $game.StartTime) {throw 'Process was replaced or log does not match'}
if (@(Get-CimInstance Win32_Process -Filter "ParentProcessId = $GamePid").Count) {throw 'Launcher still owns child processes'}
Stop-Process -InputObject $game -Force
for($i=0;$i -lt 20 -and (Get-Process -Id $GamePid -ErrorAction SilentlyContinue);$i++){Start-Sleep -Milliseconds 250}
if ((Get-Process -Id $GamePid -ErrorAction SilentlyContinue) -or @(Get-CimInstance Win32_Process -Filter "ParentProcessId = $($parent.ProcessId)").Count){throw 'Room did not finish closing'}
$checker=Get-CimInstance Win32_Process -Filter "ProcessId = $($parent.ProcessId)"
if ($checker -and $checker.CreationDate -eq $parent.CreationDate -and $checker.CommandLine -eq $parent.CommandLine) {Stop-Process -Id $parent.ProcessId}
$receipt=[ordered]@{room=$RunId;pid=$GamePid;start_ticks=$StartTicks;original_log=$NativeLog;engine_login_code=50;lua_clients_started=0;game_launcher_closed=$true}
[IO.File]::WriteAllText((Join-Path $folder 'launch_login_failure.json'),($receipt | ConvertTo-Json))

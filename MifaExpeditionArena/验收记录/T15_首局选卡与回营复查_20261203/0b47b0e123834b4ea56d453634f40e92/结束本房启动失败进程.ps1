$ErrorActionPreference = 'Stop'
$roomId = '0b47b0e123834b4ea56d453634f40e92'
$instance = Get-CimInstance Win32_Process -Filter 'ProcessId = 227716'
if (!$instance) { exit 0 }
$supervisor = Get-CimInstance Win32_Process -Filter 'ProcessId = 229636'
if ($instance.Name -ne 'Game_x64h.exe' -or $instance.ParentProcessId -ne 229636 -or
    $supervisor.Name -ne 'python.exe' -or $supervisor.CommandLine -notlike '*run_check.py*' -or
    $supervisor.CommandLine -notlike ('*' + $roomId + '*')) { throw 'Room ownership changed.' }
$process = Get-Process -Id 227716
if ($process.StartTime.ToString('yyyy-MM-dd HH:mm:ss') -ne '2026-12-03 08:55:11') { throw 'Process was replaced.' }
$project = (Get-Item -LiteralPath $PSScriptRoot).Parent.Parent.Parent.FullName
$raw = Join-Path $project ('maps/EntryMap/script/.log/' + $roomId)
if (@(Get-ChildItem -LiteralPath $raw -File -Filter 'lua_player*').Count) { throw 'An actual game client started.' }
$startup = 'D:/Program Files/y3/games/2.0/game/LocalData/LocalLog/Log_2026_12_03_08_55_15_627911.log'
if (!(Select-String -LiteralPath $startup -Pattern 'in on_login_fail' -Quiet)) { throw 'Login failure has not been verified.' }
Stop-Process -InputObject $process -Force
if (!$process.WaitForExit(5000)) { throw 'Process still active.' }
[IO.File]::WriteAllText((Join-Path $PSScriptRoot '失败启动器已退出.txt'), "Owned test launcher 227716 closed. No map client started.")

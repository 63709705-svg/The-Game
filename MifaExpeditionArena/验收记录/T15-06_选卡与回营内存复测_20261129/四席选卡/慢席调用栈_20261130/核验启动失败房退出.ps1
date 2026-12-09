param([ValidateSet('38bf8d15f2b04cc2a9a007dcbf84e36f','633d306c19364460a4fda681c78f0a8c','892d6aa0411347c6b0ab4859701419cf')][string]$Run='38bf8d15f2b04cc2a9a007dcbf84e36f')
$ErrorActionPreference='Stop'
$base=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../../../..')).Path
$rid=$Run
$room=Join-Path $base ('.mifa_choice_stacks_5dzuenx6/MifaExpeditionArena/maps/EntryMap/script/.log/'+$rid)
$record=Get-Content -LiteralPath (Join-Path $room 'supervised_gameplay_launch.json') -Raw | ConvertFrom-Json
$expected=@{'38bf8d15f2b04cc2a9a007dcbf84e36f'=117892;'633d306c19364460a4fda681c78f0a8c'=119504;'892d6aa0411347c6b0ab4859701419cf'=123372}
if ($record.root_pid -ne $expected[$rid] -or $record.run -ne $rid) { throw 'Different failed run' }
$original=Get-Process -Id $record.root_pid -ErrorAction SilentlyContinue
$games=@(Get-CimInstance -ClassName Win32_Process -Filter "Name='Game_x64h.exe'")
$scripts=@(Get-CimInstance -ClassName Win32_Process -Filter "Name='python.exe'" |
    Where-Object {$_.CommandLine -and $_.CommandLine.Contains($rid)})
$lock=Join-Path $room 'playtest-owner.lock'
$handle=[IO.File]::Open($lock,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::None)
$handle.Close()
if ($original -or $games.Count -or $scripts.Count) { throw 'Failed-room process or existing game is still running' }
$out=Join-Path $PSScriptRoot ('开局登录失败_'+$rid)
if ($rid -eq '892d6aa0411347c6b0ab4859701419cf') {$out=Join-Path $PSScriptRoot ('开局席位未齐_'+$rid)}
[IO.Directory]::CreateDirectory($out) | Out-Null
foreach ($name in @('supervised_gameplay_launch.json','playtest-supervisor.log')) {
    Copy-Item -LiteralPath (Join-Path $room $name) -Destination (Join-Path $out $name)
}
$info=[ordered]@{run=$rid;root_pid=$record.root_pid;root_pid_absent=$true;global_game_count=$games.Count;
    matching_python_command_count=$scripts.Count;owner_lock_released=$true;
    native_lua_logs=@(Get-ChildItem -LiteralPath $room -Filter 'lua_player0*.log').Count;
    observed_utc=[DateTime]::UtcNow.ToString('o')}
$json=$info|ConvertTo-Json
[IO.File]::WriteAllText((Join-Path $out '独立进程与锁核查.json'),$json,[Text.UTF8Encoding]::new($false))
$json

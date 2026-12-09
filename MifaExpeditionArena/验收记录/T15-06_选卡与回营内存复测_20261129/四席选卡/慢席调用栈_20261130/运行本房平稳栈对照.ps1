param([Parameter(Mandatory=$true)][string]$RunDirectory)
$ErrorActionPreference = 'Stop'
$room = (Resolve-Path -LiteralPath $RunDirectory).Path
$project = [IO.DirectoryInfo]::new($room).Parent.Parent.Parent.Parent.Parent
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../../../..')).Path
$fixture = Join-Path $root '.mifa_choice_stacks_5dzuenx6'
$expected = Join-Path $fixture 'MifaExpeditionArena/maps/EntryMap/script/.log/aa1acec455174d8f894904dd85ea834e'
if ($room -ne (Resolve-Path -LiteralPath $expected).Path) { throw 'Not this supervised four-seat run' }
if (Test-Path -LiteralPath (Join-Path $room 'performance/stop_present')) { throw 'Run has ended' }
$tool = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '阶段内平稳菜单调用栈.py')).Path
$python = (Resolve-Path -LiteralPath (Join-Path $root 'tools/python/python.exe')).Path
$argv = @('-I','-B','-X','utf8',('"' + $tool + '"'),('"' + $room + '"')) -join ' '
$proc = Start-Process -WindowStyle Hidden -PassThru -FilePath $python -ArgumentList $argv -Verb RunAs -WorkingDirectory $root
$proc.WaitForExit()
if ($proc.ExitCode -ne 0) { throw "P2 normal stack helper exited $($proc.ExitCode)" }
Get-Item -LiteralPath (Join-Path $room 'performance/choice-stacks/phase_control.json') | Select-Object Name,Length

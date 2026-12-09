param([ValidateSet('Check','Install','Restore')][string]$Mode='Check')
$ErrorActionPreference='Stop'
$project=(Get-Item -LiteralPath $PSScriptRoot).Parent.Parent.Parent.Parent.Parent.FullName
$prior=Join-Path (Split-Path -Parent $PSScriptRoot) '真实选卡短窗/正式底版'
$manifest=Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '源清单.json') | ConvertFrom-Json
$files=@('Playtest.ps1','playtest_assets/run_check.py','playtest_assets/verify_target_tracy.py',
    'maps/EntryMap/script/mifa_natural_party_check.lua','maps/EntryMap/script/mifa_target_tracy_check.lua')
$formal=@{'Playtest.ps1'='B645469B473E0229F257C58C90FFFD68D43607D0ED0BEE861635EC988BAD78F8';
    'run_check.py'='862BC8888E84A519920DF5CD8ED63EA9C79777267CC37D6377E385966E5AA9AF';
    'mifa_natural_party_check.lua'='5C08EFAE46301CA30F7286A13939E23F0BD62B8BB9697E0ED98351A2A5550F1E'}
if((Get-FileHash -LiteralPath (Join-Path $project 'maps/EntryMap/script/mifa_choice_view.lua')).Hash -ne '6DD2871046A21C41D7866A249ECC23783C6EC01917ECC16E19A32D31B422D858'){
    throw 'This probe measures only the J card version.'
}
foreach($file in $files){
    $name=Split-Path -Leaf $file
    $live=Join-Path $project $file
    if((Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $name)).Hash -ne $manifest.$name){throw "Probe hash changed: $name"}
    if($formal.ContainsKey($name) -and (Get-FileHash -LiteralPath (Join-Path $prior $name)).Hash -ne $formal[$name]){throw "Formal backup changed: $name"}
    if($Mode -eq 'Restore'){
        if((Get-FileHash -LiteralPath $live).Hash -ne $manifest.$name){throw "Live probe changed: $name"}
    }elseif($formal.ContainsKey($name)){
        if((Get-FileHash -LiteralPath $live).Hash -ne $formal[$name]){throw "Live formal changed: $name"}
    }elseif(Test-Path -LiteralPath $live){throw "Separate diagnostic is active: $name"}
}
if($Mode -eq 'Check'){Write-Output 'J card and five source guards verified.';return}
foreach($file in $files){
    $name=Split-Path -Leaf $file
    $live=Join-Path $project $file
    if($Mode -eq 'Install'){
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $live
    }elseif($formal.ContainsKey($name)){
        Copy-Item -LiteralPath (Join-Path $prior $name) -Destination $live
    }else{
        Move-Item -LiteralPath $live -Destination (Join-Path $PSScriptRoot ('收回_'+$name)) -Force
    }
}
Write-Output "$Mode finished for the five temporary sources."

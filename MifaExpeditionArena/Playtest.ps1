param(
    [string]$GameDir,
    [switch]$PrepareOnly,
    [switch]$CheckEnvironment,
    [switch]$WaitForEditor,
    [switch]$OpenEditor,
    [switch]$Solo,
    [switch]$Capture,
    [switch]$WasdTest,
    [switch]$CheckWalls,
    [switch]$CheckOrdinaryEntry,
    [switch]$CheckField,
    [switch]$CheckCameraWindow,
    [switch]$CheckLocalSettings,
    [switch]$TracePlayerText,
    [switch]$CheckCombat,
    [switch]$CheckSpitter,
    [switch]$CheckGrowth,
    [switch]$CheckPickupLayers,
    [switch]$CheckChoices,
    [switch]$CheckCommonUpgrades,
    [switch]$CheckReroll,
    [switch]$CheckBanish,
    [switch]$CheckPin,
    [switch]$CheckRelicChest,
    [switch]$CheckChestRewards,
    [switch]$CheckScrollPair,
    [switch]$CheckScrollEmpty,
    [switch]$CheckStrideSolo,
    [switch]$CheckStridePair,
    [switch]$CheckShardHealSolo,
    [switch]$CheckShardHealPair,
    [switch]$CheckArmorSolo,
    [switch]$CheckArmorPair,
    [switch]$CheckOmenSolo,
    [switch]$CheckOmenPair,
    [switch]$CheckCompanionPair,
    [switch]$CheckCompanionTrio,
    [switch]$CheckStillSolo,
    [switch]$CheckStillPair,
    [switch]$CheckBackSolo,
    [switch]$CheckBackPair,
    [switch]$CheckCritHealSolo,
    [switch]$CheckCritHealPair,
    [switch]$CheckAttuneRelicSolo,
    [switch]$CheckAttuneRelicPair,
    [switch]$CheckStillCastSolo,
    [switch]$CheckStillCastPair,
    [switch]$CheckRiskStrideSolo,
    [switch]$CheckRiskStridePair,
    [switch]$CheckLuckStoreSolo,
    [switch]$CheckLuckStorePair,
    [switch]$CheckPotionSolo,
    [switch]$CheckPotionPair,
    [switch]$CheckPotionTrio,
    [switch]$CheckBattleRelicSolo,
    [switch]$CheckBattleRelicPair,
    [switch]$CheckBattleRelicTrio,
    [switch]$CheckChestPinSolo,
    [switch]$CheckChestPinPair,
    [switch]$CheckChestPinTrio,
    [switch]$CheckEventPinSolo,
    [switch]$CheckEventPinPair,
    [switch]$CheckEventPinTrio,
    [switch]$CheckRefineSolo,
    [switch]$CheckRefinePair,
    [switch]$CheckRefineTrio,
    [switch]$CheckGrowthRelicSolo,
    [switch]$CheckGrowthRelicPair,
    [switch]$CheckGrowthRelicTrio,
    [switch]$CheckCoop,
    [switch]$CheckRescue,
    [switch]$CheckSave,
    [switch]$CheckRelicRightsSave,
    [switch]$CheckCapacityMigration,
    [switch]$CheckReceiptArchive,
    [switch]$CheckRound,
    [switch]$CheckSeal,
    [switch]$CheckSealRelease,
    [switch]$CheckNightspores,
    [switch]$CheckImprint,
    [switch]$CheckBuild,
    [switch]$CheckSlotGates,
    [switch]$CheckElements,
    [switch]$CheckCardinal,
    [switch]$CheckDuoRoles,
    [switch]$CheckPiercing,
    [switch]$CheckLampField,
    [switch]$CheckStepMark,
    [switch]$CheckBeam,
    [switch]$CheckSeeking,
    [switch]$CheckForkBeam,
    [switch]$CheckBeamAura,
    [switch]$CheckOrbit,
    [switch]$CheckWings,
    [switch]$CheckFalling,
    [switch]$CheckReturnBlade,
    [switch]$CheckFamiliar,
    [switch]$CheckSpellAttributes,
    [switch]$CheckHexBomb,
    [switch]$CheckPhantom,
    [switch]$CheckRockyRoad,
    [switch]$CheckScepter,
    [switch]$CheckSlam,
    [switch]$CheckBarrage,
    [switch]$CheckScythe,
    [switch]$CheckSwipe,
    [switch]$CheckVine,
    [switch]$CheckDice,
    [switch]$CheckTremor,
    [switch]$CheckBuzzsaw,
    [switch]$ExpandedSpells,
    [switch]$CheckExpedition,
    [switch]$CheckBoss,
    [switch]$CheckArt,
    [switch]$FullArtDensity,
    [switch]$TrackingWarning,
    [switch]$ThirdStageWarning,
    [switch]$RescueBossWarning,
    [switch]$PartyChoiceCards,
    [switch]$CheckPerformance,
    [switch]$CheckNaturalParty,
    [switch]$PartySoak30,
    [switch]$PartyBossHeap,
    [switch]$PartyCampCollection,
    [switch]$PartyWarmSources,
    [switch]$ProbeGhostOutline,
    [switch]$TracePickupEffects,
    [switch]$LegacyChoicePanels,
    [switch]$ChoiceVisibilityProbe,
    [switch]$TraceChoiceGraphics,
    [switch]$ChoiceAudioTiming,
    [switch]$ChoiceAudioExposure,
    [switch]$TraceChoiceWait,
    [switch]$TraceChoiceStacks,
    [switch]$TraceChoiceLevel17,
    [switch]$TraceAllPartyMenus,
    [switch]$ChoiceDisplayTiming,
    [switch]$ChoicePoseTiming,
    [switch]$ChoiceStopTiming,
    [switch]$ChoiceFreezeBatch,
    [switch]$IndependentPartyMovement,
    [ValidateSet("empty","live")][string]$HordePrecondition,
    [switch]$HideTestParticles,
    [switch]$HideBossWarningHUD,
    [switch]$SkipBossWarningArrow,
    [switch]$DelayFirstFiveWay,
    [switch]$DelayFiveWayHUD,
    [switch]$LazyBossWarningHUD,
    [switch]$TraceSeatPresent,
    [switch]$ExposeSeatWindows,
    [switch]$CheckMobLoad,
    [switch]$CheckCameraPair,
    [switch]$CheckIdentityPair,
    [switch]$CheckInputPair,
    [switch]$CheckMoveRecovery,
    [switch]$CheckFirstMoveGuide,
    [switch]$AutoWindowInput,
    [switch]$ProbeNativeCards,
    [switch]$PerimeterViews,
    [switch]$CheckAccount,
    [ValidateSet('backup','reclaim','verify','restore')][string]$TestProfileMaintenance,
    [string]$ProfileMaintenancePlan,
    [switch]$CheckRestartTen,
    [switch]$CheckSoak30,
    [switch]$CheckCampMemory,
    [switch]$CampRegions,
    [switch]$CheckUnitLifetimes,
    [switch]$CheckMoveMemory,
    [switch]$EnemyLifeCombat,
    [switch]$EnemyAppearance,
    [ValidateSet('normal','disabled')] [string]$PlacedAttackProbe,
    [switch]$ProfileCalibration,
    [switch]$LifetimeListeners,
    [switch]$LifetimeSubstrates,
    [switch]$LifetimeTransitions,
    [switch]$LifetimeCadence,
    [switch]$LifetimeColdRestart,
    [switch]$StockEnemyLifetimes,
    [switch]$FullExpeditions,
    [switch]$MemoryAttribution,
    [switch]$CheckResourceMemory,
    [switch]$UnitModelProbe,
    [switch]$VisionHeapProbe,
    [switch]$HeapCommitStacks,
    [switch]$NaturalHeapWindow,
    [switch]$TraceSoloHeap,
    [switch]$CompressSoloHeap,
    [switch]$LegacyEnemyModels,
    [switch]$LegacyShardLabels,
    [ValidateRange(1,2147483647)][int]$ComparisonSeed,
    [switch]$ShardLabelProbe,
    [switch]$UnitPoolProbe,
    [switch]$ScreenshotMemory,
    [switch]$CheckFaultRecovery,
    [ValidateSet('transport','native','lateack','lateackretry')][string]$PeerLoss,
    [ValidatePattern('^[0-9a-f]{32}$')][string]$PeerRejoinWriter,
    [ValidateSet('choice','seal')][string]$PeerScenario,
    [switch]$CheckSoloExit,
    [switch]$AccountEdges,
    [switch]$BossEdges,
    [ValidateSet('baseline','tuned')] [string]$PaceProfile = 'tuned',
    [switch]$ClickCard,
    [switch]$CheckDirections,
    [switch]$Training,
    [switch]$CloseAfterTraining,
    [switch]$DeveloperCamera,
    [switch]$GameCamera,
    [switch]$ProfileDistance,
    [ValidateRange(0, 300)]
    [int]$InputSeconds = 0,
    [ValidateSet('1', '2', '3', '4')]
    [string]$Players = '1'
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'playtest_assets\y3_local.ps1')
if ($AutoWindowInput -and ((!$CheckCameraWindow -and !$CheckInputPair -and !$CheckDuoRoles) -or $ProbeNativeCards)) {
    throw '-AutoWindowInput requires -CheckCameraWindow, -CheckInputPair or -CheckDuoRoles and real window input.'
}
$GameDir = Resolve-MifaGameDir $GameDir
if ($CheckOrdinaryEntry -and (@($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckOrdinaryEntry','Solo','Players','GameCamera','GameDir') }).Count -or $Players -ne '1')) {
    throw 'Use -CheckOrdinaryEntry with one ordinary player and the game camera.'
}
if ($PeerLoss -and (!$CheckFaultRecovery -or !$Capture -or !(Test-Path -LiteralPath (Join-Path $PSScriptRoot '.mifa-capacity-fixture.json') -PathType Leaf))) {
    throw 'Peer loss checks require -CheckFaultRecovery -Capture in an isolated project from prepare_capacity_project.py.'
}
if ($PeerScenario -and !$PeerLoss) { throw 'Choose -PeerLoss with -PeerScenario.' }
if ($PeerRejoinWriter -and ($PeerLoss -ne 'transport' -or !$PeerScenario)) { throw 'Resume only a private peer interruption with its original scenario.' }
if ($PeerLoss -in @('lateack','lateackretry') -and $PeerScenario -ne 'choice') { throw 'Use -PeerScenario choice for the two-owner late acknowledgment controls.' }
if ($WaitForEditor -and !$OpenEditor) { throw '-WaitForEditor requires -OpenEditor.' }
if ($PrepareOnly -or $CheckEnvironment) {
    if (@($PSBoundParameters.Keys | Where-Object { $_ -notin @('PrepareOnly','CheckEnvironment','GameDir') }).Count) {
        throw 'Use preparation or environment checks separately from game/editor start modes.'
    }
    if ($CheckEnvironment) {
        $python = Find-MifaPython $PSScriptRoot
        Write-Output 'Y3 2.0 engine found.'
        if ($python) {
            Write-Output "Optional automated-playtest Python: $($python.Version)."
            $pythonPrefix = $python.Args
            $probe = @'
from importlib import import_module
for name, module in (('Pillow', 'PIL.Image'), ('msgpack', 'msgpack')):
    try:
        import_module(module)
        status = 'available'
    except (ImportError, OSError):
        status = 'unavailable'
    print('Optional map rebuild tool ' + name + ': ' + status)
'@
            & $python.File @pythonPrefix -B -c $probe
        }
        else { Write-Output 'Optional automated-playtest Python: unavailable. Ordinary play and the editor can run.' }
    }
    if ($PrepareOnly) { & (Join-Path $PSScriptRoot 'playtest_assets\initialize_resources.ps1') -GameDir $GameDir }
    return
}
if ($Solo -and $PSBoundParameters.ContainsKey('Players') -and $Players -ne '1') {
    throw '-Solo requires -Players 1 when both options are supplied.'
}
$shortSpell = foreach ($spellSuite in @('piercing','lampfield','stepmark','beam','seeking','forkbeam',
        'beamaura','orbit','wings','falling','returnblade','familiar','hexbomb','phantom','rockyroad','spellattributes',
        'scepter','slam','barrage','scythe','swipe','vine','dice','tremor','buzzsaw','sealrelease','nightspores')) {
    if ($PSBoundParameters["Check$spellSuite"]) { $spellSuite; break }
}
$spellPair = $CheckCardinal -or $shortSpell -or $CheckDuoRoles -or $CheckSlotGates
$playerCount = if ($Solo) { 1 } elseif ($spellPair -and !$PSBoundParameters.ContainsKey('Players')) { 2 } else { [int]$Players }
if ($shortSpell -and ($playerCount -ne 2 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @("Check$shortSpell",'Capture','Players','GameCamera','GameDir') }).Count)) {
    throw 'Use one short spell check with two test clients and the game camera.'
}
if ($CheckDuoRoles -and ($playerCount -ne 2 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckDuoRoles','Players','GameCamera','GameDir','Capture','AutoWindowInput') }).Count)) {
    throw 'Use -CheckDuoRoles with two clients and the game camera.'
}
if ($CheckSlotGates -and ($playerCount -ne 2 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckSlotGates','Players','GameCamera','GameDir','Capture','ExpandedSpells') }).Count)) {
    throw 'Use -CheckSlotGates with two clients and the game camera, optionally -ExpandedSpells and -Capture.'
}
if ($CheckReroll -and (!$CheckCommonUpgrades -or $playerCount -ne 2)) { throw '-CheckReroll requires -CheckCommonUpgrades -Players 2 -GameCamera.' }
if (($CheckBanish -or $CheckPin) -and (!$CheckCommonUpgrades -or $playerCount -ne 2 -or ($CheckBanish -and $CheckPin) -or $CheckReroll)) { throw 'Run one card action with -CheckCommonUpgrades -Players 2 -GameCamera.' }
$chestSuites = @('relicchest','chestrewards','scrollpair','scrollempty','stridesolo','stridepair','shardhealsolo','shardhealpair','armorsolo','armorpair','omensolo','omenpair','companionpair','companiontrio','stillsolo','stillpair','backsolo','backpair','crithealsolo','crithealpair','attunerelicsolo','attunerelicpair','stillcastsolo','stillcastpair','riskstridesolo','riskstridepair','luckstoresolo','luckstorepair','potionsolo','potionpair','potiontrio','battlerelicsolo','battlerelicpair','battlerelictrio','growthrelicsolo','growthrelicpair','growthrelictrio','refinesolo','refinepair','refinetrio','chestpinsolo','chestpinpair','chestpintrio','eventpinsolo','eventpinpair','eventpintrio' | Where-Object { $PSBoundParameters["Check$_"] })
$chestPlayers = if ($CheckStrideSolo -or $CheckShardHealSolo -or $CheckArmorSolo -or $CheckOmenSolo -or $CheckStillSolo -or $CheckBackSolo -or $CheckCritHealSolo -or $CheckAttuneRelicSolo -or $CheckStillCastSolo -or $CheckRiskStrideSolo -or $CheckLuckStoreSolo -or $CheckPotionSolo -or $CheckBattleRelicSolo -or $CheckGrowthRelicSolo -or $CheckRefineSolo -or $CheckChestPinSolo -or $CheckEventPinSolo) { 1 } elseif ($CheckCompanionTrio -or $CheckPotionTrio -or $CheckBattleRelicTrio -or $CheckGrowthRelicTrio -or $CheckRefineTrio -or $CheckChestPinTrio -or $CheckEventPinTrio) { 3 } else { 2 }
if ($chestSuites.Count -and (!$CheckCommonUpgrades -or $playerCount -ne $chestPlayers -or $chestSuites.Count -gt 1 -or $CheckReroll -or $CheckBanish -or $CheckPin)) { throw "Run one chest suite with -CheckCommonUpgrades -Players $chestPlayers -GameCamera." }
if ($CheckCommonUpgrades -and (!$GameCamera -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckCommonUpgrades','CheckReroll','CheckBanish','CheckPin','CheckRelicChest','CheckChestRewards','CheckScrollPair','CheckScrollEmpty','CheckStrideSolo','CheckStridePair','CheckShardHealSolo','CheckShardHealPair','CheckArmorSolo','CheckArmorPair','CheckOmenSolo','CheckOmenPair','CheckCompanionPair','CheckCompanionTrio','CheckStillSolo','CheckStillPair','CheckBackSolo','CheckBackPair','CheckCritHealSolo','CheckCritHealPair','CheckAttuneRelicSolo','CheckAttuneRelicPair','CheckStillCastSolo','CheckStillCastPair','CheckRiskStrideSolo','CheckRiskStridePair','CheckLuckStoreSolo','CheckLuckStorePair','CheckPotionSolo','CheckPotionPair','CheckPotionTrio','CheckBattleRelicSolo','CheckBattleRelicPair','CheckBattleRelicTrio','CheckGrowthRelicSolo','CheckGrowthRelicPair','CheckGrowthRelicTrio','CheckRefineSolo','CheckRefinePair','CheckRefineTrio','CheckChestPinSolo','CheckChestPinPair','CheckChestPinTrio','CheckEventPinSolo','CheckEventPinPair','CheckEventPinTrio','Solo','Players','GameCamera','GameDir','Capture') }).Count)) {
    throw 'Use -CheckCommonUpgrades with -Solo or -Players 2/3/4 and -GameCamera, optionally -Capture.'
}
if ($TestProfileMaintenance -or $ProfileMaintenancePlan) {
    if (!$TestProfileMaintenance -or !$ProfileMaintenancePlan -or $playerCount -ne 1 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('TestProfileMaintenance','ProfileMaintenancePlan','Solo','GameCamera','GameDir') }).Count) {
        throw 'Use -TestProfileMaintenance with its exact archived -ProfileMaintenancePlan and one client.'
    }
    $ProfileMaintenancePlan=(Resolve-Path -LiteralPath $ProfileMaintenancePlan).Path
}
if ($CheckCardinal -and ($playerCount -ne 2 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckCardinal','ExpandedSpells','Capture','Players','GameCamera','GameDir') }).Count)) {
    throw 'Use -CheckCardinal with two test clients and the game camera.'
}
if ($TracePlayerText -and !($CheckLocalSettings -or ($CheckBoss -and $BossEdges))) {
    throw '-TracePlayerText requires the local settings or solo boss edges check.'
}
if ($CheckLocalSettings) {
    if ($playerCount -ne 1 -or !$GameCamera -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckLocalSettings','Solo','Players','GameCamera','GameDir','TracePlayerText') }).Count) {
        throw 'Use -CheckLocalSettings with one local client and -GameCamera.'
    }
    $CheckField = $true
}
if ($CheckCameraWindow) {
    if ($playerCount -ne 1 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckCameraWindow','GameCamera','DeveloperCamera','Solo','Players','GameDir','Capture','InputSeconds','AutoWindowInput') }).Count) {
        throw 'Use -CheckCameraWindow with one client and a camera mode.'
    }
    $CheckField = $true
    if ($InputSeconds -eq 0) { $InputSeconds = 120 }
}
if ($ProbeNativeCards -and !$CheckInputPair) { throw '-ProbeNativeCards requires -CheckInputPair.' }
if ($CheckMoveRecovery -and (!$CheckInputPair -or $ProbeNativeCards)) { throw '-CheckMoveRecovery requires -CheckInputPair and real game window input.' }
if ($CheckFirstMoveGuide -and (!$CheckInputPair -or !$AutoWindowInput -or $ProbeNativeCards -or $CheckMoveRecovery)) { throw '-CheckFirstMoveGuide requires -CheckInputPair -AutoWindowInput with its own ground-click scenario.' }
if ($CheckInputPair -and ($playerCount -ne 2 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckInputPair','CheckMoveRecovery','CheckFirstMoveGuide','Players','Capture','GameCamera','GameDir','ProbeNativeCards','AutoWindowInput') }).Count)) {
    throw 'Use -CheckInputPair -Players 2 with the game camera.'
}
if ($CheckIdentityPair -and ($playerCount -ne 2 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckIdentityPair','Players','Capture','GameCamera','GameDir') }).Count)) {
    throw 'Use -CheckIdentityPair -Players 2 with the game camera.'
}
if ($PerimeterViews -and (!$CheckCameraPair -or !$Capture)) { throw '-PerimeterViews requires -CheckCameraPair -Capture.' }
if ($CheckCameraPair -and ($playerCount -ne 2 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckCameraPair','PerimeterViews','Players','Capture','GameCamera','GameDir') }).Count)) {
    throw 'Use -CheckCameraPair -Players 2 with the game camera.'
}
if ($CheckMobLoad -and ($playerCount -notin @(2,4) -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckMobLoad','Players','GameCamera','GameDir') }).Count)) {
    throw 'Use -CheckMobLoad -Players 2 or 4 with the game camera.'
}
$overlapPerformance = $CheckPerformance -and $playerCount -in @(2,4)
if ($PartyBossHeap -and !$PartySoak30) { throw '-PartyBossHeap requires -PartySoak30.' }
if ($PartyWarmSources -and !$PartySoak30) { throw '-PartyWarmSources requires -PartySoak30.' }
if ($PartyCampCollection -and !$PartySoak30) { throw '-PartyCampCollection requires -PartySoak30.' }
if ($ProbeGhostOutline -and !($overlapPerformance -and $playerCount -eq 4 -and $TraceSeatPresent)) {
    throw 'Use -ProbeGhostOutline with -CheckPerformance -Players 4 -TraceSeatPresent.'
}
if ($PartySoak30) {
    $allowed = @('PartySoak30','PartyBossHeap','PartyCampCollection','PartyWarmSources','CheckNaturalParty','Players','GameCamera','GameDir','ExpandedSpells','IndependentPartyMovement','TraceChoiceWait')
    if (!$CheckNaturalParty -or $playerCount -ne 4 -or !$ExpandedSpells -or !$IndependentPartyMovement -or !$TraceChoiceWait -or @($PSBoundParameters.Keys | Where-Object { $_ -notin $allowed }).Count) {
        throw 'Use -PartySoak30 -CheckNaturalParty -Players 4 -GameCamera -ExpandedSpells -IndependentPartyMovement -TraceChoiceWait.'
    }
}
if ($IndependentPartyMovement -and !$CheckNaturalParty) { throw '-IndependentPartyMovement requires -CheckNaturalParty.' }
if ($TraceChoiceStacks -and (!$CheckNaturalParty -or !$IndependentPartyMovement -or $ChoicePoseTiming -or $ChoiceDisplayTiming -or $ChoiceStopTiming)) { throw '-TraceChoiceStacks requires an ordinary independent four-seat game.' }
# The level sampler observes Windows only. The separate historical stack switch also changes initial steering.
if ($TraceChoiceLevel17 -and !$TraceChoiceWait) { throw '-TraceChoiceLevel17 requires -TraceChoiceWait.' }
if ($TraceAllPartyMenus -and (!$TraceChoiceWait -or !$ExpandedSpells -or $TraceChoiceLevel17 -or $TraceChoiceStacks)) {
    throw '-TraceAllPartyMenus requires the independent expanded expedition with -TraceChoiceWait.'
}
if ($LegacyChoicePanels -and !$CheckNaturalParty) { throw '-LegacyChoicePanels requires -CheckNaturalParty.' }
if ($ChoiceVisibilityProbe -and (!$CheckNaturalParty -or $IndependentPartyMovement -or $LegacyChoicePanels)) { throw 'Use -ChoiceVisibilityProbe with the normal four-seat expedition and current panels.' }
if ($ChoiceFreezeBatch -and (!$CheckUnitLifetimes -or $playerCount -ne 1 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckUnitLifetimes','ChoiceFreezeBatch','Solo','Players','GameCamera','GameDir') }).Count)) { throw '-ChoiceFreezeBatch requires a separate single-client -CheckUnitLifetimes room.' }
if ($ChoiceStopTiming -and (!$CheckNaturalParty -or !$IndependentPartyMovement -or !$TraceChoiceWait -or $ChoicePoseTiming -or $ChoiceDisplayTiming -or $ChoiceAudioExposure -or $ChoiceAudioTiming -or $TraceChoiceGraphics -or $LegacyChoicePanels -or $ChoiceVisibilityProbe -or $StockEnemyLifetimes)) { throw '-ChoiceStopTiming requires four independent natural players with the ordinary card and opening sound and -TraceChoiceWait.' }
if ($ChoicePoseTiming -and (!$CheckNaturalParty -or !$IndependentPartyMovement -or $ChoiceDisplayTiming -or $ChoiceAudioExposure -or $ChoiceAudioTiming -or $TraceChoiceGraphics -or $LegacyChoicePanels -or $ChoiceVisibilityProbe -or $StockEnemyLifetimes)) { throw '-ChoicePoseTiming requires four independent natural players with the ordinary card display and sound.' }
if ($ChoiceDisplayTiming -and (!$CheckNaturalParty -or !$IndependentPartyMovement -or $ChoiceAudioExposure -or $ChoiceAudioTiming -or $TraceChoiceGraphics -or $LegacyChoicePanels -or $ChoiceVisibilityProbe -or $StockEnemyLifetimes)) { throw '-ChoiceDisplayTiming requires four independent natural players with ordinary cards, sound and enemy lifetimes.' }
if ($TraceChoiceWait -and (!$CheckNaturalParty -or !$IndependentPartyMovement -or $ChoiceAudioExposure -or $ChoiceAudioTiming -or $TraceChoiceGraphics -or $LegacyChoicePanels -or $ChoiceVisibilityProbe -or $StockEnemyLifetimes)) { throw '-TraceChoiceWait requires the current four-seat independent natural expedition using ordinary cards, sound and input.' }
if ($ChoiceAudioExposure -and (!$CheckNaturalParty -or $TraceChoiceGraphics -or $ChoiceAudioTiming -or $ChoiceVisibilityProbe)) { throw '-ChoiceAudioExposure requires the four-seat natural expedition with basic frame tracing.' }
if ($ChoiceAudioTiming -and (!$TraceChoiceGraphics -or !$CheckNaturalParty -or $ChoiceVisibilityProbe)) { throw '-ChoiceAudioTiming requires the complete four-seat choice graphics comparison.' }
if ($TraceChoiceGraphics -and (!$CheckNaturalParty -or $ChoiceVisibilityProbe)) { throw '-TraceChoiceGraphics requires a complete four-seat natural expedition.' }
if ($TracePickupEffects -and !($CheckNaturalParty -or $CheckChoices)) { throw '-TracePickupEffects requires -CheckNaturalParty or -CheckChoices.' }
if ($CheckNaturalParty -and ($playerCount -ne 4 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckNaturalParty','PartySoak30','PartyBossHeap','PartyCampCollection','PartyWarmSources','Players','GameCamera','GameDir','ExpandedSpells','TracePickupEffects','IndependentPartyMovement','LegacyChoicePanels','ChoiceVisibilityProbe','StockEnemyLifetimes','TraceChoiceGraphics','ChoiceAudioTiming','ChoiceAudioExposure','TraceChoiceWait','TraceChoiceStacks','TraceChoiceLevel17','TraceAllPartyMenus','ChoiceDisplayTiming','ChoicePoseTiming','ChoiceStopTiming') }).Count)) {
    throw 'Use -CheckNaturalParty -Players 4 with the normal game camera.'
}
if ($HordePrecondition -and (!$overlapPerformance -or $playerCount -ne 4 -or $Capture -or $HideTestParticles -or $HideBossWarningHUD -or $SkipBossWarningArrow -or $DelayFirstFiveWay -or $DelayFiveWayHUD -or $LazyBossWarningHUD -or $LegacyEnemyModels -or $ExposeSeatWindows)) {
    throw 'Use -HordePrecondition empty/live with four ordinary performance clients, normal visuals and no captures.'
}
if ($ExposeSeatWindows -and !$TraceSeatPresent) { throw '-ExposeSeatWindows requires -TraceSeatPresent.' }
if ($LegacyEnemyModels -and !($overlapPerformance -or ($CheckSoak30 -and $FullExpeditions))) {
    throw 'Use -LegacyEnemyModels with an overlap performance or full expedition comparison.'
}
if ($LegacyShardLabels -and !($CheckSoak30 -and $FullExpeditions)) {
    throw 'Use -LegacyShardLabels with a full expedition comparison.'
}
if ($PSBoundParameters.ContainsKey('ComparisonSeed') -and !($CheckSoak30 -and $FullExpeditions) -and !($CheckChoices -and !$ClickCard)) {
    throw 'Use -ComparisonSeed with a full expedition comparison or the single-player choice replay.'
}
if (($HideTestParticles -or $HideBossWarningHUD -or $SkipBossWarningArrow -or $DelayFirstFiveWay -or $DelayFiveWayHUD -or $LazyBossWarningHUD -or $TraceSeatPresent) -and !($overlapPerformance -and $playerCount -eq 4)) {
    throw 'Four-seat render diagnostics require -CheckPerformance -Players 4.'
}
if ($CheckPerformance) {
    if ($playerCount -notin @(1,2,4) -or ($Capture -and !$overlapPerformance) -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckPerformance','Solo','Players','GameCamera','GameDir','Capture','HideTestParticles','HideBossWarningHUD','SkipBossWarningArrow','DelayFirstFiveWay','DelayFiveWayHUD','LazyBossWarningHUD','LegacyEnemyModels','TraceSeatPresent','ExposeSeatWindows','HordePrecondition','ProbeGhostOutline') }).Count) {
        throw 'Use -CheckPerformance -Solo for the baseline or -Players 2/4 for overlap. Overlap accepts -Capture.'
    }
    if (!$overlapPerformance) { $CheckArt = $true }
}
if ($RescueBossWarning) { $ThirdStageWarning=$true }
if ($ThirdStageWarning) { $TrackingWarning=$true }
if ($TrackingWarning) { $FullArtDensity=$true }
if ($FullArtDensity -and !($CheckArt -and $playerCount -eq 4)) { throw 'Full-density presentation checks require -CheckArt -Players 4.' }
if ($PartyChoiceCards -and !($CheckArt -and $playerCount -eq 4 -and $Capture -and $GameCamera)) { throw 'Use -PartyChoiceCards with -CheckArt -Players 4 -GameCamera -Capture.' }
if ($CheckArt -and !$CheckPerformance -and ($playerCount -notin @(1,4) -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckArt','Solo','Players','Capture','FullArtDensity','TrackingWarning','ThirdStageWarning','RescueBossWarning','PartyChoiceCards','GameCamera','GameDir') }).Count)) { throw 'Use -CheckArt with one campaign client or four local overlay clients.' }
if ($AccountEdges -and !$CheckAccount) { throw '-AccountEdges requires -CheckAccount.' }
if ($MemoryAttribution -and !$CheckSoak30) { throw '-MemoryAttribution requires -CheckSoak30.' }
if ($FullExpeditions) {
    if (!$CheckSoak30 -or !$Capture) { throw 'Use -CheckSoak30 -FullExpeditions -Solo -GameCamera -Capture.' }
    $MemoryAttribution = $true
}
$selectedMemoryProbes = @(@($UnitModelProbe,$ShardLabelProbe,$UnitPoolProbe,$ScreenshotMemory) | Where-Object { $_.IsPresent })
if ($VisionHeapProbe -and !($CheckResourceMemory -and $UnitModelProbe -and $TraceSoloHeap -and $CompressSoloHeap)) {
    throw '-VisionHeapProbe requires the single-client unit model probe with compressed heap tracing.'
}
if ($HeapCommitStacks -and !$VisionHeapProbe) { throw '-HeapCommitStacks requires -VisionHeapProbe.' }
if ($CompressSoloHeap -and !$TraceSoloHeap) { throw '-CompressSoloHeap requires -TraceSoloHeap.' }
if ($TraceSoloHeap -and (!$CheckResourceMemory -or !$UnitModelProbe -or $playerCount -ne 1 -or $Capture)) {
    throw '-TraceSoloHeap requires the single-client unit model probe without capture.'
}
if ($selectedMemoryProbes.Count -gt 0 -and (!$CheckResourceMemory -or $CheckSoloExit -or $selectedMemoryProbes.Count -ne 1)) {
    throw 'Select one memory probe with -CheckResourceMemory -Solo.'
}
if ($ScreenshotMemory -and !$Capture) { throw '-ScreenshotMemory requires -Capture for the verified PNGs.' }
if ($CampRegions -and !$CheckCampMemory) { throw '-CampRegions requires -CheckCampMemory.' }
if ($NaturalHeapWindow -and (!$CheckCampMemory -or !$GameCamera -or $StockEnemyLifetimes)) { throw '-NaturalHeapWindow requires the single-client camp comparison with the game camera and current enemy lifetimes.' }
if ($LifetimeColdRestart -and (!$CheckUnitLifetimes -or $EnemyLifeCombat -or $EnemyAppearance -or $PlacedAttackProbe -or $LifetimeListeners -or $LifetimeSubstrates -or $LifetimeTransitions -or $LifetimeCadence -or $StockEnemyLifetimes)) { throw '-LifetimeColdRestart requires a separate single-client -CheckUnitLifetimes room.' }
if ($LifetimeCadence -and (!$CheckUnitLifetimes -or $EnemyLifeCombat -or $EnemyAppearance -or $PlacedAttackProbe -or $LifetimeListeners -or $LifetimeSubstrates -or $LifetimeTransitions -or $StockEnemyLifetimes)) { throw '-LifetimeCadence requires a separate single-client -CheckUnitLifetimes room.' }
if ($LifetimeTransitions -and (!$CheckUnitLifetimes -or $EnemyLifeCombat -or $EnemyAppearance -or $PlacedAttackProbe -or $LifetimeListeners -or $LifetimeSubstrates -or $StockEnemyLifetimes)) { throw '-LifetimeTransitions requires a separate single-client -CheckUnitLifetimes room.' }
if ($LifetimeSubstrates -and (!$CheckUnitLifetimes -or $EnemyLifeCombat -or $EnemyAppearance -or $PlacedAttackProbe -or $LifetimeListeners -or $StockEnemyLifetimes)) { throw '-LifetimeSubstrates requires a separate single-client -CheckUnitLifetimes room.' }
if ($ProfileCalibration -and !$LifetimeColdRestart) { throw '-ProfileCalibration requires the isolated -LifetimeColdRestart benchmark.' }
if ($LifetimeListeners -and (!$CheckUnitLifetimes -or $EnemyLifeCombat)) { throw '-LifetimeListeners requires -CheckUnitLifetimes and its own single-client run.' }
if ($PlacedAttackProbe -and (!$CheckUnitLifetimes -or $EnemyAppearance -or $EnemyLifeCombat -or $LifetimeListeners)) { throw '-PlacedAttackProbe requires a separate -CheckUnitLifetimes single-client room.' }
if ($EnemyAppearance -and (!$CheckUnitLifetimes -or $EnemyLifeCombat -or $PSBoundParameters.ContainsKey('LifetimeListeners'))) { throw '-EnemyAppearance requires -CheckUnitLifetimes and its own single-client run.' }
if ($EnemyLifeCombat -and !$CheckUnitLifetimes) { throw '-EnemyLifeCombat requires -CheckUnitLifetimes.' }
if ($StockEnemyLifetimes -and !($CheckNaturalParty -or $CheckCampMemory)) {
    throw '-StockEnemyLifetimes is available only for the natural-party or ten-camp comparison.'
}
if ($CheckCampMemory -or $CheckUnitLifetimes -or $CheckMoveMemory) {
    $singleMemoryMode = if ($CheckCampMemory) { 'CheckCampMemory' } elseif ($CheckUnitLifetimes) { 'CheckUnitLifetimes' } else { 'CheckMoveMemory' }
    if ($playerCount -ne 1 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @($singleMemoryMode,'ChoiceFreezeBatch','Solo','Players','GameCamera','GameDir','EnemyLifeCombat','StockEnemyLifetimes','LifetimeListeners','LifetimeSubstrates','LifetimeTransitions','LifetimeCadence','LifetimeColdRestart','CampRegions','NaturalHeapWindow','EnemyAppearance','PlacedAttackProbe','ProfileCalibration') }).Count) {
        throw "Use -$singleMemoryMode -Solo -GameCamera in its own process."
    }
    $CheckAccount = $true
} elseif ($CheckResourceMemory) {
    if ($playerCount -ne 1 -or ($CheckSoloExit -and !$Capture) -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckResourceMemory','UnitModelProbe','VisionHeapProbe','HeapCommitStacks','TraceSoloHeap','CompressSoloHeap','ShardLabelProbe','UnitPoolProbe','ScreenshotMemory','CheckSoloExit','Solo','Players','Capture','GameCamera','GameDir') }).Count) {
        throw 'Use -CheckResourceMemory -Solo with the game camera. Add -CheckSoloExit -Capture to retest exit in a fresh client afterwards.'
    }
    $CheckAccount = $true
} elseif ($CheckSoloExit) {
    if ($playerCount -ne 1 -or !$Capture -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckSoloExit','Solo','Players','Capture','GameCamera','GameDir') }).Count) {
        throw 'Use -CheckSoloExit -Solo -GameCamera -Capture for the isolated single-client exit check.'
    }
    $CheckAccount = $true
} elseif ($CheckFaultRecovery) {
    if ($playerCount -ne 2 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckFaultRecovery','PeerLoss','PeerScenario','PeerRejoinWriter','Players','Capture','GameCamera','GameDir') }).Count) {
        throw 'Use -CheckFaultRecovery with two local clients and the game camera.'
    }
    $CheckAccount = $true
} elseif ($CheckRestartTen -or $CheckSoak30) {
    $loopMode = if ($CheckSoak30) { 'CheckSoak30' } else { 'CheckRestartTen' }
    if ($playerCount -ne 1 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @($loopMode,'Solo','Players','Capture','GameCamera','GameDir','MemoryAttribution','FullExpeditions','LegacyEnemyModels','LegacyShardLabels','ComparisonSeed') }).Count) {
        throw "Use -$loopMode with one expedition client and the game camera."
    }
    $CheckAccount = $true
} elseif ($CheckAccount -and ($playerCount -ne 1 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckAccount','AccountEdges','Solo','Players','Capture','GameCamera','GameDir') }).Count)) { throw 'Use -CheckAccount with one client. The second expedition starts in a fresh process.' }
if ($CheckImprint -and @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckImprint','Solo','Players','Capture','GameCamera','GameDir') }).Count) {
    throw 'Use -CheckImprint with one to four local clients and the game camera.'
}
if ($BossEdges -and (!$CheckBoss -or $playerCount -ne 1)) { throw '-BossEdges requires -CheckBoss with one client.' }
if ($CheckBoss -and ($playerCount -notin @(1,2,4) -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckBoss','BossEdges','Solo','Players','Capture','GameCamera','GameDir','TracePlayerText') }).Count)) { throw 'Use -CheckBoss with one, two or four clients.' }
if ($CheckExpedition -and ($playerCount -notin @(1,4) -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckExpedition','PaceProfile','Solo','Players','Capture','GameCamera','GameDir') }).Count)) { throw 'Use -CheckExpedition with one or four clients.' }
if ($CheckElements -and @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckElements','Solo','Players','Capture','GameCamera','GameDir') }).Count) {
    throw 'Use -CheckElements with one to four local clients and the game camera.'
}
if ($CheckBuild -and @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckBuild','Solo','Players','Capture','GameCamera','GameDir') }).Count) {
    throw 'Use -CheckBuild with one to four local clients and the game camera.'
}
if ($CheckSeal -and ($playerCount -ne 1 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckSeal','Solo','Players','Capture','GameCamera','GameDir') }).Count)) {
    throw 'Use -CheckSeal with one player and the game camera. Add -Capture for native event screenshots.'
}
if ($CheckRound -and ($playerCount -gt 2 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckRound','Solo','Players','Capture','GameCamera','GameDir') }).Count)) {
    throw 'Use -CheckRound with one or two players and the game camera. Add -Capture for the native UI.'
}
if (($CheckCapacityMigration -or $CheckReceiptArchive) -and !(Test-Path -LiteralPath (Join-Path $PSScriptRoot '.mifa-capacity-fixture.json') -PathType Leaf)) {
    throw 'Capacity recovery requires an isolated project prepared by prepare_capacity_project.py.'
}
if (@($CheckRelicRightsSave,$CheckCapacityMigration,$CheckReceiptArchive | Where-Object { $_ }).Count -gt 1) { throw 'Choose one account archive check per run.' }
if ($CheckRelicRightsSave -or $CheckCapacityMigration -or $CheckReceiptArchive) { $CheckSave = $true }
if ($CheckSave -and ($playerCount -ne 1 -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckSave','CheckRelicRightsSave','CheckCapacityMigration','CheckReceiptArchive','Solo','Players','GameCamera','GameDir') }).Count)) {
    throw 'Use -CheckSave with one player. It opens a writer and then a fresh reader.'
}
if ($CloseAfterTraining -and !$Training) { throw '-CloseAfterTraining requires -Training.' }
if ($DeveloperCamera -and $GameCamera) { throw 'Choose one camera mode.' }
$useDeveloperCamera = $DeveloperCamera -or (!$GameCamera -and !$CheckField -and !$CheckWalls -and !$WasdTest -and !$CheckCombat -and !$CheckSpitter -and !$CheckGrowth -and !$CheckChoices -and !$CheckCoop -and !$CheckRescue -and !$CheckSave -and !$CheckRound -and !$CheckSeal -and !$CheckImprint -and !$CheckBuild -and !$CheckElements -and !$spellPair -and !$CheckBoss -and !$CheckExpedition -and !$CheckDirections -and !$Training)
if ($CheckOrdinaryEntry -or $CheckAccount -or $CheckArt -or $CheckPerformance -or $CheckNaturalParty -or $CheckMobLoad -or $CheckCameraPair -or $CheckIdentityPair -or $CheckInputPair) { $useDeveloperCamera=$false }
if ($CheckRescue -and ($OpenEditor -or $playerCount -ne 1 -or $CheckField -or $CheckWalls -or $CheckCombat -or $CheckSpitter -or $CheckGrowth -or $CheckChoices -or $CheckCoop -or $CheckDirections -or $WasdTest -or $Training -or $DeveloperCamera)) {
    throw 'Use -CheckRescue with one player and the game camera.'
}
if ($CheckCoop -and ($OpenEditor -or $playerCount -ne 1 -or $CheckField -or $CheckWalls -or $CheckCombat -or $CheckSpitter -or $CheckGrowth -or $CheckChoices -or $CheckDirections -or $WasdTest -or $Training -or $DeveloperCamera)) {
    throw 'Use -CheckCoop with one player and the game camera.'
}
if ($ClickCard -and !$CheckChoices) { throw '-ClickCard requires -CheckChoices.' }
if ($CheckChoices -and ($OpenEditor -or $playerCount -ne 1 -or $CheckField -or $CheckWalls -or $CheckCombat -or $CheckSpitter -or $CheckGrowth -or $CheckDirections -or $WasdTest -or $Training -or $DeveloperCamera)) {
    throw 'Use -CheckChoices with one player and the game camera.'
}
if ($CheckPickupLayers -and (!$CheckGrowth -or $playerCount -ne 2 -or !$GameCamera -or !$Capture)) { throw '-CheckPickupLayers requires a captured two-seat growth test with the game camera.' }
if ($CheckGrowth -and ($playerCount -notin @(1,2) -or @($PSBoundParameters.Keys | Where-Object { $_ -notin @('CheckGrowth','Solo','Players','Capture','GameCamera','GameDir','CheckPickupLayers') }).Count)) {
    throw 'Use -CheckGrowth with one or two players and the game camera.'
}
if ($CheckSpitter -and ($OpenEditor -or $playerCount -ne 1 -or $CheckField -or $CheckWalls -or $CheckCombat -or $CheckDirections -or $WasdTest -or $Training)) {
    throw 'Use -CheckSpitter with a single player and no other test.'
}
if ($CheckDirections -and ($OpenEditor -or $playerCount -ne 1 -or $CheckField -or $CheckWalls -or $CheckCombat -or $WasdTest -or $Training)) {
    throw 'Use -CheckDirections with a single player and one camera mode.'
}
if ($CheckCombat -and ($OpenEditor -or $playerCount -ne 1 -or $CheckWalls -or $CheckField -or $WasdTest -or $Training)) {
    throw 'Use -CheckCombat with one client and no other test. Add -Capture for the renderer.'
}
if ($Training -and ($OpenEditor -or $CheckWalls -or $CheckField -or $WasdTest)) {
    throw 'Use -Training for the original scripted target drill, optionally with -Players.'
}
if ($WasdTest -and ($OpenEditor -or $playerCount -ne 4)) {
    throw 'Use -WasdTest with -Players 4 to run the four-client keyboard test.'
}
if ($CheckWalls -and ($OpenEditor -or $playerCount -ne 1)) {
    throw 'Use -CheckWalls for a single-player arena check.'
}
if ($CheckField -and ($OpenEditor -or $playerCount -ne 1 -or $CheckWalls -or $WasdTest)) {
    throw 'Use -CheckField with a single client. Add -DeveloperCamera to check free navigation.'
}
if ($InputSeconds -gt 0 -and !$CheckField) { throw '-InputSeconds requires -CheckField.' }
if ($ProfileDistance -and (!$CheckField -or !$DeveloperCamera)) { throw '-ProfileDistance requires -DeveloperCamera -CheckField.' }
$bin = Join-Path $GameDir 'Engine\Binaries\Win64'
$exe = Join-Path $bin 'Game_x64h.exe'
$header = Join-Path $PSScriptRoot 'header.project'
if (!(Test-Path -LiteralPath $exe) -or !(Test-Path -LiteralPath $header)) {
    throw 'Y3 engine or header.project was not found.'
}
$assetDir = Join-Path $PSScriptRoot 'playtest_assets'
if ($CheckRestartTen -and !(Test-Path -LiteralPath (Join-Path $PSScriptRoot '.mifa-clean-playtest.json'))) {
    $python = Find-MifaPython $PSScriptRoot
    if (!$python) { throw 'The isolated restart check requires the bundled Python or a local Python runtime.' }
    $pythonPrefix = $python.Args
    $restartArgs = @('-B','-X','utf8',(Join-Path $assetDir 'run_clean_restart.py'),'--shell',(Get-Process -Id $PID).Path,'--game-dir',$GameDir)
    if ($Capture) { $restartArgs += '--capture' }
    if ($GameCamera) { $restartArgs += '--game-camera' }
    & $python.File @pythonPrefix @restartArgs
    if ($LASTEXITCODE -ne 0) { throw "Isolated ten-restart check failed (exit $LASTEXITCODE)." }
    return
}
& (Join-Path $assetDir 'initialize_resources.ps1') -GameDir $GameDir
$mapDir = Join-Path $PSScriptRoot 'maps\EntryMap'
$packed = @(Get-ChildItem -LiteralPath $mapDir -File -Filter '*.gmp')
if ($packed.Count -ne 1) { throw 'Expected one EntryMap .gmp file.' }
if ($OpenEditor) {
    $path64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($header.Replace('\', '/')))
    $options = "type@editor,subtype@author,release@true,project_path@$path64,lua_dummy@sp ce"
} else {
    $runId = [guid]::NewGuid().ToString('N')
    $subtype = if ($playerCount -eq 1) {
        'subtype@editor_game'
    } else {
        $roleIds = (1..$playerCount) -join '#'
        "subtype@editor_multi_game,role_ids@$roleIds"
    }
    $options = "type@editor_game,$subtype,editor_map_path@$PSScriptRoot,level_id@$($packed[0].BaseName),release@true,lua_mifa_run@$runId,lua_dummy@sp ce"
    if ($WasdTest) {
        $options += ',lua_mifa_wasd@injected'
    }
    elseif ($CheckWalls -or $Training) {
        $options += ',lua_mifa_mode@scripted'
    }
    else { $options += ',lua_mifa_mode@manual' }
    if ($CheckWalls) { $options += ',lua_mifa_walls@yes' }
    if ($CheckOrdinaryEntry) {
        $options += ',lua_mifa_entry_receipt@yes'
        New-Item -ItemType Directory -Force -Path (Join-Path $mapDir "script\.log\$runId") | Out-Null
    }
    if ($CheckField) { $options += ',lua_mifa_field@yes' }
    if ($CheckCameraWindow) { $options += ',lua_mifa_camera_window@yes' }
    if ($CheckLocalSettings) { $options += ',lua_mifa_local_settings@yes' }
    if ($TracePlayerText) { $options += ',lua_mifa_text_audit@yes' }
    if ($CheckCombat) { $options += ',lua_mifa_combat@yes' }
    if ($CheckSpitter) { $options += ',lua_mifa_spitter@yes' }
    if ($CheckPickupLayers) { $options += ',lua_mifa_pickup_layers@yes' }
    if ($CheckGrowth) {
        if ($playerCount -eq 2) { $options += ',lua_mifa_round@yes,lua_mifa_round_peer@yes,lua_mifa_growth@pair' }
        else { $options += ',lua_mifa_growth@yes' }
    }
    if ($CheckChoices) { $options += ',lua_mifa_choices@yes' }
    if ($CheckCommonUpgrades) {
        $options += ",lua_mifa_common_upgrades@yes,lua_mifa_pace@$playerCount,lua_mifa_pace_profile@tuned"
        if ($CheckReroll) { $options += ',lua_mifa_reroll@yes' }
        if ($CheckBanish) { $options += ',lua_mifa_card_action@banish' }
        if ($CheckPin) { $options += ',lua_mifa_card_action@pin' }
        if ($chestSuites.Count) { $options += ",lua_mifa_chest_check@$($chestSuites[0])" }
        New-Item -ItemType Directory -Force -Path (Join-Path $mapDir "script\.log\$runId") | Out-Null
    }
    if ($CheckCoop) { $options += ',lua_mifa_coop@yes' }
    if ($CheckRescue) { $options += ',lua_mifa_rescue@yes' }
    if ($CheckSeal) { $options += ',lua_mifa_seal@yes' }
    if ($CheckImprint) { $options += ",lua_mifa_imprint@$playerCount" }
    if ($CheckBoss) { $options += ",lua_mifa_boss@$playerCount" }
    if ($CheckArt) { $options += ",lua_mifa_boss@$playerCount,lua_mifa_art@yes" }
    if ($FullArtDensity) { $options += ',lua_mifa_art_full_density@yes' }
    if ($TrackingWarning) { $options += ',lua_mifa_tracking_warning@yes' }
    if ($ThirdStageWarning) { $options += ',lua_mifa_stage3_warning@yes' }
    if ($RescueBossWarning) { $options += ',lua_mifa_rescue_odd@yes' }
    if ($PartyChoiceCards) { $options += ',lua_mifa_party_choice_cards@yes' }
    if ($CheckPerformance) { $options += ',lua_mifa_perf@yes' }
    if ($CheckNaturalParty) { $options += ',lua_mifa_boss@4,lua_mifa_natural_party@yes' }
    if ($PartySoak30) { $options += ',lua_mifa_party_soak@yes' }
    if ($PartyCampCollection) { $options += ',lua_mifa_camp_collection@yes' }
    if ($PartyWarmSources) { $options += ',lua_mifa_party_warm_sources@yes' }
    if ($ProbeGhostOutline) { $options += ',lua_mifa_ghost_outline_probe@yes' }
    if ($TracePickupEffects) { $options += ',lua_mifa_pickup_fx_audit@yes' }
    if ($TestProfileMaintenance) { $options += ",lua_mifa_meta@storagecare,lua_mifa_storage_care@$TestProfileMaintenance" }
    if ($LegacyChoicePanels) { $options += ',lua_mifa_legacy_choice@yes' }
    if ($ChoiceVisibilityProbe) { $options += ',lua_mifa_choice_visibility@yes' }
    if ($TraceChoiceGraphics) { $options += ',lua_mifa_choice_graphics@yes' }
    if ($ChoiceAudioTiming -or $ChoiceAudioExposure) { $options += ',lua_mifa_choice_audio@yes' }
    if ($ChoiceAudioExposure) { $options += ',lua_mifa_choice_audio_exposure@yes' }
    if ($ChoiceFreezeBatch) { $options += ',lua_mifa_freeze_batch@yes' }
    if ($ChoiceStopTiming) { $options += ',lua_mifa_choice_stop@yes' }
    if ($ChoicePoseTiming) { $options += ',lua_mifa_choice_pose@yes' }
    if ($ChoiceDisplayTiming) { $options += ',lua_mifa_choice_display@yes' }
    if ($TraceChoiceWait) { $options += ',lua_mifa_choice_wait@yes' }
    if ($TraceChoiceStacks) { $options += ',lua_mifa_choice_stacks@yes' }
    if ($IndependentPartyMovement) { $options += ',lua_mifa_independent_movement@yes' }
    if ($overlapPerformance) { $options += ",lua_mifa_boss@$playerCount,lua_mifa_overlap@yes" }
    if ($HordePrecondition) { $options += ",lua_mifa_horde_precondition@$HordePrecondition" }
    if ($HideTestParticles) { $options += ',lua_mifa_hide_test_particles@yes' }
    if ($HideBossWarningHUD) { $options += ',lua_mifa_hide_boss_warning_hud@yes' }
    if ($SkipBossWarningArrow) { $options += ',lua_mifa_skip_boss_warning_arrow@yes' }
    if ($DelayFirstFiveWay) { $options += ',lua_mifa_delay_five_way@yes' }
    if ($DelayFiveWayHUD) { $options += ',lua_mifa_delay_fan_hud@yes' }
    if ($LazyBossWarningHUD) { $options += ',lua_mifa_lazy_boss_warning_hud@yes' }
    if ($CheckMobLoad) { $options += ",lua_mifa_boss@$playerCount,lua_mifa_mobload@$playerCount" }
    if ($CheckCameraPair) { $options += ',lua_mifa_boss@2,lua_mifa_campair@yes' }
    if ($ProbeNativeCards) { $options += ',lua_mifa_native_cards@yes' }
    if ($CheckInputPair) { $options += ',lua_mifa_boss@2,lua_mifa_input_pair@yes' }
    if ($CheckMoveRecovery) { $options += ',lua_mifa_move_recovery@yes' }
    if ($CheckFirstMoveGuide) { $options += ",lua_mifa_first_guide@write,lua_mifa_guide_profile@T$runId" }
    if ($CheckIdentityPair) { $options += ',lua_mifa_boss@2,lua_mifa_identity_pair@yes' }
    if ($PerimeterViews) { $options += ',lua_mifa_perimeter_views@yes' }
    if ($CheckAccount) {
        $accountPhase=if($CheckResourceMemory){'resourceprobe'}elseif($CheckSoloExit){'faultsave'}elseif($CheckFaultRecovery){'dropchoice'}elseif($CheckUnitLifetimes -or $CheckMoveMemory){'resourceprobe'}elseif($CheckSoak30 -or $CheckCampMemory){'soak30'}elseif($CheckRestartTen){'restart10'}elseif($AccountEdges){'edges'}else{'first'}
        if ($CheckFaultRecovery -and $PeerScenario -eq 'seal') { $accountPhase='dropevent' }
        $options += ",lua_mifa_meta@$accountPhase,lua_mifa_meta_profile@T$runId"
        if ($PeerLoss) { $options += ",lua_mifa_peer_loss@$PeerLoss" }
    }
    if ($CheckMoveMemory) { $options += ',lua_mifa_move_memory@yes' }
    if ($CheckUnitLifetimes) { $options += ',lua_mifa_unit_lifetimes@yes' }
    if ($ProfileCalibration) { $options += ',lua_mifa_cold_profile_tail@yes' }
    if ($LifetimeListeners -or $LifetimeSubstrates -or $LifetimeTransitions -or $LifetimeCadence -or $LifetimeColdRestart) { $options += ',lua_mifa_unit_listener_check@yes' }
    if ($LifetimeColdRestart) { $options += ',lua_mifa_lifetime_cold_restart@yes' }
    if ($LifetimeCadence) { $options += ',lua_mifa_lifetime_cadence@yes' }
    if ($LifetimeTransitions) { $options += ',lua_mifa_lifetime_transitions@yes' }
    if ($LifetimeSubstrates) { $options += ',lua_mifa_lifetime_substrates@yes' }
    if ($PlacedAttackProbe) { $options += ",lua_mifa_placed_attack@$PlacedAttackProbe" }
    if ($EnemyAppearance) { $options += ',lua_mifa_unit_appearance_check@yes' }
    if ($EnemyLifeCombat) { $options += ',lua_mifa_enemy_life_combat@yes' }
    if ($StockEnemyLifetimes) { $options += ',lua_mifa_stock_enemy_lives@yes' }
    if ($CheckCampMemory) {
        $options += ',lua_mifa_camp_memory@yes,lua_mifa_comparison_seed@150628'
    }
    if ($NaturalHeapWindow) { $options += ',lua_mifa_natural_heap_window@yes' }
    if ($BossEdges) { $options += ',lua_mifa_boss_edges@yes' }
    if ($MemoryAttribution -or $CheckResourceMemory) { $options += ',lua_mifa_memory_diag@yes' }
    if ($UnitModelProbe) { $options += ',lua_mifa_unit_model_probe@yes' }
    if ($VisionHeapProbe) { $options += ',lua_mifa_vision_heap_probe@yes' }
    if ($LegacyEnemyModels) { $options += ',lua_mifa_legacy_enemy_models@yes' }
    if ($LegacyShardLabels) { $options += ',lua_mifa_legacy_shard_labels@yes' }
    if ($PSBoundParameters.ContainsKey('ComparisonSeed')) { $options += ",lua_mifa_comparison_seed@$ComparisonSeed" }
    if ($ShardLabelProbe) { $options += ',lua_mifa_shard_label_probe@yes' }
    if ($UnitPoolProbe) { $options += ',lua_mifa_unit_pool_probe@yes' }
    if ($ScreenshotMemory) { $options += ',lua_mifa_screenshot_mem@yes' }
    if ($FullExpeditions) { $options += ',lua_mifa_full_expeditions@yes' }
    if ($CheckSoloExit -and !$CheckResourceMemory) { $options += ',lua_mifa_exit_probe@yes' }
    if ($CheckExpedition) { $options += ",lua_mifa_pace@$playerCount,lua_mifa_pace_profile@$PaceProfile" }
    if ($CheckCardinal) { $options += ',lua_mifa_cardinal@2' }
    if ($CheckSlotGates) { $options += ',lua_mifa_pace@2,lua_mifa_pace_profile@tuned,lua_mifa_slotgates@yes' }
    if ($CheckDuoRoles) {
        $options += ',lua_mifa_pace@2,lua_mifa_pace_profile@tuned,lua_mifa_duo_roles@yes,lua_mifa_expanded_spells@yes'
        if ($AutoWindowInput) { $options += ',lua_mifa_role_mouse@yes' }
    }
    if ($shortSpell) { $options += ",lua_mifa_pace@2,lua_mifa_pace_profile@tuned,lua_mifa_$shortSpell@yes" }
    if ($ExpandedSpells -or $shortSpell) { $options += ',lua_mifa_expanded_spells@yes' }
    if ($CheckElements) { $options += ",lua_mifa_elements@$playerCount" }
    if ($CheckBuild) { $options += ",lua_mifa_build@$playerCount" }
    if ($CheckRound) {
        $options += ',lua_mifa_round@yes'
        if ($playerCount -eq 2) { $options += ',lua_mifa_round_peer@yes' }
    }
    if ($ClickCard) { $options += ',lua_mifa_clickcard@yes' }
    if ($CheckDirections) { $options += ',lua_mifa_directions@yes' }
    if ($Training) { $options += ',lua_mifa_training@yes' }
    if ($InputSeconds -gt 0) { $options += ",lua_mifa_input_window@$InputSeconds" }
    if ($ProfileDistance) { $options += ',lua_mifa_profile@yes' }
    if ($useDeveloperCamera) { $options += ',lua_mifa_camera@developer' }
    if ($WasdTest -or $CheckWalls -or $CheckField -or $CheckCombat -or $CheckSpitter -or $CheckGrowth -or $CheckChoices -or $CheckCoop -or $CheckRescue -or $CheckSave -or $CheckRound -or $CheckSeal -or $CheckImprint -or $CheckBuild -or $CheckElements -or $spellPair -or $CheckBoss -or $CheckExpedition -or $CheckDirections -or $Training) {
        New-Item -ItemType Directory -Force -Path (Join-Path $mapDir "script\.log\$runId") | Out-Null
    }
    if ($Capture) {
        New-Item -ItemType Directory -Force -Path (Join-Path $GameDir 'LocalData\MifaArenaCaptures') | Out-Null
        $options += ',lua_mifa_capture@yes'
    }
    Write-Output "Test run: $runId"
}
$arguments = @('--dx11', '--start=Python', ('"--python-args=' + $options + '"'), '--plugin-config=Plugins-PyQt')
if ($OpenEditor) { $arguments += '--console' }
New-Item -ItemType Directory -Force -Path (Join-Path $mapDir 'script\.log') | Out-Null
$suite = if ($CheckWalls) { 'walls' }
    elseif ($CheckOrdinaryEntry) { 'ordinaryentry' }
    elseif ($TestProfileMaintenance) { 'storagecare' }
    elseif ($CheckRound -and $playerCount -eq 2) { 'roundpeer' }
    elseif ($CheckRound) { 'round' }
    elseif ($CheckReceiptArchive) { 'receiptarchive' }
    elseif ($CheckCapacityMigration) { 'capacityarchive' }
    elseif ($CheckRelicRightsSave) { 'rightsarchive' }
    elseif ($CheckSave) { 'save' }
    elseif ($CheckSeal) { 'seal' }
    elseif ($CheckImprint) { 'imprint' }
    elseif ($CheckCardinal) { 'cardinal' }
    elseif ($CheckDuoRoles) { 'duoroles' }
    elseif ($CheckSlotGates) { 'slotgates' }
    elseif ($CheckReroll) { 'reroll' }
    elseif ($CheckBanish) { 'banish' }
    elseif ($CheckPin) { 'pin' }
    elseif ($chestSuites.Count) { $chestSuites[0] }
    elseif ($CheckCommonUpgrades -and $playerCount -gt 1) { 'commonparty' }
    elseif ($CheckCommonUpgrades) { 'commonupgrades' }
    elseif ($shortSpell) { $shortSpell }
    elseif ($CheckElements) { 'elements' }
    elseif ($CheckExpedition) { 'pace' }
    elseif ($overlapPerformance) { 'overlap' }
    elseif ($ChoiceVisibilityProbe) { 'choiceprobe' }
    elseif ($CheckNaturalParty) { 'naturalparty' }
    elseif ($CheckArt) { 'art' }
    elseif ($CheckMobLoad) { 'mobload' }
    elseif ($CheckCameraPair) { 'campair' }
    elseif ($CheckFirstMoveGuide) { 'guidewrite' }
    elseif ($CheckInputPair) { 'inpair' }
    elseif ($CheckIdentityPair) { 'idpair' }
    elseif ($CheckBoss) { 'boss' }
    elseif ($CheckRestartTen) { 'restart10' }
    elseif ($CheckCampMemory) { 'campmemory' }
    elseif ($EnemyLifeCombat) { 'enemylife' }
    elseif ($CheckUnitLifetimes) { 'lifetimes' }
    elseif ($CheckMoveMemory) { 'movememory' }
    elseif ($CheckSoak30) { 'soak30' }
    elseif ($PeerLoss -in @('lateack','lateackretry')) { 'lateack' }
    elseif ($CheckFaultRecovery -and $PeerScenario -eq 'seal') { 'dropevent' }
    elseif ($CheckFaultRecovery) { 'dropchoice' }
    elseif ($CheckResourceMemory) { 'resourceprobe' }
    elseif ($CheckSoloExit) { 'faultsave' }
    elseif ($AccountEdges) { 'accountedges' }
    elseif ($CheckAccount) { 'account' }
    elseif ($CheckBuild) { 'build' }
    elseif ($CheckRescue) { 'rescue' }
    elseif ($CheckCoop) { 'coop' }
    elseif ($CheckLocalSettings) { 'localsettings' }
    elseif ($CheckCameraWindow) { 'camwindow' }
    elseif ($CheckField) { 'field' }
    elseif ($CheckChoices -and $PSBoundParameters.ContainsKey('ComparisonSeed')) { 'choicereplay' }
    elseif ($CheckChoices) { 'choices' }
    elseif ($CheckGrowth -and $playerCount -eq 2) { 'shardpair' }
    elseif ($CheckGrowth) { 'growth' }
    elseif ($CheckSpitter) { 'spitter' }
    elseif ($CheckDirections) { 'directions' }
    elseif ($CheckCombat) { 'combat' }
    elseif ($WasdTest) { 'wasd' }
    elseif ($CloseAfterTraining) { 'training' }
if ($suite -and !$OpenEditor) {
    $manageSupervisor = $NaturalHeapWindow -or $AutoWindowInput -or $ChoiceFreezeBatch -or $PlacedAttackProbe -or $EnemyAppearance -or $CheckMoveMemory -or $spellPair -or $CheckSoak30 -or $CheckFaultRecovery -or $CheckSoloExit -or $CheckResourceMemory -or $overlapPerformance -or $CheckNaturalParty
    if ($TestProfileMaintenance -or $CheckOrdinaryEntry -or $CheckReroll -or $CheckBanish -or $CheckPin -or $chestSuites.Count) { $manageSupervisor=$true }
    if ($manageSupervisor) {
        $bundledPython = Join-Path (Split-Path -Parent $PSScriptRoot) 'tools\python\python.exe'
        if (!(Test-Path -LiteralPath $bundledPython -PathType Leaf)) { throw "This playtest requires the bundled Python: $bundledPython" }
    } else {
        $python = Find-MifaPython $PSScriptRoot
        if (!$python) { throw 'Automated playtests need the bundled Python runtime or Windows Python 3.8+ (python.exe or py -3). Editor and ordinary play can run without Python.' }
    }
    if ($CheckAccount -or $CheckArt -or $CheckPerformance -or $CheckNaturalParty -or $CheckMobLoad -or $CheckCameraPair -or $CheckIdentityPair -or $CheckInputPair) { New-Item -ItemType Directory -Force -Path (Join-Path $mapDir "script\.log\$runId") | Out-Null }
    $supervisorArgs = @('-B', (Join-Path $assetDir 'run_check.py'), '--exe', $exe,
        '--log-dir', (Join-Path $mapDir "script\.log\$runId"), '--suite', $suite, '--players', "$playerCount")
    if ($Capture) { $supervisorArgs += @('--capture-dir', (Join-Path $GameDir 'LocalData\MifaArenaCaptures')) }
    if ($CheckPerformance -or $CheckNaturalParty -or $CheckSoak30 -or $CheckResourceMemory -or $CheckCampMemory -or $CheckUnitLifetimes -or $CheckMoveMemory) { $supervisorArgs += '--performance' }
    if ($TraceSeatPresent) { $supervisorArgs += '--trace-seat-present' }
    if ($TraceChoiceLevel17) { $supervisorArgs += '--trace-choice-level17' }
    if ($TraceAllPartyMenus) { $supervisorArgs += '--trace-all-party-menus' }
    if ($PartySoak30) { $supervisorArgs += '--party-soak' }
    if ($PartyBossHeap) { $supervisorArgs += '--party-boss-heap' }
    if ($TestProfileMaintenance) { $supervisorArgs += @('--storage-plan',$ProfileMaintenancePlan) }
    if ($CampRegions) { $supervisorArgs += '--camp-regions' }
    if ($TraceSoloHeap) { $supervisorArgs += '--trace-solo-heap' }
    if ($CompressSoloHeap) { $supervisorArgs += '--compress-solo-heap' }
    if ($HeapCommitStacks) { $supervisorArgs += '--heap-commit-stacks' }
    if ($NaturalHeapWindow) { $supervisorArgs += '--natural-heap-window' }
    if ($ExposeSeatWindows) { $supervisorArgs += '--expose-seat-windows' }
    if ($MemoryAttribution -or $CheckResourceMemory) { $supervisorArgs += '--memory-attribution' }
    if ($FullExpeditions) { $supervisorArgs += '--full-expeditions' }
    if ($CheckSoloExit) {
        if ($CheckResourceMemory) { $supervisorArgs += '--follow-solo-exit' }
        else { $supervisorArgs += '--inspect-solo-exit' }
    }
    if ($useDeveloperCamera) { $supervisorArgs += '--developer' }
    if ($ProfileDistance) { $supervisorArgs += '--profile' }
    if ($ClickCard) { $supervisorArgs += '--click-card' }
    if ($AutoWindowInput) { $supervisorArgs += '--auto-window-input' }
    if ($PeerLoss) { $supervisorArgs += @('--peer-loss',$PeerLoss) }
    if ($PeerRejoinWriter) { $supervisorArgs += @('--peer-rejoin-writer',$PeerRejoinWriter) }
    if ($PeerScenario) { $supervisorArgs += '--single-peer-scenario' }
    # The supervisor passes each option as one argument and retains ownership until every test client exits.
    $supervisorArgs += @('--', '--dx11', '--start=Python', "--python-args=$options", '--plugin-config=Plugins-PyQt')
    if ($manageSupervisor) {
        $logName = if ($AutoWindowInput) { 'window-input-supervisor.log' } else { 'playtest-supervisor.log' }
        if ($TestProfileMaintenance) { New-Item -ItemType Directory -Force -Path (Join-Path $mapDir "script\.log\$runId") | Out-Null }
        $lockName = if ($AutoWindowInput) { 'window-input-owner.lock' } else { 'playtest-owner.lock' }
        $supervisorLog = Join-Path $mapDir "script\.log\$runId\$logName"
        Write-Output "Playtest supervisor log: $supervisorLog"
        $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
        try {
            $requesterSid = $identity.User.Value
            $principal = [Security.Principal.WindowsPrincipal]::new($identity)
            $elevated = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
        } finally { $identity.Dispose() }
        # ShellExecute takes a command line. Quote arguments using Windows CRT
        # rules, including backslashes before a quote or a closing delimiter.
        $quotedArgs = foreach ($argValue in (@('-I') + $supervisorArgs)) {
            '"' + ($argValue -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
        }
        $launch = [Diagnostics.ProcessStartInfo]::new()
        $launch.FileName = $bundledPython
        $launch.Arguments = $quotedArgs -join ' '
        $launch.WorkingDirectory = $PSScriptRoot
        $launch.UseShellExecute = !$elevated
        $launch.CreateNoWindow = $true
        if (!$elevated) {
            # A UAC credential prompt may select a different account. Preserve
            # the requester's access to diagnostics created under this run only.
            $runDirectory = Get-Item -LiteralPath (Split-Path -Parent $supervisorLog)
            if ($runDirectory.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Unexpected reparse point at $runDirectory" }
            $aclTool = Join-Path ([Environment]::SystemDirectory) 'icacls.exe'
            & $aclTool $runDirectory.FullName /grant ("*{0}:(OI)(CI)RX" -f $requesterSid) | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "Could not grant the requesting user read access on $runDirectory." }
            Write-Output "Confirm the Windows prompt for this Y3 playtest ($suite, run $runId)."
            $launch.Verb = 'runas'
            $launch.WindowStyle = 'Hidden'
        }
        # The driver checks byte zero before sending input. Windows releases
        # the outer launcher's lock even if this PowerShell process is killed.
        $ownerPath = Join-Path $mapDir "script\.log\$runId\$lockName"
        $owner = [IO.File]::Open($ownerPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::ReadWrite, [IO.FileShare]::ReadWrite)
        try {
            $owner.WriteByte(1)
            $owner.Flush()
            $owner.Lock(0,1)
            try {
                $supervisor = [Diagnostics.Process]::Start($launch)
            } catch {
                $cause = $_.Exception
                while ($cause) {
                    if ($cause -is [ComponentModel.Win32Exception] -and $cause.NativeErrorCode -eq 1223) {
                        Write-Error "Windows consent was cancelled. No Y3 client started for run $runId." -ErrorAction Continue
                        exit 1223
                    }
                    $cause = $cause.InnerException
                }
                throw "Could not start the Y3 supervisor for run $runId. $($_.Exception.Message)"
            }
            try {
                # Return to PowerShell between waits so Ctrl+C can unwind finally.
                while (!$supervisor.WaitForExit(250)) { }
                $supervisorExit = $supervisor.ExitCode
            } finally { $supervisor.Dispose() }
        } finally { $owner.Dispose() }
        if ($null -eq $supervisorExit) { throw "Could not read the supervisor exit code. Check $supervisorLog" }
        if ($supervisorExit -ne 0) {
            if (Test-Path -LiteralPath $supervisorLog) { Get-Content -Encoding UTF8 -Tail 40 -LiteralPath $supervisorLog }
            Write-Error "Y3 playtest failed (run $runId, exit $supervisorExit)." -ErrorAction Continue
            exit $supervisorExit
        }
        Write-Output "Y3 supervised playtest finished (run $runId)."
        return
    }
    $pythonPrefix = $python.Args
    & $python.File @pythonPrefix @supervisorArgs
    if ($LASTEXITCODE -ne 0) { throw "Automated playtest did not finish successfully (run $runId)." }
    return
}
$started = [DateTimeOffset]::UtcNow
if ($Training -and !$OpenEditor) {
    # Interactive training has no supervisor. Keep a ticket for each original
    # seat only until that seat starts, or the startup deadline expires.
    $ticket = [guid]::NewGuid().ToString('N')
    $deadline = [DateTimeOffset]::UtcNow.AddMinutes(3)
    $body = "MIFA_EDITOR_V1`n$($deadline.ToUnixTimeSeconds())`nlua_mifa_run=$runId`nlua_mifa_mode=scripted`nlua_mifa_training=yes`n"
    $files = @()
    try {
        foreach ($seat in 1..$playerCount) {
            $path = Join-Path $mapDir "script\.log\$runId\editor-access-$ticket-p$seat.txt"
            $stream = [IO.File]::Open($path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
            $files += $path
            try {
                $bytes = [Text.Encoding]::ASCII.GetBytes($body)
                $stream.Write($bytes, 0, $bytes.Length)
            } finally { $stream.Dispose() }
        }
        $arguments[2] = '"--python-args=' + $options + ',lua_mifa_access@' + $ticket + '"'
        Start-Process -FilePath $exe -WorkingDirectory $bin -ArgumentList $arguments -PassThru | Select-Object Id,ProcessName,StartTime
        while (@($files | Where-Object { $entry = Get-Item -LiteralPath $_ -ErrorAction SilentlyContinue; $entry -and $entry.Length -gt 0 }).Count) {
            if ([DateTimeOffset]::UtcNow -gt $deadline) { throw 'Interactive training did not start on every requested seat.' }
            Start-Sleep -Milliseconds 250
        }
    } finally {
        foreach ($path in $files) { [IO.File]::Delete($path) }
    }
    return
}
Start-Process -FilePath $exe -WorkingDirectory $bin -ArgumentList $arguments -PassThru | Select-Object Id,ProcessName,StartTime
if ($WaitForEditor) { Wait-MifaEditor $mapDir $started }

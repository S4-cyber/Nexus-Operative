param(
    [Parameter(Mandatory=$true)][string]$Installer,
    [Parameter(Mandatory=$true)][string]$StandaloneExecutable,
    [Parameter(Mandatory=$true)][string]$Version,
    [Parameter(Mandatory=$true)][string]$EvidenceDirectory,
    [Parameter(Mandatory=$true)][string]$UpgradeSource,
    [Parameter(Mandatory=$true)][string]$UpgradeCommit,
    [Parameter(Mandatory=$true)][string]$SourceCommit,
    [Parameter(Mandatory=$true)][string]$PriorInstaller,
    [Parameter(Mandatory=$true)][string]$PriorVersion,
    [Parameter(Mandatory=$true)][string]$PriorSourceCommit
)
$ErrorActionPreference = 'Stop'
$installDir = Join-Path $env:RUNNER_TEMP 'nexus-install-smoke'
$dataDir = Join-Path $env:RUNNER_TEMP 'nexus-install-smoke-data'
New-Item -ItemType Directory -Force $EvidenceDirectory, $dataDir | Out-Null
$phaseEvidence = Join-Path $EvidenceDirectory 'installer-phases.jsonl'
$resultEvidence = Join-Path $EvidenceDirectory 'installer-result.json'
$python = (Get-Command python -ErrorAction Stop).Source
if ($Version -cnotmatch '^0\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$') { throw 'Invalid development version binding' }
if ($SourceCommit -cnotmatch '^[0-9a-f]{40}$') { throw 'Invalid source commit binding' }
if ($PriorVersion -cnotmatch '^0\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$' -or
    [version]$PriorVersion -ge [version]$Version) { throw 'Invalid prior version binding' }
if ($PriorSourceCommit -cnotmatch '^[0-9a-f]{40}$' -or $PriorSourceCommit -ceq $SourceCommit) { throw 'Invalid prior source binding' }
if (!(Test-Path -LiteralPath $StandaloneExecutable -PathType Leaf)) { throw 'Standalone executable missing' }
if (!(Test-Path -LiteralPath $PriorInstaller -PathType Leaf)) { throw 'Prior installer missing' }
if (Test-Path $phaseEvidence) { throw 'Installer phase evidence already exists' }
if (Test-Path $resultEvidence) { throw 'Installer result evidence already exists' }
$installerSha256 = (Get-FileHash $Installer -Algorithm SHA256).Hash.ToLowerInvariant()
$priorInstallerSha256 = (Get-FileHash $PriorInstaller -Algorithm SHA256).Hash.ToLowerInvariant()
if ($priorInstallerSha256 -ceq $installerSha256) { throw 'Prior installer is not distinct' }
$standaloneExecutableSha256 = (Get-FileHash -LiteralPath $StandaloneExecutable -Algorithm SHA256).Hash.ToLowerInvariant()
$phaseSessionId = [Guid]::NewGuid().ToString('D')

function Write-Phase([string]$Label, [string]$Status, [int]$TimeoutSeconds) {
    $record = [ordered]@{
        mode = 'INSTALLER_SMOKE_PHASE'
        label = $Label
        status = $Status
        timeout_seconds = $TimeoutSeconds
        output_drain_timeout_seconds = 10
        timestamp_utc = [DateTime]::UtcNow.ToString('o')
        session_id = $phaseSessionId
        source_commit = $SourceCommit
        version = $Version
        installer_sha256 = $installerSha256
        prior_version = $PriorVersion
        prior_source_commit = $PriorSourceCommit
        prior_installer_sha256 = $priorInstallerSha256
    }
    Add-Content -Path $phaseEvidence -Value ($record | ConvertTo-Json -Compress) -Encoding UTF8
    Write-Host "Nexus installer smoke phase $Status`: $Label"
}

. "$PSScriptRoot/windows_bounded_process.ps1"

$upgradeInstallDir = Join-Path $env:RUNNER_TEMP 'nexus-upgrade-install-smoke'
$upgradeDataDir = Join-Path $env:RUNNER_TEMP 'nexus-upgrade-install-smoke-data'
New-Item -ItemType Directory -Force $upgradeDataDir | Out-Null
$priorInstallLog = Join-Path $EvidenceDirectory 'prior-version-install.log'
Invoke-BoundedProcess $PriorInstaller @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-',"/DIR=$upgradeInstallDir","/LOG=$priorInstallLog") 'prior-version-install' 180
$upgradeExecutable = Join-Path $upgradeInstallDir 'NexusOperative.exe'
if (!(Test-Path -LiteralPath $upgradeExecutable -PathType Leaf)) { throw 'Prior installed executable missing' }
Invoke-BoundedProcess $python @('tools/installed_smoke.py','--exe',$upgradeExecutable,'--data',$upgradeDataDir,'--version',$PriorVersion,'--setup-check','first-run','--output',"$EvidenceDirectory/prior-version-start.json") 'prior-version-start' 120
$upgradeJournal = Join-Path $upgradeDataDir 'order_lifecycle.sqlite3'
$upgradeSettings = Join-Path $upgradeDataDir 'portal_settings.sqlite3'
if (!(Test-Path -LiteralPath $upgradeJournal -PathType Leaf) -or !(Test-Path -LiteralPath $upgradeSettings -PathType Leaf)) { throw 'Prior version did not retain upgrade state' }
$upgradeJournalHash = (Get-FileHash -LiteralPath $upgradeJournal -Algorithm SHA256).Hash
$upgradeSettingsHash = (Get-FileHash -LiteralPath $upgradeSettings -Algorithm SHA256).Hash
$upgradeInstallLog = Join-Path $EvidenceDirectory 'cross-version-upgrade.log'
Invoke-BoundedProcess $Installer @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-',"/DIR=$upgradeInstallDir","/LOG=$upgradeInstallLog") 'cross-version-upgrade' 180
if (!(Test-Path -LiteralPath $upgradeExecutable -PathType Leaf)) { throw 'Upgraded executable missing' }
$upgradedExecutableSha256 = (Get-FileHash -LiteralPath $upgradeExecutable -Algorithm SHA256).Hash.ToLowerInvariant()
if ($upgradedExecutableSha256 -cne $standaloneExecutableSha256) { throw 'Upgraded executable does not match current standalone executable' }
if ((Get-FileHash -LiteralPath $upgradeJournal -Algorithm SHA256).Hash -cne $upgradeJournalHash) { throw 'Upgrade modified prior durable halt data' }
if ((Get-FileHash -LiteralPath $upgradeSettings -Algorithm SHA256).Hash -cne $upgradeSettingsHash) { throw 'Upgrade modified prior saved setup' }
$upgradeSetupBaseline = "$EvidenceDirectory/prior-saved-setup-baseline.json"
$upgradeSetupReview = "$EvidenceDirectory/upgraded-saved-setup-review.json"
Invoke-BoundedProcess $python @('tools/installed_smoke.py','--exe',$upgradeExecutable,'--data',$upgradeDataDir,'--version',$Version,'--expect-halted','--setup-check','saved','--saved-setup-baseline',$upgradeSetupBaseline,'--saved-setup-review',$upgradeSetupReview,'--output',"$EvidenceDirectory/upgraded-start.json") 'upgraded-start' 120
if ((Get-FileHash -LiteralPath $upgradeJournal -Algorithm SHA256).Hash -cne $upgradeJournalHash) { throw 'Upgraded start modified prior durable halt data' }
if (!(Test-Path -LiteralPath $upgradeSetupBaseline -PathType Leaf) -or !(Test-Path -LiteralPath $upgradeSetupReview -PathType Leaf)) { throw 'Upgraded saved setup review evidence missing' }
$upgradeSettingsHashAfterStart = (Get-FileHash -LiteralPath $upgradeSettings -Algorithm SHA256).Hash
$upgradeUninstallLog = Join-Path $EvidenceDirectory 'upgrade-uninstall.log'
Invoke-BoundedProcess "$upgradeInstallDir/unins000.exe" @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',"/LOG=$upgradeUninstallLog") 'upgrade-uninstall' 180
if (Test-Path -LiteralPath $upgradeExecutable) { throw 'Upgrade uninstall left application executable' }
if ((Get-FileHash -LiteralPath $upgradeJournal -Algorithm SHA256).Hash -cne $upgradeJournalHash) { throw 'Upgrade uninstall modified prior durable halt data' }
if ((Get-FileHash -LiteralPath $upgradeSettings -Algorithm SHA256).Hash -cne $upgradeSettingsHashAfterStart) { throw 'Upgrade uninstall modified upgraded saved setup' }

$sentinel = Join-Path $dataDir 'preserve-data.txt'
Set-Content -Path $sentinel -Value 'Nexus installer must preserve user data' -Encoding UTF8
$sentinelHash = (Get-FileHash $sentinel -Algorithm SHA256).Hash
function Install-Nexus([string]$Label) {
    $log = Join-Path $EvidenceDirectory "$Label.log"
    Invoke-BoundedProcess $Installer @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-',"/DIR=$installDir","/LOG=$log") $Label 180
    if (!(Test-Path "$installDir/NexusOperative.exe")) { throw 'Installed executable missing' }
}
Install-Nexus 'install'
$installedExecutableSha256 = (Get-FileHash -LiteralPath "$installDir/NexusOperative.exe" -Algorithm SHA256).Hash.ToLowerInvariant()
if ($installedExecutableSha256 -cne $standaloneExecutableSha256) { throw 'Installed executable does not match standalone executable' }
Invoke-BoundedProcess $python @('tools/packaged_paper_tools_smoke.py','--executable',"$installDir/NexusOperative.exe",'--output',"$EvidenceDirectory/installed-paper-tools.json") 'installed-paper-tools' 300
Invoke-BoundedProcess $python @('tools/installed_smoke.py','--exe',"$installDir/NexusOperative.exe",'--data',"$dataDir",'--version',$Version,'--setup-check','first-run','--output',"$EvidenceDirectory/first-start.json") 'first-installed-start' 120
$journal = Join-Path $dataDir 'order_lifecycle.sqlite3'
if (!(Test-Path $journal)) { throw 'Durable halt journal missing' }
$journalHash = (Get-FileHash $journal -Algorithm SHA256).Hash
$settings = Join-Path $dataDir 'portal_settings.sqlite3'
$settingsHash = (Get-FileHash $settings -Algorithm SHA256).Hash
Install-Nexus 'reinstall'
$reinstalledExecutableSha256 = (Get-FileHash -LiteralPath "$installDir/NexusOperative.exe" -Algorithm SHA256).Hash.ToLowerInvariant()
if ($reinstalledExecutableSha256 -cne $standaloneExecutableSha256) { throw 'Reinstalled executable does not match standalone executable' }
if ((Get-FileHash $journal -Algorithm SHA256).Hash -ne $journalHash) { throw 'Reinstall modified user journal' }
if ((Get-FileHash $settings -Algorithm SHA256).Hash -ne $settingsHash) { throw 'Reinstall modified saved setup' }
Invoke-BoundedProcess $python @('tools/installed_smoke.py','--exe',"$installDir/NexusOperative.exe",'--data',"$dataDir",'--version',$Version,'--expect-halted','--setup-check','saved','--output',"$EvidenceDirectory/reinstalled-start.json") 'reinstalled-start' 120
Invoke-BoundedProcess $python @('tools/packaged_recovery_smoke.py','--exe',"$installDir/NexusOperative.exe",'--version',$Version,'--evidence',"$EvidenceDirectory") 'packaged-recovery' 150
Invoke-BoundedProcess $python @('tools/packaged_recovery_smoke.py','--exe',"$installDir/NexusOperative.exe",'--version',$Version,'--evidence',"$EvidenceDirectory/cross-version",'--fixture-source',"$UpgradeSource",'--fixture-commit',$UpgradeCommit) 'prior-version-recovery' 150
$defaultRoot = Join-Path $env:RUNNER_TEMP 'nexus-default-data-smoke'
Invoke-BoundedProcess $python @('tools/installed_smoke.py','--exe',"$installDir/NexusOperative.exe",'--default-data-root',"$defaultRoot",'--version',$Version,'--setup-check','first-run','--output',"$EvidenceDirectory/default-data-first.json") 'default-data-first-start' 120
Invoke-BoundedProcess $python @('tools/installed_smoke.py','--exe',"$installDir/NexusOperative.exe",'--default-data-root',"$defaultRoot",'--version',$Version,'--expect-halted','--setup-check','saved','--output',"$EvidenceDirectory/default-data-restart.json") 'default-data-restart' 120
$defaultJournal = Join-Path $defaultRoot 'NexusOperative/storage/order_lifecycle.sqlite3'
$defaultHash = (Get-FileHash $defaultJournal -Algorithm SHA256).Hash
$defaultSettings = Join-Path $defaultRoot 'NexusOperative/storage/portal_settings.sqlite3'
$defaultSettingsHash = (Get-FileHash $defaultSettings -Algorithm SHA256).Hash
$settingsHash = (Get-FileHash $settings -Algorithm SHA256).Hash
if (Test-Path "$installDir/storage/order_lifecycle.sqlite3") { throw 'Installed app wrote data under its installation directory' }
$journalHash = (Get-FileHash $journal -Algorithm SHA256).Hash
$uninstallLog = Join-Path $EvidenceDirectory 'uninstall.log'
Invoke-BoundedProcess "$installDir/unins000.exe" @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',"/LOG=$uninstallLog") 'uninstall' 180
if (Test-Path "$installDir/NexusOperative.exe") { throw 'Uninstall left application executable' }
if ((Get-FileHash $defaultJournal -Algorithm SHA256).Hash -ne $defaultHash) { throw 'Uninstall modified default Windows data journal' }
if ((Get-FileHash $sentinel -Algorithm SHA256).Hash -ne $sentinelHash) { throw 'User sentinel changed' }
if ((Get-FileHash $journal -Algorithm SHA256).Hash -ne $journalHash) { throw 'Uninstall modified user journal' }
if ((Get-FileHash $settings -Algorithm SHA256).Hash -ne $settingsHash) { throw 'Uninstall modified saved setup' }
if ((Get-FileHash $defaultSettings -Algorithm SHA256).Hash -ne $defaultSettingsHash) { throw 'Uninstall modified default saved setup' }
$finalStandaloneExecutableSha256 = (Get-FileHash -LiteralPath $StandaloneExecutable -Algorithm SHA256).Hash.ToLowerInvariant()
if ($finalStandaloneExecutableSha256 -cne $standaloneExecutableSha256) { throw 'Standalone executable changed during installer smoke' }
$result = [ordered]@{
    mode = 'INSTALLER_SMOKE_RESULT'
    version = $Version
    source_commit = $SourceCommit
    installer_sha256 = $installerSha256
    prior_version = $PriorVersion
    prior_source_commit = $PriorSourceCommit
    prior_installer_sha256 = $priorInstallerSha256
    standalone_executable_sha256 = $standaloneExecutableSha256
    installed_executable_sha256 = $installedExecutableSha256
    reinstalled_executable_sha256 = $reinstalledExecutableSha256
    upgraded_executable_sha256 = $upgradedExecutableSha256
    session_id = $phaseSessionId
    first_run_paper_defaults = $true
    saved_setup_survived_reinstall = $true
    saved_setup_survived_restart = $true
    setup_preserved_on_uninstall = $true
    default_windows_data_recovery = $true
    default_data_preserved_on_uninstall = $true
    prior_version_data_recovery = $true
    packaged_backup_recovery = $true
    same_version_reinstall = $true
    installed_executable_matches_standalone = $true
    reinstalled_executable_matches_standalone = $true
    halt_recovered = $true
    uninstall_preserved_data = $true
    external_process_output_drains_bounded = $true
    phase_evidence_recorded = $true
    maximum_root_process_timeout_seconds = 300
    output_drain_timeout_seconds = 10
    cross_version_upgrade_verified = $true
    prior_version_saved_setup_survived_upgrade = $true
    prior_version_data_survived_upgrade = $true
    upgraded_executable_matches_standalone = $true
    process_tree_containment_verified = $true
    native_window_verified = $false
    native_windows_acceptance = $false
    actual_broker_acceptance = $false
    live_orders_enabled = $false
    money_movement_enabled = $false
    release_approved = $false
    limitations = 'Successful CI installer semantic checks include one pinned prior-installer in-place upgrade, bounded redirected-output drainage and assigned-job process-tree shutdown. The claim is limited to ordinary same-host descendants assigned after root start; creation is not suspended and privileged breakaway, hostile-process, clean-machine, native-window, ordinary-user, ACL, power-loss, broker, market, funds and release acceptance remain unverified.'
}
$temporaryResult = Join-Path $EvidenceDirectory ('.installer-result-' + [Guid]::NewGuid().ToString('N') + '.tmp')
try {
    $utf8NoBom = [Text.UTF8Encoding]::new($false)
    [IO.File]::WriteAllText($temporaryResult, (($result | ConvertTo-Json) + [Environment]::NewLine), $utf8NoBom)
    [IO.File]::Move($temporaryResult, $resultEvidence)
} finally {
    if (Test-Path $temporaryResult) { Remove-Item -LiteralPath $temporaryResult -Force }
}

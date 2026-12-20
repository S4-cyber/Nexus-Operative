import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import pytest


ROOT=Path(__file__).resolve().parents[1]
PRIOR_RECOVERY_FIXTURE_COMMIT='5660ec19d66af6401d3bd4e6c271b6e8dc2bf461'


def test_installer_smoke_bounds_root_wait_and_output_drains_and_records_phases():
    script=(ROOT/'tools/windows_installer_smoke.ps1').read_text(encoding='utf-8')
    process_script=(ROOT/'tools/windows_bounded_process.ps1').read_text(encoding='utf-8')
    assert 'function Invoke-BoundedProcess' in process_script
    assert 'installer-phases.jsonl' in script
    assert "if ($TimeoutSeconds -lt 1 -or $TimeoutSeconds -gt 300)" in process_script
    assert '$Process.Kill($true)' in process_script
    assert '. "$PSScriptRoot/windows_bounded_process.ps1"' in script
    assert '$ProcessOutputDrainTimeoutMilliseconds = 10000' in process_script
    assert '$ProcessTreeShutdownTimeoutMilliseconds = 10000' in process_script
    assert 'JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE' in process_script
    assert 'AssignProcessToJobObject' in process_script
    assert 'QueryInformationJobObject' in process_script
    assert 'IsProcessInJob' in process_script
    assert 'OpenProcess(PROCESS_TERMINATE | SYNCHRONIZE |' in process_script
    assert 'TerminateProcess(process, 1)' in process_script
    assert 'WaitForSingleObject(process, (uint)remaining)' in process_script
    assert 'MaximumSimultaneousMembers = 256' in process_script
    assert 'MaximumCumulativeMembers = 1024' in process_script
    assert process_script.index('$job.TerminateAndWait($ProcessTreeShutdownTimeoutMilliseconds)') < process_script.index('$drainTask =')
    assert '[System.Threading.Tasks.Task]::WhenAll' in process_script
    assert '.Wait($ProcessOutputDrainTimeoutMilliseconds)' in process_script
    assert '$process.WaitForExit()' not in process_script
    assert '.GetAwaiter().GetResult()' not in process_script
    assert "Installer smoke phase output streams did not close within the fixed bound" in process_script
    cleanup = process_script.index('finally {', process_script.index('function Invoke-BoundedProcess'))
    assert process_script.index('try { Stop-BoundedProcess $process }', cleanup) < process_script.index('finally {', cleanup + 1)
    assert process_script.index('$process.StandardOutput.Close()', cleanup) < process_script.index('$process.Dispose()', cleanup)
    assert "if (!$terminalRecorded) { Write-Phase $Label 'failed' $TimeoutSeconds }" in process_script
    assert process_script.index("Write-Phase $Label 'timed_out'") < process_script.index('Stop-BoundedProcess $process')
    assert 'Start-Process' not in process_script and ' -Wait' not in process_script
    assert not re.search(r'(?m)^python tools/',script)
    labels=re.findall(r"Invoke-BoundedProcess .*? '([^']+)' (\d+)$",script,re.MULTILINE)
    assert labels==[
        ('prior-version-install','180'),('prior-version-start','120'),
        ('cross-version-upgrade','180'),('upgraded-start','120'),
        ('upgrade-uninstall','180'),
        ('installed-paper-tools','300'),('first-installed-start','120'),
        ('reinstalled-start','120'),('packaged-recovery','150'),
        ('prior-version-recovery','150'),('default-data-first-start','120'),
        ('default-data-restart','120'),('uninstall','180')]
    assert "Invoke-BoundedProcess $Installer" in script
    assert "external_process_output_drains_bounded = $true" in script
    assert "cross_version_upgrade_verified = $true" in script
    assert "prior_version_saved_setup_survived_upgrade = $true" in script
    assert "prior_version_data_survived_upgrade = $true" in script
    assert "upgraded_executable_matches_standalone = $true" in script
    baseline = "$EvidenceDirectory/prior-saved-setup-baseline.json"
    review = "$EvidenceDirectory/upgraded-saved-setup-review.json"
    assert baseline in script and review in script
    semantic_arguments = "'--saved-setup-baseline',$upgradeSetupBaseline,'--saved-setup-review',$upgradeSetupReview"
    assert semantic_arguments in script
    upgraded_start = script.index("'upgraded-start' 120")
    assert script.index('$upgradeSetupBaseline =') < upgraded_start
    assert script.index(semantic_arguments) < upgraded_start
    assert 'tools/windows_saved_setup_review.py' not in script
    assert '$upgradeSettingsHashAfterStart = (Get-FileHash -LiteralPath $upgradeSettings -Algorithm SHA256).Hash' in script
    assert "Upgrade uninstall modified upgraded saved setup" in script
    assert script.index('$upgradeSettingsHashAfterStart =') < script.index("'upgrade-uninstall' 180")
    assert script.index("'upgrade-uninstall' 180") < script.index('$upgradeSettingsHashAfterStart)')
    assert "process_tree_containment_verified = $true" in script
    assert "all_external_processes_bounded" not in script
    assert "phase_evidence_recorded = $true" in script
    assert "maximum_root_process_timeout_seconds = 300" in script
    assert "output_drain_timeout_seconds = 10" in script
    assert "output_drain_timeout_seconds = 10" in script[script.index("function Write-Phase"):script.index('. "$PSScriptRoot/windows_bounded_process.ps1"')]
    assert "maximum_phase_timeout_seconds" not in script
    assert "if (Test-Path $phaseEvidence) { throw 'Installer phase evidence already exists' }" in script
    assert "if (Test-Path $resultEvidence) { throw 'Installer result evidence already exists' }" in script
    assert "[Guid]::NewGuid().ToString('D')" in script
    assert 'source_commit = $SourceCommit' in script
    assert 'version = $Version' in script
    assert 'installer_sha256 = $installerSha256' in script
    assert "mode = 'INSTALLER_SMOKE_RESULT'" in script
    assert 'session_id = $phaseSessionId' in script
    assert 'native_windows_acceptance = $false' in script
    assert 'actual_broker_acceptance = $false' in script
    assert 'live_orders_enabled = $false' in script
    assert 'money_movement_enabled = $false' in script
    assert 'release_approved = $false' in script
    assert '[Parameter(Mandatory=$true)][string]$PriorInstaller' in script
    assert '[version]$PriorVersion -ge [version]$Version' in script
    assert '[Parameter(Mandatory=$true)][string]$PriorVersion' in script
    assert '[Parameter(Mandatory=$true)][string]$PriorSourceCommit' in script
    assert '[IO.File]::Move($temporaryResult, $resultEvidence)' in script
    assert 'Set-Content "$EvidenceDirectory/installer-result.json"' not in script


@pytest.mark.skipif(sys.platform != 'win32', reason='PowerShell process-handle behavior requires Windows')
@pytest.mark.parametrize(('mode','expected_status','expected_exit','result_exists'), (
    ('normal','completed',0,True),
    ('inherited-handle','completed',0,True),
    ('branching-tree','completed',0,True),
))
def test_bounded_process_executes_normal_and_inherited_handle_cases(
        tmp_path, mode, expected_status, expected_exit, result_exists):
    harness=tmp_path/'bounded-process-harness.ps1'
    evidence=tmp_path/f'{mode}.jsonl'
    result=tmp_path/f'{mode}.result'
    error_result=tmp_path/f'{mode}.error'
    child_pid=tmp_path/f'{mode}.pid'
    child_release=tmp_path/f'{mode}.release'
    child_exited=tmp_path/f'{mode}.exited'
    grandchild_pid=tmp_path/f'{mode}.grandchild.pid'
    parent_script=tmp_path/'spawn_inherited_child.py'
    child_script=tmp_path/'hold_inherited_handles.py'
    grandchild_script=tmp_path/'hold_grandchild.py'
    parent_script.write_text(
        "import os,subprocess,sys,time\n"
        "subprocess.Popen([sys.executable,*sys.argv[1:]],stdout=sys.stdout,stderr=sys.stderr)\n"
        "deadline=time.monotonic()+5\n"
        "while time.monotonic()<deadline and not (os.path.exists(sys.argv[2]) and (len(sys.argv)<=5 or os.path.exists(sys.argv[5]))):\n"
        " time.sleep(0.02)\n",encoding='utf-8')
    child_script.write_text(
        "import os,subprocess,sys,time\n"
        "if len(sys.argv)>5:\n"
        " subprocess.Popen([sys.executable,sys.argv[5],sys.argv[4]],stdout=sys.stdout,stderr=sys.stderr)\n"
        "open(sys.argv[1],'w',encoding='utf-8').write(str(os.getpid()))\n"
        "deadline=time.monotonic()+20\n"
        "while not os.path.exists(sys.argv[2]) and time.monotonic() < deadline:\n"
        "    time.sleep(0.05)\n"
        "if os.path.exists(sys.argv[2]):\n"
        "    temporary=sys.argv[3]+'.tmp'\n"
        "    with open(temporary,'w',encoding='utf-8') as marker:\n"
        "        marker.write('released')\n"
        "    os.replace(temporary,sys.argv[3])\n",encoding='utf-8')
    grandchild_script.write_text(
        "import os,sys,time\n"
        "open(sys.argv[1],'w',encoding='utf-8').write(str(os.getpid()))\n"
        "time.sleep(20)\n",encoding='utf-8')
    harness.write_text(r'''param(
    [Parameter(Mandatory=$true)][string]$Module,
    [Parameter(Mandatory=$true)][string]$Python,
    [Parameter(Mandatory=$true)][string]$Evidence,
    [Parameter(Mandatory=$true)][string]$Result,
    [Parameter(Mandatory=$true)][string]$ErrorResult,
    [Parameter(Mandatory=$true)][string]$ChildPid,
    [Parameter(Mandatory=$true)][string]$ChildRelease,
    [Parameter(Mandatory=$true)][string]$ChildExited,
    [Parameter(Mandatory=$true)][string]$GrandchildPid,
    [Parameter(Mandatory=$true)][string]$ParentScript,
    [Parameter(Mandatory=$true)][string]$ChildScript,
    [Parameter(Mandatory=$true)][string]$GrandchildScript,
    [Parameter(Mandatory=$true)][string]$Mode
)
$ErrorActionPreference = 'Stop'
$phaseEvidence = $Evidence
$phaseSessionId = [Guid]::NewGuid().ToString('D')
$SourceCommit = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
$Version = '0.340.404'
$installerSha256 = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb'
function Write-Phase([string]$Label, [string]$Status, [int]$TimeoutSeconds) {
    $record = [ordered]@{ label=$Label; status=$Status; timeout_seconds=$TimeoutSeconds }
    Add-Content -LiteralPath $phaseEvidence -Value ($record | ConvertTo-Json -Compress) -Encoding UTF8
}
. $Module
try {
    if ($Mode -eq 'branching-tree') {
        Invoke-BoundedProcess $Python @($ParentScript,$ChildScript,$ChildPid,$ChildRelease,$ChildExited,$GrandchildPid,$GrandchildScript) 'fixture' 6
    } elseif ($Mode -eq 'inherited-handle') {
        Invoke-BoundedProcess $Python @($ParentScript,$ChildScript,$ChildPid,$ChildRelease,$ChildExited) 'fixture' 2
    } else {
        Invoke-BoundedProcess $Python @('-c',"print('ok')") 'fixture' 2
    }
    [IO.File]::WriteAllText($Result, 'completed')
    exit 0
} catch {
    [IO.File]::WriteAllText($ErrorResult, $_.Exception.Message)
    exit 7
}
''',encoding='utf-8')
    completed=subprocess.run([
        'pwsh','-NoProfile','-File',os.fspath(harness),
        '-Module',os.fspath(ROOT/'tools/windows_bounded_process.ps1'),
        '-Python',sys.executable,'-Evidence',os.fspath(evidence),
        '-Result',os.fspath(result),'-ErrorResult',os.fspath(error_result),
        '-ChildPid',os.fspath(child_pid),'-ChildRelease',os.fspath(child_release),
        '-ChildExited',os.fspath(child_exited),
        '-GrandchildPid',os.fspath(grandchild_pid),
        '-ParentScript',os.fspath(parent_script),'-ChildScript',os.fspath(child_script),
        '-GrandchildScript',os.fspath(grandchild_script),
        '-Mode',mode,
    ],timeout=18,check=False,capture_output=True,text=True)
    assert completed.returncode == expected_exit, (completed.stdout,completed.stderr)
    records=[json.loads(line) for line in evidence.read_text(encoding='utf-8-sig').splitlines()]
    assert [record['status'] for record in records] == ['started',expected_status]
    assert result.exists() is result_exists
    if mode in {'inherited-handle','branching-tree'}:
        assert not error_result.exists()
        pid=int(child_pid.read_text(encoding='utf-8'))
        assert pid > 0
        assert not child_exited.exists()
        import ctypes
        handle=ctypes.windll.kernel32.OpenProcess(0x1000,False,pid)
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
        assert not handle
        if mode == 'branching-tree':
            descendant=int(grandchild_pid.read_text(encoding='utf-8'))
            assert descendant > 0
            handle=ctypes.windll.kernel32.OpenProcess(0x1000,False,descendant)
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
            assert not handle
    else:
        assert not error_result.exists()


def _source_binding_script():
    workflow=(ROOT/'.github/workflows/windows-release.yml').read_text(encoding='utf-8')
    block=workflow.split('      - name: Bind evidence to an exact reviewed source commit\n',1)[1]
    block=block.split('      - name: Check out pinned prior-version recovery fixture source\n',1)[0]
    return '\n'.join(line[10:] for line in block.split('        run: |\n',1)[1].splitlines())+'\n'


def _trusted_tool_resolver_script():
    workflow=(ROOT/'.github/workflows/windows-release.yml').read_text(encoding='utf-8')
    block=workflow.split('      - name: Bind trusted release tool executables\n',1)[1]
    block=block.split('      - name: Install packaging dependencies\n',1)[0]
    script='\n'.join(line[10:] for line in block.split('        run: |\n',1)[1].splitlines())+'\n'
    resolver=script.split('function Resolve-TrustedReleaseTool',1)[1]
    resolver=resolver.split("$pythonExecutable = Resolve-TrustedReleaseTool 'python'",1)[0]
    return 'function Resolve-TrustedReleaseTool'+resolver


@pytest.mark.skipif(sys.platform != 'win32', reason='Native PowerShell application resolution requires Windows')
@pytest.mark.parametrize(('checkout_first','expected_success'),((False,True),(True,False)))
def test_native_windows_trusted_tool_resolution_binds_one_path_ordered_application(
        tmp_path,checkout_first,expected_success):
    workspace=tmp_path/'reviewed checkout'
    workspace.mkdir()
    first=(workspace if checkout_first else tmp_path)/'first-tool.exe'
    second=tmp_path/'second-tool.exe'
    first.write_bytes(b'fixture')
    second.write_bytes(b'fixture')
    output=tmp_path/'trusted-tool-output.txt'
    harness=tmp_path/'trusted-tool-harness.ps1'
    harness.write_text(r'''param(
    [Parameter(Mandatory=$true)][string]$Workspace,
    [Parameter(Mandatory=$true)][string]$First,
    [Parameter(Mandatory=$true)][string]$Second,
    [Parameter(Mandatory=$true)][string]$Output
)
$ErrorActionPreference = 'Stop'
$workspaceRoot = [IO.Path]::GetFullPath($Workspace)
$workspacePrefix = $workspaceRoot.TrimEnd(
  [char[]]@([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
) + [IO.Path]::DirectorySeparatorChar
function Get-Command {
  param(
    [string]$Name,
    [object]$CommandType,
    [switch]$All,
    [System.Management.Automation.ActionPreference]$ErrorAction
  )
  [pscustomobject]@{ Source = $script:First }
  [pscustomobject]@{ Source = $script:Second }
}
''' + _trusted_tool_resolver_script() + r'''
$resolved = Resolve-TrustedReleaseTool 'python'
[IO.File]::WriteAllText($Output, $resolved)
''',encoding='utf-8')
    completed=subprocess.run([
        'pwsh','-NoLogo','-NoProfile','-NonInteractive','-File',os.fspath(harness),
        '-Workspace',os.fspath(workspace),'-First',os.fspath(first),
        '-Second',os.fspath(second),'-Output',os.fspath(output),
    ],check=False,capture_output=True,text=True,timeout=30)
    assert (completed.returncode == 0) is expected_success,(completed.stdout,completed.stderr)
    if expected_success:
        assert Path(output.read_text(encoding='utf-8')).resolve() == first.resolve()
    else:
        assert not output.exists()
        assert 'Release tool executable must be outside the checkout: python' in completed.stderr


def test_source_binding_quotes_git_tree_and_checks_native_command_status():
    script=_source_binding_script()
    for command in (
        'git rev-parse --verify HEAD',
        "git --no-replace-objects rev-parse --verify 'HEAD^{tree}'",
        'git rev-parse --verify refs/remotes/origin/development/windows-portal-foundation',
    ):
        assert re.search(re.escape(command)+r'\n\s*if \(\$LASTEXITCODE -ne 0\)',script)
    assert "if ($sourceTree -cnotmatch '^[0-9a-f]{40}$')" in script
    assert 'if ($workflowSha -cne $actual)' in script
    assert 'git merge-base --is-ancestor $development $actual' in script


def test_installer_workflow_requires_all_exact_source_regression_shards_before_packaging():
    workflow=(ROOT/'.github/workflows/windows-release.yml').read_text(encoding='utf-8')
    shards, build = workflow.split('  test-and-build:\n', 1)
    assert '  installer-regression:\n' in shards
    assert 'name: installer-regression-${{ matrix.shard }}-of-8' in shards
    assert 'shard: [0, 1, 2, 3, 4, 5, 6, 7]' in shards
    assert 'fail-fast: false' in shards
    assert 'timeout-minutes: 120' in shards
    assert "python-version: '3.12'" in shards
    assert 'EXPECTED_WORKFLOW_SHA: ${{ github.workflow_sha }}' in shards
    assert '$actual -cne $env:EXPECTED_WORKFLOW_SHA' in shards
    assert 'python -m pytest -q -p ops.pytest_shard --nexus-shard-index ${{ matrix.shard }} --nexus-shard-count 8' in shards
    assert 'needs: installer-regression' in build
    assert 'if: always()' not in build.split('    steps:', 1)[0]
    assert 'python -m pytest -q' not in build
    assert 'python -m pip install -e ".[dev]" "pyinstaller>=6,<7"' in shards and 'python -m pip install -e ".[dev]" "pyinstaller>=6,<7"' in build


def test_installer_workflow_builds_private_pinned_prior_installer_for_real_upgrade():
    workflow=(ROOT/'.github/workflows/windows-release.yml').read_text(encoding='utf-8')
    prior_block=workflow.split('      - name: Build pinned prior-version upgrade installer\n',1)[1]
    prior_block=prior_block.split('      - name: Verify standalone private paper tools without desktop startup\n',1)[0]
    assert 'name: Build pinned prior-version upgrade installer' in workflow
    assert "Push-Location '.upgrade-source'" in prior_block
    assert '--paths .' in prior_block
    assert '--distpath "$env:RUNNER_TEMP/prior-version/dist"' in prior_block
    assert "$priorDashboard = Join-Path $priorSourceRoot 'dashboard'" in prior_block
    assert "Test-Path -LiteralPath $priorDashboard -PathType Container" in prior_block
    assert '--add-data "$priorDashboard;dashboard" portable/desktop.py' in prior_block
    assert '--add-data "dashboard;dashboard" portable/desktop.py' not in prior_block
    assert 'Pop-Location' in workflow
    assert 'Copy-Item "$env:RUNNER_TEMP/prior-version/dist/NexusOperative.exe" ".upgrade-source/release/NexusOperative/NexusOperative.exe"' in workflow
    assert '& $iscc .upgrade-source/installer/NexusOperative.iss' in workflow
    assert 'NexusOperative-Setup-0.340.252.exe' in workflow
    smoke=next(line for line in workflow.splitlines() if './tools/windows_installer_smoke.ps1' in line)
    assert '-PriorInstaller $priorInstaller' in smoke
    assert '-PriorVersion "0.340.252"' in smoke
    assert '-PriorSourceCommit "5660ec19d66af6401d3bd4e6c271b6e8dc2bf461"' in smoke
    upload=workflow[workflow.index('name: Upload distribution with source and checksum manifest'):]
    assert '.upgrade-source' not in upload


def test_installer_workflow_isolates_and_attests_pinned_prior_build():
    workflow=(ROOT/'.github/workflows/windows-release.yml').read_text(encoding='utf-8')
    block=workflow.split('      - name: Build pinned prior-version upgrade installer\n',1)[1]
    block=block.split('      - name: Verify standalone private paper tools without desktop startup\n',1)[0]
    assert 'NEXUS_BOUND_PYTHON: ${{ steps.trusted-tools.outputs.python_executable }}' in block
    assert 'NEXUS_BOUND_GIT: ${{ steps.trusted-tools.outputs.git_executable }}' in block
    assert '& "$env:NEXUS_BOUND_PYTHON" -m venv $priorVenv' in block
    assert "$priorPython = Join-Path $priorVenv 'Scripts/python.exe'" in block
    assert '& $priorPython -m pip install --disable-pip-version-check --no-input -e .upgrade-source "pyinstaller>=6,<7"' in block
    assert '& $priorPython -I -m PyInstaller' in block
    assert re.search(r'(?m)^\s+python -m PyInstaller',block) is None
    assert "& $env:NEXUS_BOUND_GIT -C .upgrade-source rev-parse --verify HEAD" in block
    assert "& $env:NEXUS_BOUND_GIT -C .upgrade-source --no-replace-objects rev-parse --verify 'HEAD^{tree}'" in block
    assert "& $env:NEXUS_BOUND_GIT -C .upgrade-source status --porcelain=v1 --untracked-files=all" in block
    assert "$priorExpectedCommit = '5660ec19d66af6401d3bd4e6c271b6e8dc2bf461'" in block
    assert 'if ($priorCommit -cne $priorExpectedCommit)' in block
    assert "if ($priorTree -cnotmatch '^[0-9a-f]{40}$')" in block
    assert 'import pathlib,nexus; print(pathlib.Path(nexus.__file__).resolve())' in block
    assert '$priorOriginFull.StartsWith($priorSourcePrefix, [StringComparison]::OrdinalIgnoreCase)' in block
    assert "mode = 'NEXUS_PINNED_PRIOR_BUILD_RECEIPT'" in block
    assert 'isolated_venv = $true' in block
    assert 'import_origin_bound = $true' in block
    assert 'current_editable_source_visible = $false' in block
    assert 'tracked_source_clean_post_build = $true' in block
    assert 'prior_installer_sha256 = $priorInstallerSha256' in block
    assert 'pyinstaller_version = $priorPyInstallerVersion' in block
    assert 'dependency_lock_entries = $priorFreeze.Count' in block
    assert 'dependency_lock_sha256 = $priorFreezeSha256' in block
    assert "prior-build-receipt.json" in block
    assert block.index('& $priorPython -I -m PyInstaller') < block.index('$priorBuildReceipt = [ordered]@{')
    assert block.count('status --porcelain=v1 --untracked-files=no') == 2
    assert block.count('$priorRecheckedCommit -cne $priorCommit') == 2
    assert block.count('$priorRecheckedTree -cne $priorTree') == 2
    assert block.index('tracked source changed during dependency setup') < block.index('& $priorPython -I -m PyInstaller')
    assert block.index('tree changed during dependency setup') < block.index('& $priorPython -I -m PyInstaller')
    assert block.index('tracked source changed during build') < block.index('$priorBuildReceipt = [ordered]@{')
    assert block.index('tree changed during build') < block.index('$priorBuildReceipt = [ordered]@{')
    assert block.index("throw 'Pinned prior-version installer missing'") < block.index('$priorBuildReceipt = [ordered]@{')
    distribution=workflow.split(
        '      - name: Create distribution checksum manifest\n',1)[1]
    distribution=distribution.split('      - name: Validate exact installer upload set\n',1)[0]
    assert 'Copy-Item $priorBuildReceiptPath release/prior-build-receipt.json' in distribution
    assert 'release/prior-build-receipt.json release/NexusOperative.exe' in distribution
    assert '--prior-build-receipt release/prior-build-receipt.json' in distribution
    upload=workflow.split('      - name: Upload distribution with source and checksum manifest\n',1)[1]
    assert 'release/prior-build-receipt.json' in upload


@pytest.mark.skipif(sys.platform != 'win32', reason='Native PowerShell source binding requires Windows')
@pytest.mark.parametrize(('event_name','matching_workflow'),(
    ('push',True),('workflow_dispatch',True),('workflow_dispatch',False),
))
def test_native_windows_source_binding_uses_literal_git_tree(
        tmp_path,event_name,matching_workflow):
    repo=tmp_path/'fixture with spaces'
    repo.mkdir()
    env={key:value for key,value in os.environ.items() if not key.upper().startswith('GIT_')}

    def git(*args):
        return subprocess.run(['git',*args],cwd=repo,env=env,check=True,
            capture_output=True,text=True,timeout=20).stdout.strip()

    def commit(message):
        git('-c','user.name=Nexus fixture','-c','user.email=fixture@example.invalid',
            '-c','commit.gpgsign=false','commit','--allow-empty','--quiet','-m',message)

    git('init','--quiet','--object-format=sha1')
    commit('fixture base')
    git('branch','development/windows-portal-foundation')
    (repo/'fixture.txt').write_text('synthetic\n',encoding='utf-8')
    git('add','fixture.txt')
    commit('fixture candidate')
    expected_commit=git('rev-parse','--verify','HEAD')
    expected_tree=git('show','-s','--format=%T',expected_commit)
    # The manual-dispatch branch refresh is exercised without any external network.
    git('remote','add','origin',os.fspath(repo))
    output=tmp_path/'source-binding-output.txt'
    script_path=tmp_path/'source-binding.ps1'
    workflow_sha=expected_commit if matching_workflow else '0'*40
    script=_source_binding_script().replace('$'+'{{ github.event_name }}',event_name)
    script=script.replace('$'+'{{ github.workflow_sha }}',workflow_sha)
    script_path.write_text("$ErrorActionPreference = 'Stop'\n"+script,encoding='utf-8')
    env.update(GITHUB_SHA=expected_commit,GITHUB_OUTPUT=os.fspath(output),
        REQUESTED_SOURCE_COMMIT=expected_commit if event_name=='workflow_dispatch' else '')
    completed=subprocess.run(['pwsh','-NoLogo','-NoProfile','-NonInteractive',
        '-File',os.fspath(script_path)],cwd=repo,env=env,check=False,
        capture_output=True,text=True,timeout=60)
    if not matching_workflow:
        assert completed.returncode != 0
        assert not output.exists()
        return
    assert completed.returncode == 0,(completed.stdout,completed.stderr)
    assert output.read_text(encoding='utf-8-sig').splitlines()==[
        'source_commit='+expected_commit,'source_tree='+expected_tree]


def test_windows_workflow_retains_bounded_release_tail_and_always_uploads_diagnostics():
    workflow=(ROOT/'.github/workflows/windows-release.yml').read_text(encoding='utf-8')
    assert 'timeout-minutes: 150' in workflow
    assert 'name: Create distribution checksum manifest\n        timeout-minutes: 20' in workflow
    assert 'python -m nexus.release_trials --expected-version $version --output release/release-trial-evidence.json' in workflow
    assert 'python -m nexus.release_evidence release/release-trial-evidence.json --expected-version $version' in workflow
    assert 'cmd.exe /d /s /c "python -m nexus.release_evidence release/release-trial-evidence.json --expected-version $version > release\\release-evidence-verification.json"' in workflow
    assert '$releaseEvidenceVerification = Get-Content release/release-evidence-verification.json -Raw | ConvertFrom-Json' in workflow
    assert 'old 120m deadline cancelled' in workflow
    assert "source_commit:\n        description: 'Optional exact 40-character commit descended from the current development head'" in workflow
    assert "required: false\n        default: ''" in workflow
    assert 'fetch-depth: 0' in workflow
    assert 'id: source-binding' in workflow
    assert 'source_commit=$actual' in workflow
    assert 'source_tree=$sourceTree' in workflow
    assert 'id: trusted-tools' in workflow
    assert 'python_executable=$pythonExecutable' in workflow
    assert 'git_executable=$gitExecutable' in workflow
    assert 'git_directory=$gitDirectory' in workflow
    assert 'git_index_file=$gitIndexFile' in workflow
    assert 'NEXUS_PYTHON_EXECUTABLE=' not in workflow
    assert 'NEXUS_GIT_EXECUTABLE=' not in workflow
    assert '$env:NEXUS_SOURCE_COMMIT' not in workflow
    assert 'function Resolve-TrustedReleaseTool([string]$Name)' in workflow
    assert 'Get-Command $Name -CommandType Application -All -ErrorAction Stop' in workflow
    assert '$commands = @(' in workflow
    assert '[string]$commands[0].Source' in workflow
    assert 'if ($commands.Count -lt 1 -or [string]::IsNullOrWhiteSpace($commandSource))' in workflow
    assert "$pythonExecutable = Resolve-TrustedReleaseTool 'python'" in workflow
    assert "$gitExecutable = Resolve-TrustedReleaseTool 'git'" in workflow
    assert '(Get-Command python -CommandType Application -ErrorAction Stop).Source' not in workflow
    assert '(Get-Command git -CommandType Application -ErrorAction Stop).Source' not in workflow
    assert '[StringComparison]::OrdinalIgnoreCase' in workflow
    assert '[IO.Path]::GetRelativePath' not in workflow
    executable_binding = workflow.index('name: Bind trusted release tool executables')
    install_and_test = workflow.index('name: Install packaging dependencies')
    assert executable_binding < install_and_test
    assert "REQUESTED_SOURCE_COMMIT: ${{ inputs.source_commit }}" in workflow
    assert "if ($requested -cnotmatch '^[0-9a-f]{40}$')" in workflow
    assert 'git fetch --no-tags origin development/windows-portal-foundation:refs/remotes/origin/development/windows-portal-foundation' in workflow
    assert 'git merge-base --is-ancestor $development $actual' in workflow
    assert 'Requested source commit is not descended from the current development head' in workflow
    assert 'Mutable development dispatch did not resolve to its refreshed head' in workflow
    assert 'Workflow definition commit does not match checked-out source commit' in workflow
    assert workflow.index('Workflow definition commit does not match checked-out source commit') < workflow.index('source_commit=$actual')
    assert workflow.index('git merge-base --is-ancestor $development $actual') < workflow.index('source_commit=$actual')
    source_attestation = (
        '& "$env:NEXUS_BOUND_PYTHON" -I -S tools/source_attestation.py '
        '--repository "$env:NEXUS_BOUND_REPOSITORY" '
        '--git-executable "$env:NEXUS_BOUND_GIT" '
        '--git-directory "$env:NEXUS_BOUND_GIT_DIRECTORY" '
        '--git-index-file "$env:NEXUS_BOUND_GIT_INDEX" '
        '--expected-commit $env:NEXUS_BOUND_SOURCE_COMMIT '
        '--expected-tree $env:NEXUS_BOUND_SOURCE_TREE '
        '--workflow-ref $env:NEXUS_BOUND_WORKFLOW_REF '
        '--workflow-sha $env:NEXUS_BOUND_WORKFLOW_SHA'
    )
    assert workflow.count(source_attestation) == 3
    cache_cleanup = (
        "Get-ChildItem -Path . -Recurse -Directory -Force "
        "-Filter '__pycache__' | Remove-Item -Recurse -Force"
    )
    metadata_cleanup = (
        "Remove-Item -Path nexus_operative.egg-info -Recurse -Force "
        "-ErrorAction SilentlyContinue"
    )
    assert workflow.count(cache_cleanup) == 3
    assert workflow.count(metadata_cleanup) == 3
    assert workflow.count(
        'NEXUS_BOUND_PYTHON: ${{ steps.trusted-tools.outputs.python_executable }}') == 4
    assert workflow.count(
        'NEXUS_BOUND_GIT: ${{ steps.trusted-tools.outputs.git_executable }}') == 4
    assert workflow.count('NEXUS_BOUND_REPOSITORY: ${{ github.workspace }}') == 3
    assert workflow.count(
        'NEXUS_BOUND_GIT_DIRECTORY: ${{ steps.trusted-tools.outputs.git_directory }}') == 3
    assert workflow.count(
        'NEXUS_BOUND_GIT_INDEX: ${{ steps.trusted-tools.outputs.git_index_file }}') == 3
    assert workflow.count(
        'NEXUS_BOUND_SOURCE_COMMIT: ${{ steps.source-binding.outputs.source_commit }}') >= 3
    assert workflow.count(
        'NEXUS_BOUND_SOURCE_TREE: ${{ steps.source-binding.outputs.source_tree }}') >= 3
    assert workflow.count('NEXUS_BOUND_WORKFLOW_REF: ${{ github.workflow_ref }}') == 3
    assert workflow.count('NEXUS_BOUND_WORKFLOW_SHA: ${{ github.workflow_sha }}') == 3
    attestation_steps = re.findall(
        r'(?ms)^      - name: (?:Attest clean reviewed source before packaging|'
        r'Create distribution checksum manifest|Validate exact installer upload set)\n'
        r'.*?(?=^      - name: |^      - uses: |\Z)',
        workflow,
    )
    assert len(attestation_steps) == 3
    for step in attestation_steps:
        assert (
            'NEXUS_BOUND_SOURCE_TREE: '
            '${{ steps.source-binding.outputs.source_tree }}'
        ) in step
    receipt_parse = (
        '$attestation = $attestationText | ConvertFrom-Json -ErrorAction Stop'
    )
    assert workflow.count(receipt_parse) == 3
    assert workflow.count("$attestation.mode -cne 'NEXUS_CLEAN_SOURCE_ATTESTATION'") == 3
    cleanup_positions = []
    start = 0
    while len(cleanup_positions) < 3:
        position = workflow.index(cache_cleanup, start)
        cleanup_positions.append(position)
        start = position + len(cache_cleanup)
    pre_package = workflow.index(source_attestation + ' --phase pre-package')
    package = workflow.index('name: Package standalone EXE')
    pre_distribution = workflow.index(source_attestation + ' --phase pre-distribution')
    manifest_create = workflow.index(
        'python -m nexus.artifact_manifest create --version $version --commit $sourceCommit '
        '--output release/artifact-manifest.json')
    pre_upload = workflow.index(source_attestation + ' --phase pre-upload')
    upload = workflow.index('name: Upload distribution with source and checksum manifest')
    assert all(cleanup < attestation for cleanup,attestation in zip(
        cleanup_positions,(pre_package,pre_distribution,pre_upload)))
    assert pre_package < package < pre_distribution < manifest_create < pre_upload < upload
    assert workflow.count(
        "if ($LASTEXITCODE -ne 0) { throw 'Tracked source attestation failed before") == 3
    assert './tools/windows_installer_smoke.ps1' in workflow
    assert 'name: Validate installer phase evidence\n        timeout-minutes: 1' in workflow
    assert 'python tools/windows_installer_phase_review.py --input' in workflow
    assert 'source_commit=$actual' in workflow
    assert '-SourceCommit $env:NEXUS_BOUND_SOURCE_COMMIT' in workflow
    assert '-StandaloneExecutable "$PWD/dist/NexusOperative.exe"' in workflow
    assert '--installer $installer --prior-installer $priorInstaller --expected-version $version' in workflow
    assert '--expected-source-commit $env:NEXUS_BOUND_SOURCE_COMMIT' in workflow
    assert 'installer-phase-review.json' in workflow
    assert 'Copy-Item "$env:RUNNER_TEMP/nexus-installer-evidence/installer-phase-review.json" release/installer-phase-review.json' in workflow
    assert 'python tools/windows_installer_result_review.py --input' in workflow
    assert '--phase-review "$env:RUNNER_TEMP/nexus-installer-evidence/installer-phase-review.json"' in workflow
    assert 'installer-result-review.json' in workflow
    assert 'standalone_executable_sha256' in (ROOT/'tools/windows_installer_smoke.ps1').read_text(encoding='utf-8')
    assert 'installed_executable_sha256' in (ROOT/'tools/windows_installer_smoke.ps1').read_text(encoding='utf-8')
    assert 'reinstalled_executable_sha256' in (ROOT/'tools/windows_installer_smoke.ps1').read_text(encoding='utf-8')
    assert 'python tools/windows_distribution_binding_review.py --phase-review' in workflow
    assert '--phase-review release/installer-phase-review.json' in workflow
    assert '--installer-result-review release/installer-result-review.json' in workflow
    assert '--artifact-manifest release/artifact-manifest.json' in workflow
    assert '--release-trial-evidence release/release-trial-evidence.json' in workflow
    assert '$distributionBinding.release_trial_evidence_sha256 -cne $releaseEvidenceVerification.report_sha256' in workflow
    assert 'Distribution evidence semantic receipt mismatch' in workflow
    assert '--expected-source-commit $env:NEXUS_BOUND_SOURCE_COMMIT' in workflow
    assert 'distribution-binding-review.json' in workflow
    phase_copy = workflow.index('Copy-Item "$env:RUNNER_TEMP/nexus-installer-evidence/installer-phase-review.json" release/installer-phase-review.json')
    manifest_create = workflow.index('python -m nexus.artifact_manifest create --version $version --commit $sourceCommit --output release/artifact-manifest.json')
    manifest_verify = workflow.index('python -m nexus.artifact_manifest verify release/artifact-manifest.json release', manifest_create)
    distribution_review = workflow.index('python tools/windows_distribution_binding_review.py --phase-review release/installer-phase-review.json')
    assert phase_copy < manifest_create < manifest_verify < distribution_review
    assert 'Copy-Item tools/windows_owner_profile_probe.ps1 release/windows-owner-profile-probe.ps1' in workflow
    assert 'Copy-Item tools/windows_owner_profile_review.py release/windows-owner-profile-review.py' in workflow
    assert 'release/windows-owner-profile-probe.ps1 release/windows-owner-profile-review.py' in workflow
    assert 'release/release-trial-evidence.json release/release-evidence-verification.json release/installer-phase-review.json release/installer-result-review.json release/windows-owner-profile-probe.ps1' in workflow
    assert 'release/installer-phase-review.json' in workflow
    assert 'Copy-Item "$env:RUNNER_TEMP/nexus-installer-evidence/installer-result-review.json" release/installer-result-review.json' in workflow
    assert 'Copy-Item "$env:RUNNER_TEMP/nexus-installer-evidence/distribution-binding-review.json" release/distribution-binding-review.json' in workflow
    envelope_create='python -m nexus.artifact_manifest create --version $version --commit $sourceCommit --output release/distribution-envelope.json release/artifact-manifest.json release/distribution-binding-review.json'
    envelope_verify='python -m nexus.artifact_manifest verify release/distribution-envelope.json release'
    assert envelope_create in workflow
    assert envelope_verify in workflow
    assert 'release/windows-owner-profile-probe.ps1' in workflow
    assert 'release/windows-owner-profile-review.py' in workflow
    assert workflow.index('python -m nexus.artifact_manifest verify') < workflow.index('python tools/windows_distribution_binding_review.py')
    assert workflow.index('python tools/windows_installer_phase_review.py') < workflow.index('python tools/windows_installer_result_review.py')
    assert workflow.index('python tools/windows_installer_result_review.py') < workflow.index('Copy-Item "$env:RUNNER_TEMP/nexus-installer-evidence/installer-result-review.json" release/installer-result-review.json')
    assert workflow.index('Copy-Item "$env:RUNNER_TEMP/nexus-installer-evidence/installer-result-review.json" release/installer-result-review.json') < workflow.index('python -m nexus.artifact_manifest create')
    assert workflow.index('python tools/windows_distribution_binding_review.py') < workflow.index('Copy-Item "$env:RUNNER_TEMP/nexus-installer-evidence/distribution-binding-review.json" release/distribution-binding-review.json')
    assert workflow.index('Copy-Item "$env:RUNNER_TEMP/nexus-installer-evidence/distribution-binding-review.json" release/distribution-binding-review.json') < workflow.index(envelope_create)
    assert workflow.index(envelope_create) < workflow.index(envelope_verify)
    exact_set='name: Validate exact installer upload set'
    assert exact_set in workflow
    assert "Get-ChildItem release -File -Filter 'NexusOperative-Setup-*.exe'" in workflow
    assert '$installers.Count -ne 1 -or $installers[0].FullName -cne $expected' in workflow
    assert workflow.index(envelope_verify) < workflow.index(exact_set)
    upload='name: Upload distribution with source and checksum manifest'
    exact_index=workflow.index(exact_set)
    upload_index=workflow.index(upload)
    final_inner=workflow.index('python -m nexus.artifact_manifest verify release/artifact-manifest.json release',exact_index)
    final_envelope=workflow.index('python -m nexus.artifact_manifest verify release/distribution-envelope.json release',exact_index)
    assert exact_index < final_inner < final_envelope < upload_index
    assert 'NexusOperative-Standalone-Windows' not in workflow
    assert 'name: Upload standalone EXE' not in workflow
    assert 'NexusOperative-Windows-Installer' not in workflow
    upload_blocks=re.findall(
        r'(?ms)^      - (?:name: [^\n]+\n        )?uses: actions/upload-artifact@[^\n]+\n.*?(?=^      - |\Z)',
        workflow,
    )
    executable_uploads=[
        block for block in upload_blocks
        if 'release/NexusOperative.exe' in block
        or 'release/NexusOperative-Setup-*.exe' in block
    ]
    assert len(executable_uploads)==1
    distribution_upload=executable_uploads[0]
    assert 'release/NexusOperative.exe' in distribution_upload
    assert 'release/NexusOperative-Setup-*.exe' in distribution_upload
    assert 'release/artifact-manifest.json' in distribution_upload
    assert 'release/distribution-binding-review.json' in distribution_upload
    assert 'release/distribution-envelope.json' in distribution_upload
    assert 'release/installer-result-review.json' in distribution_upload
    assert 'release/installer-phase-review.json' in distribution_upload
    assert 'name: Preserve installer acceptance evidence\n        if: always()' in workflow
    assert '${{ runner.temp }}/nexus-installer-evidence' in workflow
    assert workflow.count(PRIOR_RECOVERY_FIXTURE_COMMIT)==5
    assert '09bb7280cd2e654018d491db52e19660b2b8e180' not in workflow
    assert 'trusted terminal-clock' in workflow


def test_windows_workflow_persists_and_binds_release_evidence_verification_receipt():
    workflow = (ROOT / '.github/workflows/windows-release.yml').read_text(encoding='utf-8')
    receipt = 'release/release-evidence-verification.json'
    verifier = 'cmd.exe /d /s /c "python -m nexus.release_evidence release/release-trial-evidence.json --expected-version $version > release\\release-evidence-verification.json"'
    parse = '$releaseEvidenceVerification = Get-Content release/release-evidence-verification.json -Raw | ConvertFrom-Json -ErrorAction Stop'
    assert verifier in workflow
    assert parse in workflow
    assert 'Set-Content -LiteralPath release/release-evidence-verification.json' not in workflow
    assert workflow.index(verifier) < workflow.index(parse)
    manifest_line = next(line for line in workflow.splitlines()
        if 'artifact_manifest create' in line and '--output release/artifact-manifest.json' in line)
    assert receipt in manifest_line
    distribution_line = next(line for line in workflow.splitlines()
        if 'windows_distribution_binding_review.py' in line)
    assert f'--release-evidence-verification {receipt}' in distribution_line
    assert workflow.count(receipt) >= 4
    upload = workflow[workflow.index('name: Upload distribution with source and checksum manifest'):]
    assert receipt in upload

    owner_command = (ROOT / 'WINDOWS_ACCEPTANCE.md').read_text(encoding='utf-8')
    assert '--release-evidence-verification .\\release-evidence-verification.json' in owner_command


def test_owner_instructions_require_the_manifest_bound_installer_result_review():
    windows=(ROOT/'WINDOWS_ACCEPTANCE.md').read_text(encoding='utf-8')
    owner=(ROOT/'OWNER_PAPER_ACCEPTANCE.md').read_text(encoding='utf-8')
    for text in (windows,owner):
        assert 'installer-result-review.json' in text
        assert '--installer-result-review' in text
        assert 'release-trial-evidence.json' in text
        assert '--release-trial-evidence' in text
    assert 'For v0.340.459 or later' in owner
    assert '--distribution-envelope' in windows
    assert '--expected-source-commit' in windows
    assert '$expectedVersion = [string]$manifest.version' in windows
    assert '$expectedSourceCommit = [string]$manifest.source_commit' in windows
    assert '--expected-version $expectedVersion' in windows
    assert '--expected-source-commit $expectedSourceCommit' in windows
    assert '--expected-version 0.340.364' not in windows
    assert 'independently compare `$expectedSourceCommit`' in windows
    assert 'terminates the entire onefile process tree' not in windows
    assert 'attempts descendant cleanup' in windows


def test_preflight_blocks_broken_prior_asset_mapping_before_regression():
    from ops.package_preflight import check
    workflow = (ROOT / ".github/workflows/windows-release.yml").read_text()
    check(ROOT, workflow)
    with pytest.raises(ValueError, match="prior dashboard"):
        check(ROOT, workflow.replace('$priorDashboard;dashboard', 'dashboard;dashboard'))
    with pytest.raises(ValueError, match="packaging input"):
        check(ROOT / 'tests', workflow)
    for name in ("windows-release.yml", "research-safety-windows.yml"):
        policy = (ROOT / ".github/workflows" / name).read_text()
        assert policy.index("python -m ops.package_preflight") < policy.index("python -m pip install")
        assert "--durations=25" in policy


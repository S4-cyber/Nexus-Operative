"""Revalidate saved fixture results without replaying accounts or accessing IO."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from nexus import release_evidence as evidence


@pytest.fixture
def report(synthetic_forward_profile):
    # Reuse existing synthetic result data, explicitly rebinding test metadata.
    # This demonstrates why matching hashes alone are NOT execution attestation.
    value=json.loads((evidence.ROOT/('validation/release_trials_'+evidence.REVISION.replace('.','_')+'.json')).read_text())
    # Only the current forward fixture implements missing-cycle coverage.
    # This composite is deliberately test-only, never a new release receipt.
    value['profiles']['forward']=synthetic_forward_profile
    value['version']=evidence.REVISION;value['source_fingerprint']=evidence.source_digest(evidence.ROOT)
    return value


def encoded(value):return json.dumps(value,allow_nan=False).encode()


def test_complete_result_revalidates_without_mutation_and_emits_only_scope_metadata(report):
    before=copy.deepcopy(report);summary=evidence.verify(encoded(report))
    assert report==before and summary['passed'] and summary['profiles_verified']==len(evidence.PROFILES)
    assert summary['mode']=='VERIFIED_OFFLINE_EVIDENCE_ONLY'
    assert summary['source_fingerprint']==report['source_fingerprint']
    assert all(summary[k] is False for k in evidence.FLAGS)
    assert not {'profiles','environment','elapsed_seconds'}&summary.keys()


@pytest.mark.parametrize('expected_version',['0.1.0',True])
def test_package_expected_version_mismatch_is_rejected_before_report_validation(
        expected_version):
    with pytest.raises(ValueError,match='RELEASE_EVIDENCE_EXPECTED_VERSION'):
        evidence.verify(b'private-invalid-report',expected_version=expected_version)


@pytest.mark.parametrize('flag',evidence.FLAGS)
def test_no_root_authority_claim_can_pass(report,flag):
    report[flag]=True
    with pytest.raises(ValueError,match='RELEASE_EVIDENCE_AUTHORITY'):evidence.verify(encoded(report))


@pytest.mark.parametrize(('row_index','field','value'),[
    (0,'scope','BROKER_LIVE'),
    (0,'routes',[{'method':'POST','path':'/api/funding/transfer'}]),
    (0,'default','ON'),
    (0,'gates',['NONE']),
    (0,'reducing_exit_available_during_cut',True),
    (0,'automatic_resume',0),
    (0,'learned_policy_promotion',0),
    (0,'broker_connected',0),
    (0,'reducing_exit_available_during_cut',0),
    (2,'reducing_exit_available_during_cut',1),
])
def test_saved_authority_declarations_must_match_current_source_contract(
        report,row_index,field,value):
    report['profiles']['http']['authority_inventory']['authorities'][row_index][field]=value
    with pytest.raises(ValueError,match='RELEASE_EVIDENCE_PROFILE_FAILED'):
        evidence.verify(encoded(report))


def test_saved_nested_offline_authority_promotion_fails_closed(report):
    report['profiles']['activity']['review']['activity_normalization'][
        'live_orders_enabled']=True
    with pytest.raises(ValueError,match='^RELEASE_EVIDENCE_PROFILE_FAILED$'):
        evidence.verify(encoded(report))


@pytest.mark.parametrize('change,code',[
    ('version','VERSION'),('source','SOURCE_MISMATCH'),('missing','PROFILES'),('extra','PROFILES'),
    ('nested','PROFILE_FAILED'),('passed','RESULT'),('fingerprint_bool','FINGERPRINT'),('unknown','SHAPE'),
    ('timing_bool','TIMINGS'),('timing_huge','TIMINGS'),('metadata','METADATA')])
def test_stale_incomplete_or_falsely_successful_evidence_is_rejected(report,change,code):
    if change=='version':report['version']='0.1.0'
    if change=='source':report['source_fingerprint']['sha256']='0'*64
    if change=='missing':report['profiles'].pop('forward')
    if change=='extra':report['profiles']['private-extra']={}
    if change=='nested':report['profiles']['forward']['rounds']=19
    if change=='passed':report['passed']=1
    if change=='fingerprint_bool':report['source_fingerprint']['files']=True
    if change=='unknown':report['private-extra']='do not echo'
    if change=='timing_bool':report['elapsed_seconds']['forward']=True
    if change=='timing_huge':report['elapsed_seconds']['forward']=10**400
    if change=='metadata':report['environment']['private-extra']='do not echo'
    with pytest.raises(ValueError,match='RELEASE_EVIDENCE_'+code):evidence.verify(encoded(report))


def test_saved_recovery_component_rejects_unknown_private_key(report):
    report['profiles']['pacing']['resolved_unknown_post_recovery'][
        'private_extension']='do not retain'
    with pytest.raises(ValueError,match='RELEASE_EVIDENCE_PROFILE_FAILED'):
        evidence.verify(encoded(report))


def test_saved_emergency_final_cross_check_is_mandatory(report):
    report['profiles']['http']['emergency_final_cross_check'][
        'single_halt_command']=False
    with pytest.raises(ValueError,match='RELEASE_EVIDENCE_PROFILE_FAILED'):
        evidence.verify(encoded(report))


@pytest.mark.parametrize('raw',[b'',b'{}',b'[]',b'{"passed":true,"passed":false}',b'{"x":NaN}',b'{"x":1e999}',b'\xff',b'['*2000+b']'*2000])
def test_strict_json_and_shape_fail_with_fixed_codes(raw):
    with pytest.raises(ValueError,match='^RELEASE_EVIDENCE_'):evidence.verify(raw)


def test_size_bound_precedes_json_parse(monkeypatch):
    monkeypatch.setattr(evidence,'MAX_BYTES',16)
    with pytest.raises(ValueError,match='RELEASE_EVIDENCE_SIZE'):evidence.verify(b'x'*17)


def test_source_change_during_validation_is_not_certified(report,monkeypatch):
    before=report['source_fingerprint'];calls=[]
    def digest(_):
        calls.append(True)
        return before if len(calls)==1 else dict(before,sha256='0'*64)
    monkeypatch.setattr(evidence,'source_digest',digest)
    with pytest.raises(ValueError,match='RELEASE_EVIDENCE_SOURCE_CHANGED'):evidence.verify(encoded(report))


def test_cli_valid_and_invalid_reports_have_private_fixed_output_and_no_data_writes(report,tmp_path):
    path=tmp_path/'report.json';path.write_bytes(encoded(report));before=path.read_bytes()
    env={**os.environ,'NEXUS_PORTABLE_DATA':str(tmp_path/'unused-account')}
    command=[sys.executable,'-m','nexus.release_evidence',str(path)]
    result=subprocess.run(command,env=env,capture_output=True,text=True,timeout=10)
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout)['mode']=='VERIFIED_OFFLINE_EVIDENCE_ONLY'
    assert path.read_bytes()==before and not (tmp_path/'unused-account').exists()
    mismatch=command+['--expected-version','0.1.0']
    result=subprocess.run(mismatch,env=env,capture_output=True,text=True,timeout=10)
    assert result.returncode==2 and result.stdout.strip()=='RELEASE_EVIDENCE_FAILED'
    assert not result.stderr and path.read_bytes()==before
    path.write_text('{"private":"do-not-echo"}')
    result=subprocess.run(command,env=env,capture_output=True,text=True,timeout=10)
    assert result.returncode==2 and result.stdout.strip()=='RELEASE_EVIDENCE_FAILED' and not result.stderr
    assert set(tmp_path.iterdir())=={path}


def test_report_file_must_be_bounded_regular_and_not_a_leaf_symlink(tmp_path,monkeypatch):
    path=tmp_path/'large';path.write_bytes(b'x'*17);monkeypatch.setattr(evidence,'MAX_BYTES',16)
    with pytest.raises(ValueError,match='RELEASE_EVIDENCE_FILE'):evidence._read(path)
    if os.name!='nt':
        link=tmp_path/'link';link.symlink_to(path)
        with pytest.raises(ValueError,match='RELEASE_EVIDENCE_FILE'):evidence._read(link)
        fifo=tmp_path/'fifo';os.mkfifo(fifo)
        with pytest.raises(ValueError,match='RELEASE_EVIDENCE_FILE'):evidence._read(fifo)


def test_report_file_hardlink_is_rejected(tmp_path):
    path=tmp_path/'report.json';path.write_bytes(b'{}')
    os.link(path,tmp_path/'retained-report.json')
    with pytest.raises(ValueError,match='^RELEASE_EVIDENCE_FILE$'):
        evidence._read(path)


@pytest.mark.skipif(os.name == "nt", reason="Windows denies renaming the open parent")
def test_report_parent_replacement_during_read_is_rejected(tmp_path,monkeypatch):
    root=tmp_path/'public';root.mkdir();path=root/'report.json'
    path.write_bytes(b'reviewed report')
    retired=tmp_path/'retired';real_fstat=evidence.os.fstat;swapped=False
    def replace_parent(descriptor):
        nonlocal swapped
        observed=real_fstat(descriptor)
        if not swapped:
            swapped=True;root.rename(retired);root.mkdir()
            path.write_bytes(b'unreviewed replacement')
        return observed
    monkeypatch.setattr(evidence.os,'fstat',replace_parent)
    with pytest.raises(ValueError,match='^RELEASE_EVIDENCE_FILE_CHANGED$'):
        evidence._read(path)
    assert path.read_bytes()==b'unreviewed replacement'


def test_report_final_public_identity_change_is_rejected(tmp_path, monkeypatch):
    path = tmp_path / "report.json"
    path.write_bytes(b"reviewed report")
    real_lstat = type(path).lstat
    calls = 0

    class ChangedStat:
        def __init__(self, original):
            self.original = original

        def __getattr__(self, name):
            if name == "st_ino":
                return self.original.st_ino + 1
            return getattr(self.original, name)

    def changed_final_identity(self):
        nonlocal calls
        observed = real_lstat(self)
        calls += 1
        return ChangedStat(observed) if calls == 2 else observed

    monkeypatch.setattr(type(path), "lstat", changed_final_identity)
    with pytest.raises(ValueError, match="^RELEASE_EVIDENCE_FILE_CHANGED$"):
        evidence._read(path)

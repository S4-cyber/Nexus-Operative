"""Actual local HTTP acceptance and rejection of falsely successful evidence."""
import builtins
import copy
import io
import os
import subprocess
import sys
import json
import stat
from urllib.error import HTTPError, URLError

import pytest
from nexus import release_trials as trials

HTTP_TRIAL_SUBPROCESS_TIMEOUT_SECONDS = 120


class _JSONResponse:
    def __init__(self, body, *, headers=None):
        self._body = io.BytesIO(body)
        self.headers = {
            'Content-Type':'application/json; charset=utf-8',
            'Cache-Control':'no-store',
            **(headers or {}),
        }

    def read(self, size):
        return self._body.read(size)


def test_http_trial_json_response_accepts_bounded_strict_json():
    response = _JSONResponse(b'{"status":"STOPPED","rows":[1,true,null]}')

    assert trials._http_trial_json_response(response) == {
        'status':'STOPPED','rows':[1,True,None]}


@pytest.mark.parametrize(('body','headers','code'),(
    (b'{"outer":{"value":1,"value":2}}',{},'DUPLICATE_KEY'),
    (b'{"value":NaN}',{},'NONFINITE_NUMBER'),
    (b'{"value":Infinity}',{},'NONFINITE_NUMBER'),
    (b'{"value":-Infinity}',{},'NONFINITE_NUMBER'),
    (b'{"private":"\xff"}',{},'UTF8'),
    (b'{"first":1}{"second":2}',{},'JSON'),
    (b'['*65+b'0'+b']'*65,{},'DEPTH'),
    (b'{}',{'Content-Type':'text/plain'},'CONTENT_TYPE'),
    (b'{}',{'Cache-Control':'private'},'CACHE_POLICY'),
))
def test_http_trial_json_response_rejects_untrusted_evidence(
        body,headers,code):
    response = _JSONResponse(body,headers=headers)

    with pytest.raises(trials.ReleaseTrialError,match=(
            '^RELEASE_TRIAL_HTTP_RESPONSE_'+code+'$')) as caught:
        trials._http_trial_json_response(response)

    assert 'private' not in str(caught.value).lower()


def test_http_trial_json_response_rejects_streamed_body_above_limit():
    body = b'"' + b'a' * trials.HTTP_TRIAL_JSON_MAX_BYTES + b'"'

    with pytest.raises(trials.ReleaseTrialError,match=
            '^RELEASE_TRIAL_HTTP_RESPONSE_TOO_LARGE$'):
        trials._http_trial_json_response(_JSONResponse(body))


@pytest.mark.parametrize('content_length',(
    str(2 * 1024 * 1024 + 1),'invalid','-1','9'*5000))
def test_http_trial_json_response_rejects_invalid_declared_length(
        content_length):
    response = _JSONResponse(b'{}',headers={'Content-Length':content_length})

    with pytest.raises(trials.ReleaseTrialError,match=
            '^RELEASE_TRIAL_HTTP_RESPONSE_CONTENT_LENGTH$'):
        trials._http_trial_json_response(response)


class _ResettingBody:
    error = ConnectionResetError

    def read(self, size):
        raise self.error('fixture reset after response headers')


@pytest.mark.parametrize('error', [ConnectionAbortedError, ConnectionResetError])
def test_http_trial_tolerates_reset_only_for_precredential_denial(error):
    body = _ResettingBody(); body.error = error
    assert trials._http_trial_response_body(
        body,tolerate_precredential_denial_reset=True) == b'{}'
    body = _ResettingBody(); body.error = error
    with pytest.raises(error):
        trials._http_trial_response_body(body)


class _AbortThenDeny:
    def __init__(self, error=ConnectionAbortedError):
        self.error = error
        self.requests = []

    def open(self, request, timeout):
        self.requests.append((request, timeout))
        if len(self.requests) == 1:
            raise self.error('fixture aborted before response headers')
        raise HTTPError(request.full_url, 403, 'denied',
            {'Cache-Control':'no-store'}, io.BytesIO(b'{"detail":"LOCAL_PAPER_PORTAL_REQUIRED"}'))


@pytest.mark.parametrize('error', [ConnectionAbortedError, ConnectionResetError])
def test_http_trial_reprobes_only_scoped_precredential_denial(error):
    from urllib.request import Request
    request = Request('http://127.0.0.1:1/private', data=b'secretless-fixture', method='POST')
    probe = Request(request.full_url, data=b'', method='POST')
    opener = _AbortThenDeny(error)
    response = trials._http_trial_open(opener, request, timeout=15,
        precredential_denial_probe=probe)
    assert response.code == 403 and response.headers['Cache-Control'] == 'no-store'
    assert [row[0].data for row in opener.requests] == [b'secretless-fixture', b'']
    assert [row[1] for row in opener.requests] == [15, 15]


@pytest.mark.parametrize('error', [ConnectionAbortedError, ConnectionResetError])
def test_http_trial_never_reprobes_unscoped_request(error):
    from urllib.request import Request
    opener = _AbortThenDeny(error)
    request = Request('http://127.0.0.1:1/private', data=b'ordinary-request', method='POST')
    with pytest.raises(error):
        trials._http_trial_open(opener, request, timeout=15)
    assert len(opener.requests) == 1


def test_http_phase_emits_only_allowlisted_code_and_preserves_typed_failure():
    private='C:/private/account.sqlite3 SECRET_MUST_NOT_ESCAPE'
    def failed():raise OSError(private)
    with pytest.raises(trials.ReleaseTrialError,
            match='^RELEASE_TRIAL_HTTP_ENDPOINT_TRIAL_READINESS_FAILED$') as caught:
        trials._http_phase('ENDPOINT_TRIAL_READINESS',failed)
    assert private not in str(caught.value)
    def typed():raise trials.ReleaseTrialError('RELEASE_TRIAL_HTTP_STATUS')
    with pytest.raises(trials.ReleaseTrialError,match='^RELEASE_TRIAL_HTTP_STATUS$'):
        trials._http_phase('PACING',typed)


@pytest.mark.parametrize(('error','category'),(
    (HTTPError('http://127.0.0.1/private',403,'private response',{},None),
        'HTTP_403'),
    (HTTPError('http://127.0.0.1/private',503,'private response',{},None),
        'HTTP_503'),
    (HTTPError('http://127.0.0.1/private',399,'private response',{},None),
        'HTTP_ERROR'),
    (HTTPError('http://127.0.0.1/private',600,'private response',{},None),
        'HTTP_ERROR'),
    (TimeoutError('private timeout'),'TIMEOUT'),
    (ConnectionAbortedError('private abort'),'CONNECTION_ABORTED'),
    (ConnectionResetError('private reset'),'CONNECTION_RESET'),
    (ConnectionRefusedError('private refusal'),'CONNECTION_REFUSED'),
    (URLError(TimeoutError('private wrapped timeout')),'TIMEOUT'),
    (URLError(ConnectionAbortedError('private wrapped abort')),
        'CONNECTION_ABORTED'),
    (URLError(ConnectionResetError('private wrapped reset')),
        'CONNECTION_RESET'),
    (URLError(ConnectionRefusedError('private wrapped refusal')),
        'CONNECTION_REFUSED'),
    (URLError('private URL transport'),'URL_ERROR'),
    (json.JSONDecodeError('private JSON detail','private body',0),'INVALID_JSON'),
))
def test_http_phase_classifies_reviewed_failures_without_exposing_details(
        error,category):
    private='private'
    def failed():raise error

    with pytest.raises(trials.ReleaseTrialError,match=(
            '^RELEASE_TRIAL_HTTP_ENDPOINT_STATUS_'+category+'_FAILED$')) as caught:
        trials._http_phase('ENDPOINT_STATUS',failed)

    assert private not in str(caught.value).lower()


def test_http_phase_rejects_unreviewed_diagnostic_label_before_operation():
    called=[]
    with pytest.raises(trials.ReleaseTrialError,
            match='^RELEASE_TRIAL_HTTP_PHASE_CONFIGURATION$'):
        trials._http_phase('PRIVATE_PATH',lambda:called.append(True))
    assert called == []


def test_paper_tools_phase_preserves_only_reviewed_fixed_substage_code():
    def reviewed():
        raise ValueError('PACKAGED_PAPER_TOOLS_PROVIDER_BUDGET_RECOVERY')
    with pytest.raises(trials.ReleaseTrialError, match=
            '^RELEASE_TRIAL_HTTP_PACKAGED_PAPER_TOOLS_PROVIDER_BUDGET_RECOVERY$'):
        trials._paper_tools_phase(reviewed)

    private='PACKAGED_PAPER_TOOLS_PRIVATE_PATH_OR_SECRET'
    def unreviewed():
        raise ValueError(private)
    with pytest.raises(ValueError,match=private):
        trials._paper_tools_phase(unreviewed)


def test_real_http_process_starts_stopped_without_data_credentials_or_external_io(tmp_path):
    env = {**os.environ, 'NEXUS_PORTABLE_DATA': str(tmp_path)}
    code = 'import json; from nexus.release_trials import _http_trial; print(json.dumps(_http_trial()))'
    # This child runs the complete real-loopback profile and all packaged
    # paper-tool source commands. Keep it bounded but allow loaded Windows CI
    # substantially more process-startup time than the individual operations.
    child = subprocess.run(
        [sys.executable,'-c',code],env=env,capture_output=True,text=True,
        timeout=HTTP_TRIAL_SUBPROCESS_TIMEOUT_SECONDS)
    assert child.returncode == 0, child.stderr
    report = json.loads(child.stdout)
    assert report['passed'] and report['graceful_shutdown'] and report['startup_engine_stopped']
    assert report['private_lifecycle_stop_worker']
    assert report['lifecycle_stop_scope'] == 'DEDICATED_APPLICATION_LIFECYCLE_WORKER'
    assert report['shutdown_fence_order'] == list(trials.APPLICATION_STOP_FENCE_ORDER)
    assert report['external_connections'] == report['credential_operations'] == report['startup_data_files'] == 0
    assert report['transport'] == 'REAL_LOOPBACK_TCP_HTTP'
    assert report['untrusted_host_rejected'] and report['cross_origin_rejected'] and report['api_no_store']
    assert report['strict_http_response_admission'] is True
    assert not report['proxy_headers_trusted']
    assert all(report['first_run_defaults'][key] is True for key in trials.FIRST_RUN_HTTP_CHECKS)
    for field in ('default_data_not_created','private_files_unchanged','invalid_command_denied','provider_history_review_checked','provider_history_profile_confusion_denied'):
        altered=copy.deepcopy(report);altered['paper_tools_source'][field]=False
        with pytest.raises(trials.ReleaseTrialError,match='HTTP_PAPER_TOOLS'):trials._validate('http',altered)
    rejected=json.loads(json.dumps(report));rejected['first_run_defaults']['saved_off_preserved']=False
    with pytest.raises(trials.ReleaseTrialError,match='HTTP_FIRST_RUN_DEFAULTS'):trials._validate('http',rejected)
    rejected=copy.deepcopy(report);rejected['private_lifecycle_stop_worker']=False
    with pytest.raises(trials.ReleaseTrialError,match='HTTP_LIFECYCLE'):trials._validate('http',rejected)
    rejected=copy.deepcopy(report)
    rejected['shutdown_fence_order'][0:2]=reversed(rejected['shutdown_fence_order'][0:2])
    with pytest.raises(trials.ReleaseTrialError,match='HTTP_STOP_FENCE'):trials._validate('http',rejected)
    pacing = report['paper_pacing']
    assert all(pacing[k] is True for k in trials.PAPER_HTTP_CHECKS)
    assert pacing['injected_get_requests'] == 5
    assert pacing['actual_vault_access'] is pacing['actual_broker_access'] is False
    assert pacing['ready_for_routing'] is pacing['live_orders_enabled'] is False
    assert pacing['money_movement_enabled'] is pacing['release_approved'] is False
    emergency_cli=report['emergency_cli_process_control']
    from nexus.emergency_cut_tool import (
        CLI_PROCESS_CONTROL_AUTHORITY_FLAGS,CLI_PROCESS_CONTROL_CHECKS,
        CLI_PROCESS_CONTROL_PUBLIC_KEYS)
    assert frozenset(emergency_cli)==CLI_PROCESS_CONTROL_PUBLIC_KEYS
    assert emergency_cli['passed'] is True
    assert all(emergency_cli[key] is True for key in CLI_PROCESS_CONTROL_CHECKS)
    assert all(emergency_cli[key] is False
        for key in CLI_PROCESS_CONTROL_AUTHORITY_FLAGS)
    sources=report['derivative_source_status']
    assert sources['mode']=='READ_ONLY_DERIVATIVE_EVENT_SOURCE_STATUS'
    assert sources['provider_requests_performed']==0
    assert sources['continuous_feed'] is False
    assert sources['development_cadence_is_production_feed_cadence'] is False
    assert [row['source'] for row in sources['sources']]==[
        'CFTC_COT','CFTC_SWAPS','CBOE_OPTIONS','CME_FUTURES',
        'CME_RATE_EXPECTATIONS','DERIBIT_PUBLIC','KALSHI_PUBLIC',
        'POLYMARKET_PUBLIC']
    assert all(row['status']==row['freshness']=='UNAVAILABLE' and
        row['last_observed_at'] is None for row in sources['sources'])
    council=report['derivative_council_receipt']
    assert council['schema']=='nexus.derivative-event-council-receipt.v1'
    assert council['status']=='VALIDATED_RESEARCH_ONLY'
    assert council['source_ids']==['KALSHI_PUBLIC','POLYMARKET_PUBLIC']
    assert council['observation_count']==council['source_count']==2
    assert council['evidence_sha256']==(
        '33c12a5c49976395bd8f9f76b2aef429e6bd9d69bad302067a5aabd69092d132')
    assert 'observations' not in council
    scope_denial=report['derivative_council_scope_denial']
    assert frozenset(scope_denial)==trials.DERIVATIVE_COUNCIL_RECEIPT_KEYS
    assert scope_denial['status']=='REVIEW_REQUIRED'
    assert scope_denial['reasons']==['OBSERVATION_SCOPE_MISMATCH']
    assert scope_denial['validated_research_signal'] is False
    assert scope_denial['evidence_sha256'] is None
    contradiction_denial=report['derivative_council_contradiction_denial']
    assert frozenset(contradiction_denial)==trials.DERIVATIVE_COUNCIL_RECEIPT_KEYS
    assert contradiction_denial['status']=='REVIEW_REQUIRED'
    assert contradiction_denial['reasons']==[
        'CONTRADICTORY_QUOTE_INTERVALS']
    assert contradiction_denial['validated_research_signal'] is False
    assert contradiction_denial['evidence_sha256'] is None
    replay_denial=report['derivative_replay_stale_denial']
    assert frozenset(replay_denial)==trials.DERIVATIVE_REPLAY_REVIEW_KEYS
    assert replay_denial['status']=='REJECTED'
    assert replay_denial['reasons']==['UNACCEPTED_OBSERVATION']
    assert replay_denial['observation_count']==3
    assert replay_denial['training_count']==1
    assert replay_denial['evaluation_count']==2
    assert replay_denial['dataset_sha256'] is None
    assert replay_denial['accepted_for_research_replay'] is False
    revision_denial=report['derivative_replay_revision_denial']
    assert frozenset(revision_denial)==trials.DERIVATIVE_REPLAY_REVIEW_KEYS
    assert revision_denial['status']=='REJECTED'
    assert revision_denial['reasons']==['INVALID_REVISION_SEQUENCE']
    assert revision_denial['observation_count']==5
    assert revision_denial['training_count']==2
    assert revision_denial['evaluation_count']==3
    assert revision_denial['dataset_sha256'] is None
    assert revision_denial['accepted_for_research_replay'] is False
    missing_initial_denial=report['derivative_replay_missing_initial_denial']
    assert frozenset(missing_initial_denial)==trials.DERIVATIVE_REPLAY_REVIEW_KEYS
    assert missing_initial_denial['status']=='REJECTED'
    assert missing_initial_denial['reasons']==['INVALID_REVISION_SEQUENCE']
    assert missing_initial_denial['observation_count']==4
    assert missing_initial_denial['training_count']==2
    assert missing_initial_denial['evaluation_count']==2
    assert missing_initial_denial['dataset_sha256'] is None
    assert missing_initial_denial['accepted_for_research_replay'] is False
    verification=report['derivative_council_verification']
    assert verification['status']=='VERIFIED_RESEARCH_ONLY'
    assert verification['council_receipt_verified'] is True
    assert verification['evidence_sha256']==council['evidence_sha256']
    assert verification['receipt_sha256']==(
        'ea32f3fe443024a738aafa518087723936a7a26c62aed8118238b5e8ea5fc772')
    for receipt in (sources,council,scope_denial,contradiction_denial,
                    replay_denial,revision_denial,missing_initial_denial,
                    verification):
        assert all(receipt[key] is False for key in (
            'operator_signal_enabled','paper_orders_enabled',
            'live_orders_enabled','event_wagering_enabled',
            'money_movement_enabled','execution_authority','release_approved'))
    altered=copy.deepcopy(report)
    altered['derivative_source_status']['private_extension']=True
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_SOURCE_STATUS_SCHEMA'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_source_status']['sources'][0]['status']='CURRENT'
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_SOURCE_STATUS_SCOPE'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_council_receipt']['evidence_sha256']='0'*64
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_COUNCIL_RECEIPT'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_council_receipt']['live_orders_enabled']=True
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_COUNCIL_AUTHORITY'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_council_receipt']['observations']=[]
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_COUNCIL_RECEIPT'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_council_contradiction_denial'][
        'evidence_sha256']='0'*64
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_CONTRADICTION_DENIAL'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_council_contradiction_denial'][
        'event_wagering_enabled']=True
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_CONTRADICTION_DENIAL_AUTHORITY'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_replay_stale_denial']['dataset_sha256']='0'*64
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_REPLAY_STALE_DENIAL'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_replay_stale_denial']['paper_orders_enabled']=True
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_REPLAY_STALE_DENIAL_AUTHORITY'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_replay_revision_denial']['dataset_sha256']='0'*64
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_REPLAY_REVISION_DENIAL'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_replay_revision_denial']['event_wagering_enabled']=True
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_REPLAY_REVISION_DENIAL_AUTHORITY'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_replay_missing_initial_denial'][
        'dataset_sha256']='0'*64
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_REPLAY_MISSING_INITIAL_DENIAL'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_replay_missing_initial_denial'][
        'paper_orders_enabled']=True
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_REPLAY_MISSING_INITIAL_DENIAL_AUTHORITY'):
        trials._validate('http',altered)
    for field,value in (
            ('source_count',True),
            ('provider_requests_performed',False)):
        altered=copy.deepcopy(report)
        altered['derivative_replay_missing_initial_denial'][field]=value
        with pytest.raises(trials.ReleaseTrialError,
                match='HTTP_DERIVATIVE_REPLAY_MISSING_INITIAL_DENIAL'):
            trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_council_verification']['private_extension']=True
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_COUNCIL_VERIFICATION'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_council_verification']['receipt_sha256']='f'*64
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_COUNCIL_VERIFICATION'):
        trials._validate('http',altered)
    altered=copy.deepcopy(report)
    altered['derivative_council_verification']['event_wagering_enabled']=True
    with pytest.raises(trials.ReleaseTrialError,
            match='HTTP_DERIVATIVE_VERIFICATION_AUTHORITY'):
        trials._validate('http',altered)


def http_report():
    from pathlib import Path
    from nexus.release_roadmap import REVISION
    return json.loads((Path(__file__).resolve().parents[1]/'validation'/
        ('release_trials_'+REVISION.replace('.', '_')+'.json')).read_text())['profiles']['http']


def test_saved_http_evidence_binds_derivative_council_receipts():
    report=http_report()
    assert report['strict_http_response_admission'] is True
    sources=report['derivative_source_status']
    assert frozenset(sources)==trials.DERIVATIVE_SOURCE_STATUS_KEYS
    assert [row['source'] for row in sources['sources']]==list(
        trials.DERIVATIVE_SOURCE_IDS)
    assert all(row['status']==row['freshness']=='UNAVAILABLE'
        for row in sources['sources'])
    council=report['derivative_council_receipt']
    scope_denial=report['derivative_council_scope_denial']
    contradiction_denial=report['derivative_council_contradiction_denial']
    replay_denial=report['derivative_replay_stale_denial']
    verification=report['derivative_council_verification']
    assert frozenset(council)==trials.DERIVATIVE_COUNCIL_RECEIPT_KEYS
    assert frozenset(scope_denial)==trials.DERIVATIVE_COUNCIL_RECEIPT_KEYS
    assert scope_denial['status']=='REVIEW_REQUIRED'
    assert scope_denial['reasons']==['OBSERVATION_SCOPE_MISMATCH']
    assert scope_denial['evidence_sha256'] is None
    assert scope_denial['validated_research_signal'] is False
    assert frozenset(contradiction_denial)==trials.DERIVATIVE_COUNCIL_RECEIPT_KEYS
    assert contradiction_denial['status']=='REVIEW_REQUIRED'
    assert contradiction_denial['reasons']==[
        'CONTRADICTORY_QUOTE_INTERVALS']
    assert contradiction_denial['evidence_sha256'] is None
    assert contradiction_denial['validated_research_signal'] is False
    assert frozenset(replay_denial)==trials.DERIVATIVE_REPLAY_REVIEW_KEYS
    assert replay_denial['status']=='REJECTED'
    assert replay_denial['reasons']==['UNACCEPTED_OBSERVATION']
    assert replay_denial['dataset_sha256'] is None
    assert replay_denial['accepted_for_research_replay'] is False
    assert frozenset(verification)==trials.DERIVATIVE_COUNCIL_VERIFICATION_KEYS
    assert council['evidence_sha256']==trials.DERIVATIVE_COUNCIL_EVIDENCE_SHA256
    assert verification['receipt_sha256']==trials.DERIVATIVE_COUNCIL_RECEIPT_SHA256
    assert verification['evidence_sha256']==council['evidence_sha256']
    assert 'observations' not in council
    for receipt in (sources,council,scope_denial,contradiction_denial,
                    replay_denial,verification):
        assert all(receipt[key] is False
            for key in trials.DERIVATIVE_AUTHORITY_FLAGS)


def test_saved_http_evidence_binds_derivative_revision_chronology_denial():
    denial=http_report()['derivative_replay_revision_denial']
    assert frozenset(denial)==trials.DERIVATIVE_REPLAY_REVIEW_KEYS
    assert denial['status']=='REJECTED'
    assert denial['reasons']==['INVALID_REVISION_SEQUENCE']
    assert denial['observation_count']==5
    assert denial['training_count']==2
    assert denial['evaluation_count']==3
    assert denial['dataset_sha256'] is None
    assert denial['accepted_for_research_replay'] is False
    assert all(denial[key] is False
        for key in trials.DERIVATIVE_AUTHORITY_FLAGS)


def test_saved_http_evidence_binds_derivative_missing_initial_denial():
    denial=http_report()['derivative_replay_missing_initial_denial']
    assert frozenset(denial)==trials.DERIVATIVE_REPLAY_REVIEW_KEYS
    assert denial['status']=='REJECTED'
    assert denial['reasons']==['INVALID_REVISION_SEQUENCE']
    assert denial['observation_count']==4
    assert denial['training_count']==2
    assert denial['evaluation_count']==2
    assert denial['dataset_sha256'] is None
    assert denial['accepted_for_research_replay'] is False
    assert all(denial[key] is False
        for key in trials.DERIVATIVE_AUTHORITY_FLAGS)


def test_http_validation_requires_strict_response_admission():
    report=http_report();report['strict_http_response_admission']=False
    with pytest.raises(ValueError,match='HTTP_RESPONSE_ADMISSION'):
        trials._validate('http',report)


def test_saved_http_evidence_binds_emergency_cli_process_control():
    from nexus.emergency_cut_tool import (
        CLI_PROCESS_CONTROL_AUTHORITY_FLAGS,CLI_PROCESS_CONTROL_CHECKS,
        CLI_PROCESS_CONTROL_PUBLIC_KEYS)
    emergency_cli=http_report()['emergency_cli_process_control']
    assert type(emergency_cli) is dict
    assert frozenset(emergency_cli)==CLI_PROCESS_CONTROL_PUBLIC_KEYS
    assert emergency_cli['passed'] is True
    assert all(emergency_cli[key] is True for key in CLI_PROCESS_CONTROL_CHECKS)
    assert all(emergency_cli[key] is False
        for key in CLI_PROCESS_CONTROL_AUTHORITY_FLAGS)


def test_saved_http_evidence_binds_emergency_final_cross_check():
    from nexus.emergency_cut_tool import (
        FINAL_CROSS_CHECK_AUTHORITY_FLAGS,FINAL_CROSS_CHECK_CHECKS,
        FINAL_CROSS_CHECK_PUBLIC_KEYS)
    result=http_report()['emergency_final_cross_check']
    assert type(result) is dict
    assert frozenset(result)==FINAL_CROSS_CHECK_PUBLIC_KEYS
    assert result['source']=='TEMPORARY_EMERGENCY_FINAL_CROSS_CHECK_FIXTURE'
    assert result['passed'] is True
    assert all(result[key] is True for key in FINAL_CROSS_CHECK_CHECKS)
    assert all(result[key] is False for key in FINAL_CROSS_CHECK_AUTHORITY_FLAGS)


@pytest.mark.parametrize('key',(
    'final_cross_check_verified','single_halt_command',
    'cold_halt_replayed','canonical_latch_present',
    'stale_reset_clear_rejected',
    'priority_keyboard_interrupt_cut_preserved',
    'priority_system_exit_cut_preserved'))
def test_http_validation_rejects_missing_emergency_final_cross_check(key):
    report=http_report();report['emergency_final_cross_check'][key]=False
    with pytest.raises(ValueError,match='HTTP_EMERGENCY_FINAL_CROSS_CHECK'):
        trials._validate('http',report)


def test_http_validation_rejects_emergency_final_cross_check_authority():
    report=http_report()
    report['emergency_final_cross_check']['actual_provider_access']=True
    with pytest.raises(ValueError,match='HTTP_EMERGENCY_FINAL_CROSS_CHECK_AUTHORITY'):
        trials._validate('http',report)


@pytest.mark.parametrize('key',(
    'emergency_cli_system_exit_zero_failed_closed',
    'launcher_system_exit_zero_failed_closed',
    'launcher_import_failure_failed_closed',
    'process_control_group_boundary_safe'))
def test_http_validation_rejects_missing_emergency_cli_treatment(key):
    report=http_report();report['emergency_cli_process_control'][key]=False
    with pytest.raises(ValueError,match='HTTP_EMERGENCY_CLI_PROCESS_CONTROL'):
        trials._validate('http',report)


def test_http_validation_rejects_emergency_cli_schema_and_authority():
    report=http_report()
    report['emergency_cli_process_control']['private_extension']=True
    with pytest.raises(ValueError,match='HTTP_EMERGENCY_CLI_PROCESS_CONTROL'):
        trials._validate('http',report)
    report=http_report()
    report['emergency_cli_process_control']['emergency_cut_confirmed']=True
    with pytest.raises(ValueError,match='HTTP_EMERGENCY_CLI_AUTHORITY'):
        trials._validate('http',report)


@pytest.mark.parametrize('field', trials.PAPER_HTTP_CHECKS)
def test_http_acceptance_requires_every_paper_pacing_fence(field):
    result = http_report()
    result['paper_pacing'][field] = False
    with pytest.raises(ValueError, match='HTTP_PAPER_FENCES'): trials._validate('http', result)


@pytest.mark.parametrize('field', ['actual_vault_access','actual_broker_access','ready_for_routing',
    'live_orders_enabled','money_movement_enabled','release_approved'])
def test_http_paper_fixtures_cannot_claim_actual_provider_or_financial_authority(field):
    result = http_report()
    result['paper_pacing'][field] = True
    with pytest.raises(ValueError, match='HTTP_PAPER_AUTHORITY'): trials._validate('http', result)


@pytest.mark.parametrize('value', [True, 4, 6, '5'])
def test_http_paper_evidence_requires_exact_injected_request_count(value):
    result = http_report()
    result['paper_pacing']['injected_get_requests'] = value
    with pytest.raises(ValueError, match='HTTP_PAPER_SCOPE'): trials._validate('http', result)


def test_http_paper_evidence_cannot_be_missing_or_relabelled_as_broker_io():
    result = http_report(); result.pop('paper_pacing')
    with pytest.raises(KeyError): trials._validate('http', result)
    result = http_report(); result['paper_pacing']['scope'] = 'ACTUAL_BROKER'
    with pytest.raises(ValueError, match='HTTP_PAPER_SCOPE'): trials._validate('http', result)


def test_http_trial_readiness_requires_local_owner_quiescence_check():
    result=http_report();result['trial_readiness_owner_quiescence_checked']=False
    with pytest.raises(ValueError,match='HTTP_TRIAL_READINESS_READ'):
        trials._validate('http',result)


def test_http_trial_readiness_binds_exchange_admission_capacity_review():
    result=http_report()
    assert result['trial_readiness_exchange_admission_capacity_checked'] is True
    result['trial_readiness_exchange_admission_capacity_checked']=False
    with pytest.raises(ValueError,match='HTTP_TRIAL_READINESS_READ'):
        trials._validate('http',result)


def test_saved_http_evidence_binds_trial_readiness_halt_capacity_consistency():
    result=http_report()
    fixture=result['trial_readiness_halt_capacity_consistency']
    assert frozenset(fixture)==trials.TRIAL_READINESS_CONSISTENCY_PUBLIC_KEYS
    assert fixture['passed'] is True
    assert all(fixture[key] is True
        for key in trials.TRIAL_READINESS_CONSISTENCY_CHECKS)
    assert all(fixture[key] is False
        for key in trials.TRIAL_READINESS_CONSISTENCY_AUTHORITY_FLAGS)

    fixture['contradictory_halted_intake_rejected']=False
    with pytest.raises(ValueError,
            match='HTTP_TRIAL_READINESS_CONSISTENCY_CHECKS'):
        trials._validate('http',result)


def test_saved_http_evidence_rejects_trial_readiness_consistency_extension():
    result=http_report()
    result['trial_readiness_halt_capacity_consistency'][
        'private_extension']=True

    with pytest.raises(ValueError,
            match='HTTP_TRIAL_READINESS_CONSISTENCY_SCHEMA'):
        trials._validate('http',result)


def test_trial_readiness_halt_capacity_consistency_fixture_is_read_only(tmp_path):
    root=tmp_path/'unused'
    report=trials._trial_readiness_halt_capacity_consistency(root)

    assert frozenset(report)==trials.TRIAL_READINESS_CONSISTENCY_PUBLIC_KEYS
    assert report['passed'] is True
    assert all(report[key] is True
        for key in trials.TRIAL_READINESS_CONSISTENCY_CHECKS)
    assert all(report[key] is False
        for key in trials.TRIAL_READINESS_CONSISTENCY_AUTHORITY_FLAGS)
    assert report['independent_emergency_cut_blocks_trial_room'] is True
    assert report['cut_publication_during_review_blocks_trial_room'] is True
    assert report['generation_publication_after_scan_close_detected'] is True
    assert not root.exists()


@pytest.mark.parametrize(('field','value','code'),(
    ('contradictory_halted_intake_rejected',False,
        'HTTP_TRIAL_READINESS_CONSISTENCY_CHECKS'),
    ('actual_provider_access',True,
        'HTTP_TRIAL_READINESS_CONSISTENCY_AUTHORITY'),
    ('passed',1,'HTTP_TRIAL_READINESS_CONSISTENCY_SCOPE'),
))
def test_trial_readiness_halt_capacity_consistency_validator_fails_closed(
        tmp_path,field,value,code):
    report=trials._trial_readiness_halt_capacity_consistency(tmp_path/'unused')
    report[field]=value

    with pytest.raises(trials.ReleaseTrialError,
            match='^RELEASE_TRIAL_'+code+'$'):
        trials._validate_trial_readiness_halt_capacity_consistency(report)


def test_trial_readiness_halt_capacity_consistency_validator_rejects_schema(
        tmp_path):
    report=trials._trial_readiness_halt_capacity_consistency(tmp_path/'unused')
    report['private_extension']=True

    with pytest.raises(trials.ReleaseTrialError,
            match='^RELEASE_TRIAL_HTTP_TRIAL_READINESS_CONSISTENCY_SCHEMA$'):
        trials._validate_trial_readiness_halt_capacity_consistency(report)


def test_http_authority_inventory_rejects_unknown_mutation_and_authority_claim():
    result=http_report()
    result['authority_inventory']['mutating_routes'].append(dict(
        method='POST',path='/api/funding/transfer',
        authority_class='BANK_TRANSFER',capability='BANK_TRANSFER'))
    result['authority_inventory']['mutating_route_count']+=1
    with pytest.raises(ValueError,match='HTTP_AUTHORITY_INVENTORY_SCHEMA'):
        trials._validate('http',result)
    result=http_report()
    result['authority_inventory']['bank_transfer_route_present']=True
    with pytest.raises(ValueError,match='HTTP_AUTHORITY_DENIALS'):
        trials._validate('http',result)


def test_http_authority_inventory_consumes_exact_route_classification():
    result=http_report()
    result['authority_inventory']['mutating_routes'][0]['capability']='BROKER_ORDRE'
    with pytest.raises(ValueError,match='HTTP_AUTHORITY_MUTATING_ROUTES'):
        trials._validate('http',result)
    result=http_report();result['authority_inventory']['unconsumed']=True
    with pytest.raises(ValueError,match='HTTP_AUTHORITY_INVENTORY_SCHEMA'):
        trials._validate('http',result)


@pytest.mark.parametrize('mutation',[
    lambda rows:rows.pop(),
    lambda rows:rows[0].update(capability='BROKER_LIVE_ORDER_POST'),
    lambda rows:rows[0].update(app_route_bound=True),
    lambda rows:rows[0].update(automatic_resume=True),
    lambda rows:rows[0].update(release_approved=True),
])
def test_http_authority_inventory_consumes_exact_external_transports(mutation):
    result=http_report();rows=result['authority_inventory']['external_transport_boundaries']
    mutation(rows)
    with pytest.raises(ValueError,match='HTTP_AUTHORITY_EXTERNAL_TRANSPORTS'):
        trials._validate('http',result)


@pytest.mark.parametrize(('field','value'),[
    ('broker_order_transport_present',False),('ai_advisory_transport_present',False),
    ('bank_transfer_transport_present',True),('cloud_control_transport_present',True),
])
def test_http_authority_transport_presence_cannot_be_hidden_or_promoted(field,value):
    result=http_report();result['authority_inventory'][field]=value
    code=('HTTP_AUTHORITY_DENIALS' if value is True else
        'HTTP_AUTHORITY_EXTERNAL_TRANSPORTS')
    with pytest.raises(ValueError,match=code):trials._validate('http',result)


@pytest.mark.parametrize(('host_os','native_checked','tool_invocations'), [
    ('WINDOWS_NT',False,17),
    ('WINDOWS_NT',True,16),
    ('NON_WINDOWS',True,16),
    ('NON_WINDOWS',False,17),
    ('UNKNOWN',False,16),
])
def test_http_paper_tool_platform_scope_must_be_self_consistent(host_os,native_checked,tool_invocations):
    result=http_report();tools=result['paper_tools_source']
    tools.update(host_os=host_os,native_windows_storage_fault_checked=native_checked,
        tool_invocations=tool_invocations)
    with pytest.raises(ValueError,match='HTTP_PAPER_TOOLS'):trials._validate('http',result)


@pytest.mark.parametrize('profile', trials.PROFILES)
def test_zero_exit_or_generic_success_cannot_certify_a_trial(profile):
    # Incomplete profile results must not turn a green child exit into acceptance.
    with pytest.raises((ValueError, KeyError)): trials._validate(profile, {})


@pytest.mark.parametrize('name', ['broker_connected','live_orders_enabled','release_approved','application_accounts_changed'])
def test_declared_authority_or_user_data_mutation_rejects_report(name):
    with pytest.raises(ValueError,match='UNEXPECTED_AUTHORITY'):
        trials._validate('operations', {'passed':True,'cycles':24,'buy_fills':24,'sell_fills':24,'tier_vetoes':24,
            'history_deleted':False,'old_id_deduplicated':True,name:True})


def test_multi_epoch_order_offload_metrics_are_mandatory():
    result=trials._execute('operations');trials._validate('operations',result)
    offload=result['order_physical_offload']
    for field,value in (('multi_epoch_generations',3),('multi_epoch_orders',47),
                        ('multi_epoch_retired_id_fingerprint_count',47),
                        ('multi_epoch_max_live_commands',5),('multi_epoch_max_source_commands',100)):
        changed={**result,'order_physical_offload':{**offload,field:value}}
        with pytest.raises(ValueError,match='ORDER_OFFLOAD_MULTI_EPOCH'):
            trials._validate('operations',changed)


# The mutation tests below validate copies of real synthetic trial output.
# Build each sample within this pytest process and never cache it on disk.
# Producer tests and offline release trials still execute independently.
@pytest.fixture(scope="module")
def _operations_source():
    return trials._execute("operations")


@pytest.fixture
def operations_sample(_operations_source):
    return copy.deepcopy(_operations_source)


def test_schema_samples_isolate_nested_mutations(
        _operations_source, operations_sample):
    operations_sample['local_advisory_acceptance'].clear()
    assert _operations_source['local_advisory_acceptance']['accepted_reviews'] == 15


def test_pacing_samples_isolate_nested_mutations(_pacing_source, pacing_sample):
    pacing_sample['owner_scope_durability'].clear()
    assert _pacing_source['owner_scope_durability']['platform_scope']
    pacing_sample['typed_operations'].clear()
    pacing_sample['owner_acquisition_cleanup'].clear()
    pacing_sample['bounded_recovery_crash_drill']['cases'].clear()
    trials._validate('pacing', _pacing_source)


def test_operations_profile_requires_local_advisory_acceptance(operations_sample):
    result=operations_sample;trials._validate('operations',result)
    advisory=result['local_advisory_acceptance']
    required_checks=('model_manifest_pinned','model_receipt_zero_authority',
        'all_specialist_roles_reviewed','attempts_one_through_three_reviewed',
        'request_scope_digest_bound','response_replay_rejected',
        'attempt_four_rejected','review_attempt_four_rejected','halt_denied',
        'review_halt_denied','consent_denied','review_consent_denied',
        'source_hold_requires_abstain','responses_zero_authority',
        'disposable_directory_unchanged')
    required_flags=('model_validated','independently_verified',
        'execution_authority','paper_orders_enabled','live_orders_enabled',
        'broker_connected','release_approved')
    required=frozenset(('source','passed','specialist_roles',
        'accepted_reviews','maximum_attempt','synthetic_weight_files',
        'limitations',*required_checks,*required_flags))
    assert type(advisory) is dict and frozenset(advisory)==required
    assert all(advisory[key] is True for key in required_checks)
    assert all(advisory[key] is False for key in required_flags)
    assert advisory['specialist_roles']==5
    assert advisory['accepted_reviews']==15
    assert advisory['maximum_attempt']==3


@pytest.mark.parametrize(('path','value','code'), [
    (('extra',),True,'LOCAL_ADVISORY_ACCEPTANCE_SCHEMA'),
    (('attempt_four_rejected',),False,'LOCAL_ADVISORY_ACCEPTANCE'),
    (('execution_authority',),True,'LOCAL_ADVISORY_ACCEPTANCE_AUTHORITY'),
    (('accepted_reviews',),14,'LOCAL_ADVISORY_ACCEPTANCE_COUNTS'),
    (('maximum_attempt',),4,'LOCAL_ADVISORY_ACCEPTANCE_COUNTS'),
    (('limitations',),'broader','LOCAL_ADVISORY_ACCEPTANCE_SCOPE'),
])
def test_operations_profile_rejects_local_advisory_acceptance_mutation(
        path,value,code, operations_sample):
    result=operations_sample
    result['local_advisory_acceptance'][path[0]]=value
    with pytest.raises(ValueError,match=code):
        trials._validate('operations',result)


def test_operations_profile_does_not_trust_producer_schema_constants(monkeypatch, operations_sample):
    import nexus.local_advisory_acceptance as producer
    result=operations_sample
    result['local_advisory_acceptance'].pop('response_replay_rejected')
    result['local_advisory_acceptance'].pop('release_approved')
    monkeypatch.setattr(producer,'CHECKS',())
    monkeypatch.setattr(producer,'FLAGS',())
    monkeypatch.setattr(producer,'PUBLIC_KEYS',frozenset(
        result['local_advisory_acceptance']))
    with pytest.raises(ValueError,match='LOCAL_ADVISORY_ACCEPTANCE_SCHEMA'):
        trials._validate('operations',result)


def test_operations_trial_consumes_exact_durable_scope():
    result=trials._execute('operations');trials._validate('operations',result)
    class ReportMapping(dict):pass
    for changed,code in ((dict(result,unconsumed=True),'OPERATION_PROFILE_SCHEMA'),
        (ReportMapping(result),'OPERATION_PROFILE_SCHEMA')):
        with pytest.raises(ValueError,match=code):trials._validate('operations',changed)
    offload=result['order_physical_offload']
    changed={**result,'order_physical_offload':{**offload,'unconsumed':True}}
    with pytest.raises(ValueError,match='ORDER_OFFLOAD_SCHEMA'):
        trials._validate('operations',changed)
    changed={**result,'order_physical_offload':ReportMapping(offload)}
    with pytest.raises(ValueError,match='ORDER_OFFLOAD_SCHEMA'):
        trials._validate('operations',changed)
    for field,value,code in (('mode','BROKER_OPERATION_DRILL','OPERATION_SCOPE'),
        ('limitations','broader','OPERATION_SCOPE'),('cycles',True,'OPERATION_COUNTS'),
        ('archive_batches',23,'OPERATION_COUNTS'),('archived_orders',47,'OPERATION_COUNTS'),
        ('retained_commands',265,'OPERATION_COUNTS'),
        ('portfolio_reconciled',1,'OPERATION_RECOVERY')):
        changed={**result,field:value}
        with pytest.raises(ValueError,match=code):trials._validate('operations',changed)
    for field,value,code in (('source','PROVIDER_ORDER_OFFLOAD','ORDER_OFFLOAD'),
        ('copy_verified',1,'ORDER_OFFLOAD'),
        ('multi_epoch_generations',True,'ORDER_OFFLOAD_MULTI_EPOCH'),
        ('multi_epoch_max_source_commands',54,'ORDER_OFFLOAD_MULTI_EPOCH'),
        ('legacy_baseline_retired_id_fingerprint_count',1,'ORDER_OFFLOAD_MULTI_EPOCH'),
        ('broker_connected',0,'ORDER_OFFLOAD_AUTHORITY')):
        changed={**result,'order_physical_offload':{**offload,field:value}}
        with pytest.raises(ValueError,match=code):trials._validate('operations',changed)


def test_capacity_trial_consumes_exact_bounded_scope():
    result=trials._execute('capacity');trials._validate('capacity',result)
    class ReportMapping(dict):pass
    for changed,code in ((dict(result,unconsumed=True),'CAPACITY_PROFILE_SCHEMA'),
        (ReportMapping(result),'CAPACITY_PROFILE_SCHEMA')):
        with pytest.raises(ValueError,match=code):trials._validate('capacity',changed)
    cases=[]
    changed=copy.deepcopy(result);changed['treatments']=tuple(changed['treatments'])
    cases.append((changed,'CAPACITY_TREATMENT_SCHEMA'))
    changed=copy.deepcopy(result);changed['treatments'][0]['unconsumed']=True
    cases.append((changed,'CAPACITY_TREATMENT_SCHEMA'))
    changed=copy.deepcopy(result);changed['treatments'][0]=ReportMapping(changed['treatments'][0])
    cases.append((changed,'CAPACITY_TREATMENT_SCHEMA'))
    changed=copy.deepcopy(result);changed['treatments'][0]['cycles']=True
    cases.append((changed,'CAPACITY_TREATMENT_SCOPE'))
    changed=copy.deepcopy(result);changed['treatments'][0]['recovery_diagnostics']['extra']=0
    cases.append((changed,'CAPACITY_RECOVERY_SCOPE'))
    changed=copy.deepcopy(result);changed['treatments'][0]['commit_return_latency']['p50_ms']=0
    cases.append((changed,'CAPACITY_TREATMENT_TIMING'))
    changed=copy.deepcopy(result);changed['burst_treatment']['unconsumed']=True
    cases.append((changed,'CAPACITY_BURST_SCHEMA'))
    changed=copy.deepcopy(result);changed['atomic_burst_treatment']['atomic_order_transactions']=False
    cases.append((changed,'CAPACITY_BURST_SCOPE'))
    changed=copy.deepcopy(result);changed['burst_treatment']['admitted']=True
    cases.append((changed,'CAPACITY_BURST_COUNTS'))
    changed=copy.deepcopy(result);changed['burst_treatment']['queue_wait_latency']['p99_ms']=float('inf')
    cases.append((changed,'CAPACITY_BURST_TIMING'))
    changed=copy.deepcopy(result);changed['burst_treatment']['timing_attestation']['extra']=0
    cases.append((changed,'CAPACITY_BURST_TIMING_ATTESTATION'))
    changed=copy.deepcopy(result);changed['burst_treatment']['timing_attestation']['clock_samples']+=1
    cases.append((changed,'CAPACITY_BURST_TIMING_ATTESTATION'))
    changed=copy.deepcopy(result);changed['atomic_burst_treatment']['timing_attestation']['throughput_claimed']=True
    cases.append((changed,'CAPACITY_BURST_TIMING_ATTESTATION'))
    changed=copy.deepcopy(result);changed['burst_treatment']['timing_attestation']['window_elapsed_ms']=float('inf')
    cases.append((changed,'CAPACITY_BURST_TIMING_ATTESTATION'))
    changed=copy.deepcopy(result);changed['burst_treatment']['durable_capacity']['extra']=0
    cases.append((changed,'CAPACITY_BURST_RESERVE_SCHEMA'))
    changed=copy.deepcopy(result);changed['burst_treatment']['durable_capacity']['control_commands_reserved']=1000
    cases.append((changed,'CAPACITY_BURST_RESERVE_BOUNDS'))
    changed=copy.deepcopy(result);changed['burst_treatment']['capacity_bounds_verified']=1
    cases.append((changed,'CAPACITY_BURST_SCOPE'))
    changed=copy.deepcopy(result);changed['execution_quality']['unconsumed']=True
    cases.append((changed,'EXECUTION_QUALITY_SCHEMA'))
    changed=copy.deepcopy(result);changed['execution_quality']['passed']=1
    cases.append((changed,'EXECUTION_QUALITY'))
    changed=copy.deepcopy(result);changed['paper_execution_quality']=ReportMapping(changed['paper_execution_quality'])
    cases.append((changed,'PAPER_EXECUTION_QUALITY_SCHEMA'))
    changed=copy.deepcopy(result);changed['paper_execution_quality']['broker_connected']=0
    cases.append((changed,'PAPER_EXECUTION_QUALITY_AUTHORITY'))
    for changed,code in cases:
        with pytest.raises(ValueError,match=code):trials._validate('capacity',changed)


def test_source_fingerprint_tracks_source_test_and_workflow_changes(tmp_path):
    for name in ('nexus','tests','tools','ops','.github/workflows','dashboard','installer'):
        (tmp_path/name).mkdir(parents=True)
    for name in ('pyproject.toml','dashboard/portal_preview.html','installer/NexusOperative.iss','nexus/core.py',
                 'tests/test_core.py','tools/installer.ps1','ops/inventory.mjs',
                 '.github/workflows/test.yml','.github/workflows/authority.yaml'):
        (tmp_path/name).write_text('original')
    original = trials.source_digest(tmp_path)
    (tmp_path/'report.json').write_text('generated output')
    assert trials.source_digest(tmp_path) == original
    for name in ('nexus/core.py','tests/test_core.py','tools/installer.ps1','ops/inventory.mjs',
                 '.github/workflows/test.yml','.github/workflows/authority.yaml'):
        (tmp_path/name).write_text('changed')
        assert trials.source_digest(tmp_path) != original
        (tmp_path/name).write_text('original')


def test_source_fingerprint_is_stable_across_git_checkout_line_endings(tmp_path):
    lf=tmp_path/'lf';crlf=tmp_path/'crlf'
    for root in (lf,crlf):
        for name in ('nexus','tests','tools','ops','.github/workflows','dashboard','installer'):
            (root/name).mkdir(parents=True)
    names=('pyproject.toml','dashboard/portal_preview.html','installer/NexusOperative.iss',
        'nexus/core.py','tests/test_core.py','tools/installer.ps1','ops/inventory.mjs',
        '.github/workflows/test.yml','.github/workflows/authority.yaml')
    for name in names:
        (lf/name).write_bytes(b'first\nsecond\n')
        (crlf/name).write_bytes(b'first\r\nsecond\r\n')
    assert trials.source_digest(lf)==trials.source_digest(crlf)
    (crlf/'nexus/core.py').write_bytes(b'first\rsecond\r\n')
    assert trials.source_digest(lf)!=trials.source_digest(crlf)


def test_source_fingerprint_rejects_symlinked_input(tmp_path):
    for name in ('nexus','tests','tools','ops','.github/workflows','dashboard','installer'):
        (tmp_path/name).mkdir(parents=True)
    for name in ('pyproject.toml','dashboard/portal_preview.html','installer/NexusOperative.iss',
                 'tests/test_core.py','tools/installer.ps1','ops/inventory.mjs','.github/workflows/test.yml'):
        (tmp_path/name).write_text('reviewed')
    external=tmp_path.parent/'external-source.py';external.write_text('outside reviewed tree')
    try:(tmp_path/'nexus/core.py').symlink_to(external)
    except OSError:pytest.skip('file symlink unavailable')
    with pytest.raises(ValueError,match='RELEASE_SOURCE_FILE_INVALID'):
        trials.source_digest(tmp_path)


def test_nonzero_child_failure_is_sanitized_and_never_reported_as_passed(monkeypatch):
    monkeypatch.setattr(trials.subprocess,'run',lambda *a,**k: subprocess.CompletedProcess(a,1,'','SECRET_MUST_NOT_ESCAPE'))
    with pytest.raises(ValueError,match='FORWARD_CHILD_FAILED') as error: trials.run()
    assert 'SECRET' not in str(error.value)


@pytest.mark.parametrize('stderr', [
    ('private path\nnexus.release_trials.ReleaseTrialError: '
     'RELEASE_TRIAL_POST_ACTIVITY_REVIEW_FENCES\n'
     'ValueError: RELEASE_TRIAL_SECRET_MUST_NOT_ESCAPE'),
    (b'private \xff path\r\nnexus.release_trials.ReleaseTrialError: '
     b'RELEASE_TRIAL_POST_ACTIVITY_REVIEW_FENCES\r\n'
     b'ValueError: RELEASE_TRIAL_SECRET_MUST_NOT_ESCAPE'),
])
def test_nonzero_child_preserves_only_nested_fixed_failure_code(
        monkeypatch, stderr):
    child = subprocess.CompletedProcess([], 1, 'PRIVATE_STDOUT', stderr)
    monkeypatch.setattr(trials.subprocess, 'run', lambda *a, **k: child)
    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_POST_ACTIVITY_REVIEW_FENCES$') as error:
        trials.run()
    assert 'PRIVATE' not in str(error.value) and 'SECRET' not in str(error.value)


def test_release_trial_failure_diagnostics_allow_only_fixed_codes():
    assert trials._safe_failure_code(trials.ReleaseTrialError('RELEASE_TRIAL_ACTIVITY_ACCEPTANCE_CHILD_FAILED')) == \
        'RELEASE_TRIAL_ACTIVITY_ACCEPTANCE_CHILD_FAILED'
    for error in (ValueError('RELEASE_TRIAL_SECRET_MUST_NOT_ESCAPE'), OSError('C:/private/account.sqlite3'),
                  KeyError('credential-name')):
        assert trials._safe_failure_code(error) == 'RELEASE_TRIAL_INTERNAL_ERROR'


def test_fixture_boundary_replaces_private_exception_with_static_code():
    private_error = OSError('C:/private/account.sqlite3 SECRET_MUST_NOT_ESCAPE')

    def fail():
        raise private_error

    with pytest.raises(trials.ReleaseTrialError,
            match='^RELEASE_TRIAL_RECONCILIATION_ACCEPTANCE_TRANSPORT_MATRIX_FIXTURE$') as error:
        trials._fixture_boundary(
            'RECONCILIATION_ACCEPTANCE_TRANSPORT_MATRIX_FIXTURE', fail)
    assert 'PRIVATE' not in str(error.value)
    assert 'SECRET' not in str(error.value)
    assert error.value.__cause__ is None
    assert error.value.__context__ is None


@pytest.mark.parametrize('signal_type', [KeyboardInterrupt, SystemExit])
def test_fixture_boundary_preserves_process_control(signal_type):
    signal = signal_type('exact process control object')

    def stop():
        raise signal

    with pytest.raises(signal_type) as observed:
        trials._fixture_boundary(
            'RECONCILIATION_ACCEPTANCE_TRANSPORT_MATRIX_FIXTURE', stop)
    assert observed.value is signal


def test_reconciliation_execute_reports_exact_failing_fixture_boundary(monkeypatch):
    from nexus import paper_account_evidence_review
    from nexus import paper_account_response_review
    from nexus import paper_activity_response_review
    from nexus import paper_provider_post_fee_reference_review
    from nexus import paper_provider_post_known_fee_reserve_review
    from nexus import paper_provider_post_reconciliation_review
    from nexus import paper_reconciliation_acceptance
    from nexus import paper_response_bundle_review
    from nexus import paper_transport_uncertainty_matrix

    for module in (paper_reconciliation_acceptance,
                   paper_account_evidence_review,
                   paper_account_response_review,
                   paper_activity_response_review,
                   paper_response_bundle_review,
                   paper_provider_post_reconciliation_review,
                   paper_provider_post_fee_reference_review,
                   paper_provider_post_known_fee_reserve_review):
        monkeypatch.setattr(module, 'fixture_report', lambda: {})

    def fail():
        raise OSError('D:/private/retained-evidence.sqlite3')

    monkeypatch.setattr(paper_transport_uncertainty_matrix, 'fixture_report', fail)
    with pytest.raises(trials.ReleaseTrialError,
            match='^RELEASE_TRIAL_RECONCILIATION_ACCEPTANCE_TRANSPORT_MATRIX_FIXTURE$') as error:
        trials._execute('reconciliation_acceptance')
    assert error.value.__cause__ is None
    assert error.value.__context__ is None


def test_release_trial_timeout_is_profile_specific_and_sanitized(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs['timeout'], stderr='SECRET_MUST_NOT_ESCAPE')
    monkeypatch.setattr(trials.subprocess, 'run', timeout)
    with pytest.raises(ValueError, match='^RELEASE_TRIAL_FORWARD_CHILD_TIMEOUT$') as error:
        trials.run()
    assert 'SECRET' not in str(error.value)


@pytest.mark.parametrize(('system','profile','expected'), [
    ('Linux','reconciliation_acceptance',240),
    ('Windows','forward',240),
    ('Windows','reconciliation_acceptance',600),
])
def test_release_trial_timeout_has_bounded_windows_reconciliation_headroom(
        monkeypatch, system, profile, expected):
    monkeypatch.setattr(trials.platform, 'system', lambda: system)
    assert trials._profile_timeout_seconds(profile) == expected


def test_windows_reconciliation_timeout_uses_headroom_and_sanitized_code(
        monkeypatch):
    observed = []

    def timeout(*args, **kwargs):
        observed.append(kwargs['timeout'])
        raise subprocess.TimeoutExpired(
            args[0], kwargs['timeout'], stderr='SECRET_MUST_NOT_ESCAPE')

    monkeypatch.setattr(trials, 'PROFILES', ('reconciliation_acceptance',))
    monkeypatch.setattr(trials.platform, 'system', lambda: 'Windows')
    monkeypatch.setattr(trials.subprocess, 'run', timeout)
    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_RECONCILIATION_ACCEPTANCE_CHILD_TIMEOUT$') as error:
        trials.run()
    assert observed == [600]
    assert 'SECRET' not in str(error.value)
    assert error.value.__cause__ is None
    assert error.value.__context__ is None


def test_malformed_child_json_does_not_survive_exception_context(monkeypatch):
    attempts = []

    def malformed(*args, **kwargs):
        attempts.append((args, kwargs))
        return subprocess.CompletedProcess(
            args[0], 0, stdout='{"private":"SECRET_MUST_NOT_ESCAPE"',
            stderr='')

    monkeypatch.setattr(trials, 'PROFILES', ('activity',))
    monkeypatch.setattr(trials, 'source_digest',
        lambda _root: {'files': 1, 'sha256': '0'*64})
    monkeypatch.setattr(trials.subprocess, 'run', malformed)

    with pytest.raises(trials.ReleaseTrialError,
            match='^RELEASE_TRIAL_INVALID_CHILD_REPORT$') as error:
        trials.run()

    assert len(attempts) == 1
    assert error.value.__cause__ is None
    assert error.value.__context__ is None


def test_invalid_child_utf8_does_not_escape_raw_bytes(monkeypatch):
    attempts = []

    def malformed(*args, **kwargs):
        attempts.append((args, kwargs))
        return subprocess.CompletedProcess(
            args[0], 0, stdout=b'\xffSECRET_MUST_NOT_ESCAPE', stderr=b'')

    monkeypatch.setattr(trials, 'PROFILES', ('activity',))
    monkeypatch.setattr(trials, 'source_digest',
        lambda _root: {'files': 1, 'sha256': '0'*64})
    monkeypatch.setattr(trials.subprocess, 'run', malformed)

    with pytest.raises(trials.ReleaseTrialError,
            match='^RELEASE_TRIAL_INVALID_CHILD_REPORT$') as error:
        trials.run()

    assert len(attempts) == 1
    assert error.value.__cause__ is None
    assert error.value.__context__ is None


@pytest.mark.parametrize('expected_version',['0.1.0',True])
def test_expected_version_mismatch_fails_before_source_or_profiles(
        monkeypatch,expected_version):
    monkeypatch.setattr(trials,'source_digest',
        lambda _root:pytest.fail('version mismatch must precede source reads'))
    with pytest.raises(trials.ReleaseTrialError,
            match='^RELEASE_TRIAL_VERSION_MISMATCH$'):
        trials.run(expected_version=expected_version)


@pytest.mark.parametrize(('error','expected'), [
    (trials.ReleaseTrialError('RELEASE_TRIAL_ACTIVITY_ACCEPTANCE_CHILD_FAILED'),
     'Release trials failed: RELEASE_TRIAL_ACTIVITY_ACCEPTANCE_CHILD_FAILED\n'),
    (OSError('C:/private/account.sqlite3 SECRET_MUST_NOT_ESCAPE'),
     'Release trials failed: RELEASE_TRIAL_INTERNAL_ERROR\n'),
])
def test_release_trial_cli_emits_only_sanitized_failure_codes(monkeypatch, capsys, error, expected):
    monkeypatch.setattr(trials, 'run', lambda **_kwargs: (_ for _ in ()).throw(error))
    monkeypatch.setattr(sys, 'argv', ['release_trials'])
    with pytest.raises(SystemExit) as stopped:
        trials.main()
    assert stopped.value.code == 1 and capsys.readouterr().err == expected


@pytest.mark.parametrize('existing_kind',['file','symlink'])
def test_release_trial_output_never_overwrites_an_existing_path(
        tmp_path, monkeypatch, capsys, existing_kind):
    output=tmp_path/'release-report.json';target=tmp_path/'retained-private-evidence.json'
    target.write_text('retained')
    if existing_kind=='file':output.write_text('existing')
    else:
        try:output.symlink_to(target)
        except OSError:pytest.skip('file symlink unavailable')
    monkeypatch.setattr(trials,'run',lambda **_kwargs:{'passed':True})
    monkeypatch.setattr(sys,'argv',['release_trials','--output',str(output)])
    with pytest.raises(SystemExit) as stopped:trials.main()
    assert stopped.value.code==1
    assert capsys.readouterr().err=='Release trials failed: RELEASE_TRIAL_INTERNAL_ERROR\n'
    assert target.read_text()=='retained'
    if existing_kind=='file':assert output.read_text()=='existing'


def test_release_trial_output_is_restrictive_and_synced(tmp_path, monkeypatch):
    output=tmp_path/'release-report.json';synced=[];original=trials.os.fsync
    def track(descriptor):
        mode=os.fstat(descriptor).st_mode
        synced.append('directory' if stat.S_ISDIR(mode) else 'file')
        return original(descriptor)
    monkeypatch.setattr(trials.os,'fsync',track)
    trials._write_output(output,'{"passed": true}\n')
    expected=['file'] if os.name=='nt' else ['file','directory']
    assert output.read_text()=='{"passed": true}\n' and synced==expected
    if os.name!='nt':assert output.stat().st_mode & 0o777==0o600


def test_release_trial_output_rejects_symlinked_parent(tmp_path):
    actual=tmp_path/'actual';actual.mkdir()
    alias=tmp_path/'alias'
    try:alias.symlink_to(actual,target_is_directory=True)
    except OSError:pytest.skip('directory symlink unavailable')
    with pytest.raises(OSError):
        trials._write_output(alias/'release-report.json','{"passed": true}\n')
    assert not (actual/'release-report.json').exists()


@pytest.mark.skipif(os.name=='nt',reason='POSIX descriptor-relative create')
def test_release_trial_output_parent_swap_before_leaf_create_is_not_acknowledged(
        tmp_path, monkeypatch):
    public=tmp_path/'public';public.mkdir();retired=tmp_path/'retired'
    output=public/'release-report.json';replacement=[]
    original=trials.os.open
    def swap(value,flags,*args,**kwargs):
        if kwargs.get('dir_fd') is not None and not replacement:
            public.rename(retired);public.mkdir();replacement.append(True)
        return original(value,flags,*args,**kwargs)
    monkeypatch.setattr(trials.os,'open',swap)
    with pytest.raises(OSError):
        trials._write_output(output,'{"passed": true}\n')
    assert replacement==[True] and not output.exists()
    assert list(public.iterdir())==[]


@pytest.mark.skipif(os.name=='nt',reason='POSIX parent-directory fsync')
def test_release_trial_output_parent_swap_after_file_sync_is_not_acknowledged(
        tmp_path, monkeypatch):
    public=tmp_path/'public';public.mkdir();retired=tmp_path/'retired'
    output=public/'release-report.json';replacement=[]
    original=trials.os.fsync
    def swap(descriptor):
        result=original(descriptor)
        if stat.S_ISREG(os.fstat(descriptor).st_mode) and not replacement:
            public.rename(retired);public.mkdir();replacement.append(True)
        return result
    monkeypatch.setattr(trials.os,'fsync',swap)
    with pytest.raises(OSError):
        trials._write_output(output,'{"passed": true}\n')
    assert replacement==[True] and not output.exists()
    assert (retired/'release-report.json').read_text()=='{"passed": true}\n'


@pytest.mark.skipif(os.name=='nt',reason='POSIX parent-directory descriptor')
def test_release_trial_output_rejects_substituted_parent_descriptor(
        tmp_path, monkeypatch):
    public=tmp_path/'public';public.mkdir();foreign=tmp_path/'foreign';foreign.mkdir()
    output=public/'release-report.json';original=trials.os.open
    def substitute(value,flags,*args,**kwargs):
        if flags & getattr(os,'O_DIRECTORY',0):
            return original(foreign,flags,*args,**kwargs)
        return original(value,flags,*args,**kwargs)
    monkeypatch.setattr(trials.os,'open',substitute)
    with pytest.raises(OSError):
        trials._write_output(output,'{"passed": true}\n')
    assert not output.exists() and list(foreign.iterdir())==[]


@pytest.mark.skipif(os.name=='nt',reason='POSIX parent-directory fsync')
def test_release_trial_output_parent_sync_failure_is_not_acknowledged(
        tmp_path, monkeypatch):
    output=tmp_path/'release-report.json';original=trials.os.fsync
    def fail_directory(descriptor):
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            raise OSError('injected directory sync failure')
        return original(descriptor)
    monkeypatch.setattr(trials.os,'fsync',fail_directory)
    with pytest.raises(OSError):
        trials._write_output(output,'{"passed": true}\n')
    assert output.read_text()=='{"passed": true}\n'


@pytest.mark.skipif(os.name=='nt',reason='POSIX parent rename fixture')
def test_release_trial_output_final_leaf_sample_is_bracketed_by_parent_recheck(
        tmp_path, monkeypatch):
    public=tmp_path/'public';public.mkdir();retired=tmp_path/'retired'
    output=public/'release-report.json';calls=[]
    original=trials._output_file_matches
    def swap_after_leaf_sample(path,descriptor):
        result=original(path,descriptor);calls.append(result)
        if len(calls)==3:
            public.rename(retired);public.mkdir()
        return result
    monkeypatch.setattr(trials,'_output_file_matches',swap_after_leaf_sample)
    with pytest.raises(OSError):
        trials._write_output(output,'{"passed": true}\n')
    assert calls==[True,True,True] and not output.exists()
    assert (retired/'release-report.json').read_text()=='{"passed": true}\n'


@pytest.mark.skipif(os.name=='nt',reason='POSIX leaf rename fixture')
def test_release_trial_output_leaf_fstat_is_bracketed_by_public_leaf_recheck(
        tmp_path, monkeypatch):
    output=tmp_path/'release-report.json';retired=tmp_path/'retired.json';calls=[]
    original=trials.os.fstat
    def swap_during_fstat(descriptor):
        info=original(descriptor)
        if stat.S_ISREG(info.st_mode):
            calls.append(True)
            if len(calls)==3:
                output.rename(retired)
                output.write_text('replacement')
        return info
    monkeypatch.setattr(trials.os,'fstat',swap_during_fstat)
    with pytest.raises(OSError):
        trials._write_output(output,'{"passed": true}\n')
    assert calls==[True,True,True]
    assert output.read_text()=='replacement'
    assert retired.read_text()=='{"passed": true}\n'


@pytest.mark.skipif(os.name=='nt',reason='POSIX parent rename fixture')
def test_release_trial_output_parent_resolve_is_bracketed_by_identity_samples(
        tmp_path, monkeypatch):
    public=tmp_path/'public';public.mkdir();retired=tmp_path/'retired'
    output=public/'release-report.json';calls=[]
    original=trials.Path.resolve
    def swap_during_resolve(path,*args,**kwargs):
        if path==public:
            calls.append(True)
            if len(calls)==8:
                public.rename(retired);public.mkdir()
        return original(path,*args,**kwargs)
    monkeypatch.setattr(trials.Path,'resolve',swap_during_resolve)
    with pytest.raises(OSError):
        trials._write_output(output,'{"passed": true}\n')
    assert len(calls)==8 and not output.exists()
    assert (retired/'release-report.json').read_text()=='{"passed": true}\n'


@pytest.mark.parametrize('has_intent', [False, True])
def test_missing_order_history_is_inspected_without_creating_it(tmp_path, monkeypatch, has_intent):
    from nexus import app as api, emergency_intent
    from nexus.durable_orders import DurableOrderGateway
    target = DurableOrderGateway(tmp_path/'orders.sqlite3'); cuts = []
    class Runner:
        def request_cut(self): cuts.append(True)
    monkeypatch.setattr(api, 'research_order_gateway', target)
    monkeypatch.setattr(api, 'paper_forward_runner', Runner())
    monkeypatch.setattr(target, 'recovery_report', lambda: pytest.fail('missing history must not initialize accounting'))
    if has_intent: emergency_intent.persist(target._path())
    assert api._recover_emergency_cut() == (has_intent, False)
    assert cuts == ([True] if has_intent else [])
    assert not target._path().exists() and not (tmp_path/'paper_portfolio.sqlite3').exists()


def test_unreadable_order_history_fails_closed_without_repair(tmp_path, monkeypatch):
    from nexus import app as api
    from nexus.durable_orders import DurableOrderGateway
    target = DurableOrderGateway(tmp_path/'orders.sqlite3'); target._path().write_bytes(b'private-invalid-db')
    before = target._path().read_bytes(); cuts = []
    class Runner:
        def request_cut(self): cuts.append(True)
    monkeypatch.setattr(api, 'research_order_gateway', target)
    monkeypatch.setattr(api, 'paper_forward_runner', Runner())
    assert api._recover_emergency_cut() == (True, False)
    assert cuts == [True] and target._path().read_bytes() == before


def test_pacing_fixture_reports_actual_retained_fences_without_provider_authority():
    result = trials._pacing_trial()
    trials._validate('pacing', result)
    for field in ('cooldown_enforced', 'retry_after_retained', 'authentication_block_retained', 'pending_read_not_auto_released', 'explicit_owned_interruption_retained', 'interrupted_full_day_cooldown',
                  'wal_read_rejected_before_sqlite','wal_write_rejected_before_conversion','wal_rejection_preserved_files'):
        changed = dict(result, **{field:False})
        with pytest.raises(ValueError, match='PACING_FENCES'): trials._validate('pacing', changed)
    for field in ('broker_wide_quota_verified', 'ready_for_routing'):
        with pytest.raises(ValueError, match='PACING_AUTHORITY'): trials._validate('pacing', dict(result, **{field:True}))


def test_pacing_profile_requires_owner_scope_durability_fences(monkeypatch, pacing_sample):
    result=pacing_sample;trials._validate('pacing',result)
    assert result['owner_scope_durability'][
        'ancestor_chain_replacement_denied'] is True
    assert result['owner_scope_durability'][
        'descriptor_component_nofollow_verified'] is (os.name != 'nt')
    recorded=result['owner_scope_durability']['platform_scope']
    monkeypatch.setattr(trials,'os',type('ForeignHost',(),{
        'name':'nt' if os.name!='nt' else 'posix'})())
    trials._validate('pacing',result)
    assert result['owner_scope_durability']['platform_scope']==recorded
    for field in trials.OWNER_SCOPE_DURABILITY_CHECKS:
        changed=copy.deepcopy(result)
        changed['owner_scope_durability'][field]=False
        with pytest.raises(ValueError,match='OWNER_DURABILITY_FENCES'):
            trials._validate('pacing',changed)
    changed=copy.deepcopy(result)
    changed['owner_scope_durability'][
        'parent_directory_sync_supported']=os.name=='nt'
    with pytest.raises(ValueError,match='OWNER_DURABILITY_PARENT'):
        trials._validate('pacing',changed)
    changed=copy.deepcopy(result)
    changed['owner_scope_durability'][
        'descriptor_component_nofollow_verified']=os.name=='nt'
    with pytest.raises(ValueError,match='OWNER_DURABILITY_PARENT'):
        trials._validate('pacing',changed)
    changed=copy.deepcopy(result)
    changed['owner_scope_durability']['platform_scope']='UNREVIEWED_SCOPE'
    with pytest.raises(ValueError,match='OWNER_DURABILITY_PARENT'):
        trials._validate('pacing',changed)
    changed=copy.deepcopy(result)
    changed['owner_scope_durability']['private_extension']=True
    with pytest.raises(ValueError,match='OWNER_DURABILITY_SCHEMA'):
        trials._validate('pacing',changed)
    for field in trials.OWNER_SCOPE_DURABILITY_FLAGS:
        changed=copy.deepcopy(result)
        changed['owner_scope_durability'][field]=True
        with pytest.raises(ValueError,match='OWNER_DURABILITY_AUTHORITY'):
            trials._validate('pacing',changed)


def test_pacing_profile_requires_single_attempt_submission_transport_fences(pacing_sample):
    result=pacing_sample;trials._validate('pacing',result)
    for field in ('marker_committed_before_post','exactly_one_post','response_retained',
                  'account_and_position_capacity_resampled',
                  'post_reservation_risk_resampled',
                  'post_reservation_asset_resampled',
                  'open_order_reservations_absent_at_three_samples',
                  'post_transport_credentials_rechecked',
                  'post_transport_controls_rechecked',
                  'typed_local_transport_authorization_consumed',
                  'pre_post_journal_writer_exclusion',
                  'explicit_emergency_stop_binding',
                  'trusted_transport_deadline_enforced',
                  'terminal_store_bindings_rechecked',
                  'request_and_post_budget_store_bindings_pinned',
                  'request_and_post_budget_file_identities_pinned',
                  'post_reservation_durable_heads_rechecked',
                  'response_observation_head_bound_to_post_budget',
                  'post_budget_reservation_cold_replayed',
                  'request_marker_cold_replayed',
                  'reservation_admission_window_bound',
                  'request_marker_admission_window_bound',
                  'provider_budget_commit_durability_stops_before_post',
                  'request_marker_commit_durability_stops_before_post',
                  'response_observation_commit_durability_review_blocked',
                  'response_budget_completion_commit_durability_stops_before_replay',
                  'safety_closure_completion_process_control_preserved',
                  'safety_closure_commit_durability_stops_before_replay',
                  'active_process_control_survives_safety_closure_failure',
                  'response_observation_cold_replayed',
                  'response_budget_completion_cold_replayed',
                  'post_response_persistence_stop_independent',
                  'post_response_local_completion_stop_independent',
                  'response_observation_completion_bracketed',
                  'response_completion_window_bound',
                  'not_sent_completion_window_bound',
                  'outcome_unknown_completion_window_bound',
                  'safety_closure_request_head_bracketed',
                  'safety_closure_cold_replayed',
                  'alpaca_post_budget_scope_required',
                  'late_open_order_blocked_before_reservation',
                  'foreign_position_blocked_before_reservation',
                  'post_reservation_open_order_blocked_before_post',
                  'late_risk_change_blocked_before_reservation',
                  'post_reservation_risk_change_blocked_before_post',
                  'post_reservation_asset_change_blocked_before_post',
                  'exact_asset_flag_types_required',
                  'final_provider_owner_reproved_before_post',
                  'transport_loss_preserved_for_original_id_lookup','repeat_submission_blocked',
                  'local_provider_post_budget_retained',
                  'output_never_sendable'):
        changed=copy.deepcopy(result);changed['single_attempt_submission_transport'][field]=False
        with pytest.raises(ValueError,match='SUBMISSION_TRANSPORT_FENCES'):
            trials._validate('pacing',changed)
    for field in ('actual_provider_access','actual_vault_access','broker_account_reconciled',
                  'spendable_funds_verified','ready_for_routing','live_orders_enabled',
                  'money_movement_enabled','release_approved'):
        changed=copy.deepcopy(result);changed['single_attempt_submission_transport'][field]=True
        with pytest.raises(ValueError,match='SUBMISSION_TRANSPORT_AUTHORITY'):
            trials._validate('pacing',changed)


def test_single_attempt_submission_fixture_proves_terminal_durability_denial():
    from nexus.alpaca_paper_submission import fixture_report

    report=fixture_report()
    non_checks={
        'source','passed','actual_provider_access','actual_vault_access',
        'broker_account_reconciled','spendable_funds_verified',
        'ready_for_routing','live_orders_enabled','money_movement_enabled',
        'release_approved',
    }
    assert sorted(key for key,value in report.items()
                  if key not in non_checks and value is not True)==[]
    assert report['passed'] is True
    assert report[
        'response_budget_completion_commit_durability_stops_before_replay'] is True
    assert report[
        'response_observation_commit_durability_review_blocked'] is True
    assert report['safety_closure_completion_process_control_preserved'] is True
    assert report[
        'safety_closure_commit_durability_stops_before_replay'] is True
    assert report[
        'active_process_control_survives_safety_closure_failure'] is True
    for field in ('actual_provider_access','actual_vault_access',
                  'broker_account_reconciled','spendable_funds_verified',
                  'ready_for_routing','live_orders_enabled',
                  'money_movement_enabled','release_approved'):
        assert report[field] is False


def test_pacing_profile_requires_exact_single_attempt_submission_schema(pacing_sample):
    result=pacing_sample
    key='single_attempt_submission_transport'
    field='response_budget_completion_commit_durability_stops_before_replay'
    fixture=dict(result[key],**{field:True})
    trials._validate('pacing',dict(result,**{key:fixture}))

    missing=dict(fixture);missing.pop(field)
    extra=dict(fixture,private_diagnostic='not public evidence')
    class DictSubclass(dict):
        pass
    for malformed in (missing,extra,DictSubclass(fixture)):
        with pytest.raises(ValueError,match='SUBMISSION_TRANSPORT_SCHEMA'):
            trials._validate('pacing',dict(result,**{key:malformed}))
    with pytest.raises(ValueError,match='SUBMISSION_TRANSPORT_FENCES'):
        trials._validate('pacing',dict(result,**{key:dict(fixture,**{field:1})}))


def test_pacing_profile_rejects_single_attempt_submission_source_subclass(pacing_sample):
    class EqualSource(str):
        pass

    result=pacing_sample
    transport=result['single_attempt_submission_transport']
    transport['source']=EqualSource('INJECTED_SINGLE_ATTEMPT_PAPER_SUBMISSION_FIXTURE')
    with pytest.raises(ValueError,match='SUBMISSION_TRANSPORT_FENCES'):
        trials._validate('pacing',result)


def test_pacing_profile_requires_replaced_owner_interruption_fences(pacing_sample):
    result=pacing_sample;trials._validate('pacing',result)
    required=('ordinary_interrupt_refused_replaced_owner',
        'replaced_owner_interrupted_exactly_once',
        'lost_acknowledgement_cold_replayed',
        'unknown_outcome_and_cooldown_preserved',
        'terminal_original_id_recovery_bound',
        'write_process_control_preserved',
        'receipt_process_control_preserved',
        'owner_finalization_process_control_preserved',
        'process_control_group_boundary_safe',
        'commit_durability_denial_preserved')
    for field in required:
        changed=copy.deepcopy(result)
        changed['replaced_owner_post_interruption'][field]=False
        with pytest.raises(ValueError,match='POST_INTERRUPTION_FENCES'):
            trials._validate('pacing',changed)
    for field in ('actual_provider_access','actual_vault_access',
                  'owner_repaired','attempt_rearmed','automatic_retry',
                  'ready_for_routing','live_orders_enabled',
                  'money_movement_enabled','release_approved'):
        changed=copy.deepcopy(result)
        changed['replaced_owner_post_interruption'][field]=True
        with pytest.raises(ValueError,match='POST_INTERRUPTION_AUTHORITY'):
            trials._validate('pacing',changed)
def test_pacing_profile_requires_resolved_unknown_post_recovery_fences(pacing_sample):
    result=pacing_sample;trials._validate('pacing',result)
    for field in ('unresolved_request_denied','exact_terminal_resolution_bound',
                  'pre_submission_terminal_rejected',
                  'pre_submission_observation_rejected',
                  'request_writer_excluded_through_commit',
                  'request_path_identity_rechecked',
                  'request_file_fingerprint_rechecked',
                  'request_replay_fingerprint_rechecked_after_load',
                  'request_proof_final_before_budget_commit',
                  'request_proof_rechecked_after_budget_receipts',
                  'request_snapshot_rechecked_on_exit',
                  'post_budget_ownership_rechecked_on_exit',
                  'recovery_acknowledgement_cold_replayed',
                  'post_budget_file_identity_rechecked',
                  'post_budget_file_fingerprint_rechecked',
                  'post_budget_file_set_rechecked_on_return',
                  'write_process_control_preserved',
                  'receipt_process_control_preserved',
                  'owner_finalization_process_control_preserved',
                  'original_request_not_rearmed',
                  'unknown_history_preserved','cooldown_preserved'):
        changed=copy.deepcopy(result);changed['resolved_unknown_post_recovery'][field]=False
        with pytest.raises(ValueError,match='POST_RECOVERY_FENCES'):
            trials._validate('pacing',changed)
    for field in ('actual_provider_access','actual_vault_access',
                  'broker_account_reconciled','spendable_funds_verified',
                  'ready_for_routing','live_orders_enabled',
                  'money_movement_enabled','release_approved'):
        changed=copy.deepcopy(result)
        changed['resolved_unknown_post_recovery'][field]=True
        with pytest.raises(ValueError,match='POST_RECOVERY_AUTHORITY'):
            trials._validate('pacing',changed)


@pytest.mark.parametrize('mutation',('extra','missing','subclass'))
def test_pacing_profile_requires_exact_recovery_schema(mutation, pacing_sample):
    result=pacing_sample;component=copy.deepcopy(
        result['resolved_unknown_post_recovery'])
    if mutation=='extra':
        component['private_extension']=True
    elif mutation=='missing':
        component.pop('cooldown_preserved')
    else:
        class MappingSubclass(dict):
            pass
        component=MappingSubclass(component)
    result['resolved_unknown_post_recovery']=component
    with pytest.raises(ValueError,match='POST_RECOVERY_SCHEMA'):
        trials._validate('pacing',result)


def test_pacing_profile_binds_native_grouped_process_control_support(pacing_sample):
    result=pacing_sample;trials._validate('pacing',result)
    recovery=result['resolved_unknown_post_recovery']
    interruption=result['replaced_owner_post_interruption']
    supported=hasattr(builtins,'BaseExceptionGroup')
    assert recovery['process_control_groups_supported'] is supported
    assert recovery['process_control_group_boundary_safe'] is True
    assert interruption['process_control_groups_supported'] is supported
    assert interruption['process_control_group_boundary_safe'] is True
    if supported:
        assert recovery['write_process_control_group_preserved'] is True
        assert recovery['receipt_process_control_group_preserved'] is True
        assert recovery[
            'owner_finalization_process_control_group_preserved'] is True
        assert interruption['write_process_control_group_preserved'] is True
        assert interruption['receipt_process_control_group_preserved'] is True
        assert interruption[
            'owner_finalization_process_control_group_preserved'] is True
    else:
        assert recovery['write_process_control_group_preserved'] is False
        assert recovery['receipt_process_control_group_preserved'] is False
        assert recovery[
            'owner_finalization_process_control_group_preserved'] is False
        assert interruption['write_process_control_group_preserved'] is False
        assert interruption['receipt_process_control_group_preserved'] is False
        assert interruption[
            'owner_finalization_process_control_group_preserved'] is False
    for field in ('process_control_group_boundary_safe',
                  'write_process_control_group_preserved',
                  'receipt_process_control_group_preserved',
                  'owner_finalization_process_control_group_preserved'):
        if not supported and field!='process_control_group_boundary_safe':
            continue
        changed=copy.deepcopy(result)
        changed['resolved_unknown_post_recovery'][field]=False
        with pytest.raises(ValueError,match='POST_RECOVERY_FENCES'):
            trials._validate('pacing',changed)
    for field in ('process_control_group_boundary_safe',
                  'write_process_control_group_preserved',
                  'receipt_process_control_group_preserved',
                  'owner_finalization_process_control_group_preserved'):
        if not supported and field!='process_control_group_boundary_safe':
            continue
        changed=copy.deepcopy(result)
        changed['replaced_owner_post_interruption'][field]=False
        with pytest.raises(ValueError,match='POST_INTERRUPTION_FENCES'):
            trials._validate('pacing',changed)


def test_pacing_profile_requires_provider_read_recovery_fences(pacing_sample):
    result=pacing_sample;trials._validate('pacing',result)
    from nexus.paper_provider_budget_recovery import (
        RECOVERY_CHECKS,RECOVERY_FLAGS)
    for field in RECOVERY_CHECKS:
        changed=copy.deepcopy(result)
        changed['provider_read_budget_recovery'][field]=False
        with pytest.raises(ValueError,match='PROVIDER_READ_RECOVERY_FENCES'):
            trials._validate('pacing',changed)
    for field in RECOVERY_FLAGS:
        changed=copy.deepcopy(result)
        changed['provider_read_budget_recovery'][field]=True
        with pytest.raises(ValueError,match='PROVIDER_READ_RECOVERY_AUTHORITY'):
            trials._validate('pacing',changed)


@pytest.mark.parametrize(('component_name','schema_code'),(
    ('provider_read_budget_recovery','PROVIDER_READ_RECOVERY_SCHEMA'),
    ('account_read_pacing_recovery','ACCOUNT_READ_RECOVERY_SCHEMA')))
@pytest.mark.parametrize('mutation',('extra','missing','subclass'))
def test_pacing_profile_requires_exact_read_recovery_schema(
        component_name,schema_code,mutation, pacing_sample):
    result=pacing_sample
    component=copy.deepcopy(result[component_name])
    if mutation=='extra':
        component['private_extension']=True
    elif mutation=='missing':
        component.pop('commit_durability_uncertainty_not_cold_replayed')
    else:
        class MappingSubclass(dict):
            pass
        component=MappingSubclass(component)
    result[component_name]=component
    with pytest.raises(ValueError,match=schema_code):
        trials._validate('pacing',result)


def test_pacing_profile_requires_provider_budget_acknowledgement_fences(pacing_sample):
    result=pacing_sample;trials._validate('pacing',result)
    from nexus.paper_provider_budget_ack_evidence import CHECKS,FLAGS
    for field in CHECKS:
        changed=copy.deepcopy(result)
        changed['provider_budget_write_acknowledgement'][field]=False
        with pytest.raises(ValueError,match='PROVIDER_BUDGET_ACK_FENCES'):
            trials._validate('pacing',changed)
    for field in FLAGS:
        changed=copy.deepcopy(result)
        changed['provider_budget_write_acknowledgement'][field]=True
        with pytest.raises(ValueError,match='PROVIDER_BUDGET_ACK_AUTHORITY'):
            trials._validate('pacing',changed)


def test_pacing_profile_requires_account_read_recovery_fences(pacing_sample):
    result=pacing_sample;trials._validate('pacing',result)
    from nexus.paper_read_pacing_recovery import RECOVERY_CHECKS,RECOVERY_FLAGS
    for field in RECOVERY_CHECKS:
        changed=copy.deepcopy(result)
        changed['account_read_pacing_recovery'][field]=False
        with pytest.raises(ValueError,match='ACCOUNT_READ_RECOVERY_FENCES'):
            trials._validate('pacing',changed)
    for field in RECOVERY_FLAGS:
        changed=copy.deepcopy(result)
        changed['account_read_pacing_recovery'][field]=True
        with pytest.raises(ValueError,match='ACCOUNT_READ_RECOVERY_AUTHORITY'):
            trials._validate('pacing',changed)


def test_pacing_profile_requires_provider_post_history_review_fences(pacing_sample):
    from nexus.paper_provider_post_review import FLAGS
    result=pacing_sample;trials._validate('pacing',result)
    for field in ('exact_multi_account_history','every_attempt_bound','every_outcome_bound',
                  'exact_terminal_recovery_history',
                  'pre_submission_recovery_history_rejected',
                  'journal_file_fingerprints_rechecked',
                  'semantic_reader_failures_rechecked',
                  'outcome_disagreement_requires_review','changed_head_denied',
                  'omitted_account_requires_review','output_never_authoritative'):
        changed=copy.deepcopy(result);changed['provider_post_history_review'][field]=False
        with pytest.raises(ValueError,match='POST_HISTORY_REVIEW_FENCES'):
            trials._validate('pacing',changed)
    for field in FLAGS:
        changed=copy.deepcopy(result);changed['provider_post_history_review'][field]=True
        with pytest.raises(ValueError,match='POST_HISTORY_REVIEW_AUTHORITY'):
            trials._validate('pacing',changed)


@pytest.mark.parametrize('mutation',('extra','missing','subclass'))
def test_pacing_profile_requires_exact_provider_post_history_review_schema(
        mutation, pacing_sample):
    result=pacing_sample
    component=copy.deepcopy(result['provider_post_history_review'])
    if mutation=='extra':
        component['private_extension']=True
    elif mutation=='missing':
        component.pop('pre_submission_recovery_history_rejected')
    else:
        class MappingSubclass(dict):
            pass
        component=MappingSubclass(component)
    result['provider_post_history_review']=component
    with pytest.raises(ValueError,match='POST_HISTORY_REVIEW_SCHEMA'):
        trials._validate('pacing',result)


def test_pacing_profile_requires_provider_read_history_review_fences(pacing_sample):
    from nexus.paper_provider_read_review import FLAGS
    result=pacing_sample;trials._validate('pacing',result)
    for field in ('exact_provider_account_history','every_session_matched',
                  'all_five_purposes_observed','changed_head_denied',
                  'journals_unchanged','split_recovery_requires_both_sides',
                  'split_recovery_order_independent',
                  'pending_histories_never_promote',
                  'pending_account_cannot_hide_behind_complete_peer',
                  'incomplete_account_cannot_hide_behind_complete_peer',
                  'multi_account_reader_failure_rechecks_peer',
                  'retained_receipt_source_mutation_denied',
                  'retained_receipt_acknowledgement_replayed',
                  'retained_receipt_recovery_inspection_preserves_process_control',
                  'retained_receipt_read_finalization_preserves_process_control',
                  'retained_receipt_write_finalization_preserves_process_control',
                  'retained_receipt_fresh_failure_recoverable',
                  'retained_receipt_initialization_failure_recoverable',
                  'retained_receipt_commit_flush_failure_recoverable',
                  'retained_receipt_commit_sync_preserves_process_control',
                  'retained_receipt_commit_fingerprint_change_recoverable',
                  'retained_receipt_commit_descriptor_tamper_recoverable',
                  'retained_receipt_inspection_binding_pinned',
                  'retained_receipt_connection_binding_pinned',
                  'retained_receipt_connection_content_pinned',
                  'retained_receipt_connection_content_continuity_pinned',
                  'retained_receipt_write_connection_pinned',
                  'retained_receipt_write_connection_content_pinned',
                  'retained_receipt_write_connection_content_continuity_pinned',
                  'retained_receipt_initialization_connection_pinned',
                  'retained_receipt_write_setup_content_pinned',
                  'retained_receipt_connection_close_content_pinned',
                  'retained_receipt_close_error_requires_explicit_recovery',
                  'retained_receipt_read_close_error_requires_explicit_retry',
                  'retained_receipt_parent_descriptor_boundary_respected',
                  'journal_file_fingerprints_rechecked',
                  'semantic_reader_failures_rechecked','output_never_authoritative'):
        changed=copy.deepcopy(result);changed['provider_read_history_review'][field]=False
        with pytest.raises(ValueError,match='PROVIDER_READ_HISTORY_FENCES'):
            trials._validate('pacing',changed)
    for field in FLAGS:
        changed=copy.deepcopy(result);changed['provider_read_history_review'][field]=True
        with pytest.raises(ValueError,match='PROVIDER_READ_HISTORY_AUTHORITY'):
            trials._validate('pacing',changed)


def test_pacing_profile_requires_account_read_history_review_fences(pacing_sample):
    from nexus.paper_read_review import CHECKS,FLAGS
    result=pacing_sample;trials._validate('pacing',result)
    for field in CHECKS:
        changed=copy.deepcopy(result)
        changed['account_read_history_review'][field]=False
        with pytest.raises(ValueError,match='ACCOUNT_READ_HISTORY_FENCES'):
            trials._validate('pacing',changed)
    for field in FLAGS:
        changed=copy.deepcopy(result)
        changed['account_read_history_review'][field]=True
        with pytest.raises(ValueError,match='ACCOUNT_READ_HISTORY_AUTHORITY'):
            trials._validate('pacing',changed)


def test_pacing_profile_requires_provider_post_activity_review_fences(pacing_sample):
    from nexus.paper_provider_post_activity_review import FLAGS
    result=pacing_sample;trials._validate('pacing',result)
    for field in ('recovered_unknown_bound_to_accepted_activity',
                  'recovered_interruption_bound_to_accepted_activity',
                  'not_sent_bound_without_activity',
                  'unresolved_unknown_requires_review','journals_unchanged',
                  'journal_file_fingerprints_rechecked',
                  'semantic_reader_failures_rechecked',
                  'output_never_authoritative'):
        changed=copy.deepcopy(result);changed['provider_post_activity_review'][field]=False
        with pytest.raises(ValueError,match='POST_ACTIVITY_REVIEW_FENCES'):
            trials._validate('pacing',changed)
    for field in FLAGS:
        changed=copy.deepcopy(result);changed['provider_post_activity_review'][field]=True
        with pytest.raises(ValueError,match='POST_ACTIVITY_REVIEW_AUTHORITY'):
            trials._validate('pacing',changed)


@pytest.fixture(scope='module')
def activity_acceptance_release_result():
    from nexus.paper_activity_acceptance_evidence import fixture_report
    return fixture_report()


@pytest.fixture(scope='module')
def activity_release_result():
    return trials._execute('activity')


@pytest.mark.parametrize('mutation',(
    'extra','missing_check','missing_authority','scope'))
def test_activity_acceptance_release_contract_does_not_trust_producer(
        activity_acceptance_release_result,monkeypatch,mutation):
    import nexus.paper_activity_acceptance_evidence as producer
    result=copy.deepcopy(activity_acceptance_release_result)
    public_keys=set(producer.PUBLIC_FIXTURE_KEYS)
    code='RELEASE_TRIAL_ACTIVITY_ACCEPTANCE_SCHEMA'
    if mutation=='extra':
        result['unreviewed_private_extension']=True
        public_keys.add('unreviewed_private_extension')
    elif mutation=='missing_check':
        result.pop('legacy_normalized_history_preserved')
        public_keys.remove('legacy_normalized_history_preserved')
        monkeypatch.setattr(producer,'FIXTURE_CHECKS',tuple(
            key for key in producer.FIXTURE_CHECKS
            if key!='legacy_normalized_history_preserved'))
    elif mutation=='missing_authority':
        result.pop('source_attested')
        public_keys.remove('source_attested')
        monkeypatch.setattr(producer,'FIXTURE_AUTHORITY_FLAGS',tuple(
            key for key in producer.FIXTURE_AUTHORITY_FLAGS
            if key!='source_attested'))
    else:
        result['mode']='UNREVIEWED_MODE'
        result['source']='UNREVIEWED_SOURCE'
        result['limitations']='synthetic evidence promoted to acceptance'
        monkeypatch.setattr(producer,'MODE',result['mode'])
        monkeypatch.setattr(producer,'SOURCE',result['source'])
        monkeypatch.setattr(producer,'LIMITATIONS',result['limitations'])
        code='RELEASE_TRIAL_ACTIVITY_ACCEPTANCE_SCOPE'
    monkeypatch.setattr(producer,'PUBLIC_FIXTURE_KEYS',frozenset(public_keys))

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('activity_acceptance',result)


@pytest.mark.parametrize(('module_name','component','public_keys_name','code'),(
    ('nexus.broker_activity_review',None,'PUBLIC_FIXTURE_KEYS',
        'RELEASE_TRIAL_ACTIVITY_PROFILE_SCHEMA'),
    ('nexus.broker_activity_review','review','REVIEW_PUBLIC_KEYS',
        'RELEASE_TRIAL_ACTIVITY_REVIEW_SCHEMA'),
    ('nexus.broker_request_activity_review','request_activity_link',
        'PUBLIC_FIXTURE_KEYS','RELEASE_TRIAL_REQUEST_ACTIVITY_LINK_SCHEMA'),
    ('nexus.paper_request_activity_acceptance','request_activity_acceptance',
        'PUBLIC_FIXTURE_KEYS','RELEASE_TRIAL_REQUEST_ACTIVITY_ACCEPTANCE_SCHEMA'),
))
def test_activity_release_schemas_do_not_trust_producer_extra_keys(
        activity_release_result,monkeypatch,module_name,component,
        public_keys_name,code):
    producer=__import__(module_name,fromlist=[public_keys_name])
    result=copy.deepcopy(activity_release_result)
    target=result if component is None else result[component]
    target['unreviewed_private_extension']=True
    monkeypatch.setattr(producer,public_keys_name,frozenset((
        *getattr(producer,public_keys_name),'unreviewed_private_extension')))

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('activity',result)


@pytest.mark.parametrize(('module_name','component','checks_name','key','code'),(
    ('nexus.broker_activity_review',None,'FIXTURE_CHECKS',
        'chronology_journals_unchanged','RELEASE_TRIAL_ACTIVITY_PROFILE_SCHEMA'),
    ('nexus.broker_request_activity_review','request_activity_link','CHECKS',
        'journals_unchanged','RELEASE_TRIAL_REQUEST_ACTIVITY_LINK_SCHEMA'),
    ('nexus.paper_request_activity_acceptance','request_activity_acceptance',
        'CHECKS','semantic_reader_failures_rechecked',
        'RELEASE_TRIAL_REQUEST_ACTIVITY_ACCEPTANCE_SCHEMA'),
))
def test_activity_release_schemas_do_not_trust_producer_checks(
        activity_release_result,monkeypatch,module_name,component,
        checks_name,key,code):
    producer=__import__(module_name,fromlist=[checks_name])
    result=copy.deepcopy(activity_release_result)
    target=result if component is None else result[component]
    target.pop(key)
    public_keys_name=('PUBLIC_FIXTURE_KEYS')
    monkeypatch.setattr(producer,checks_name,tuple(
        value for value in getattr(producer,checks_name) if value!=key))
    monkeypatch.setattr(producer,public_keys_name,frozenset(
        value for value in getattr(producer,public_keys_name) if value!=key))

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('activity',result)


@pytest.mark.parametrize(('module_name','component','flags_name',
        'public_keys_name','key','code'),(
    ('nexus.broker_activity_review',None,'FIXTURE_FLAGS','PUBLIC_FIXTURE_KEYS',
        'application_accounts_changed','RELEASE_TRIAL_ACTIVITY_PROFILE_SCHEMA'),
    ('nexus.broker_activity_review','review','REVIEW_FLAGS','REVIEW_PUBLIC_KEYS',
        'activity_coverage_verified','RELEASE_TRIAL_ACTIVITY_REVIEW_SCHEMA'),
    ('nexus.broker_request_activity_review','request_activity_link','FLAGS',
        'PUBLIC_FIXTURE_KEYS','source_attested',
        'RELEASE_TRIAL_REQUEST_ACTIVITY_LINK_SCHEMA'),
    ('nexus.paper_request_activity_acceptance','request_activity_acceptance',
        'FLAGS','PUBLIC_FIXTURE_KEYS','source_attested',
        'RELEASE_TRIAL_REQUEST_ACTIVITY_ACCEPTANCE_SCHEMA'),
))
def test_activity_release_schemas_do_not_trust_producer_authorities(
        activity_release_result,monkeypatch,module_name,component,flags_name,
        public_keys_name,key,code):
    producer=__import__(module_name,fromlist=[flags_name])
    result=copy.deepcopy(activity_release_result)
    target=result if component is None else result[component]
    target.pop(key)
    monkeypatch.setattr(producer,flags_name,tuple(
        value for value in getattr(producer,flags_name) if value!=key))
    monkeypatch.setattr(producer,public_keys_name,frozenset(
        value for value in getattr(producer,public_keys_name) if value!=key))

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('activity',result)


@pytest.mark.parametrize(('component','key','code'),(
    (None,'application_accounts_changed',
        'RELEASE_TRIAL_ACTIVITY_PROFILE_AUTHORITY'),
    ('review','ready_for_routing','RELEASE_TRIAL_ACTIVITY_AUTHORITY'),
    ('request_activity_link','release_approved',
        'RELEASE_TRIAL_REQUEST_ACTIVITY_AUTHORITY'),
))
def test_activity_release_rejects_promoted_authority(
        activity_release_result,component,key,code):
    result=copy.deepcopy(activity_release_result)
    target=result if component is None else result[component]
    target[key]=True

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('activity',result)


@pytest.mark.parametrize('path',(
    ('review','activity_normalization','broker_account_reconciled'),
    ('review','activity_normalization','broker_connected'),
    ('review','activity_normalization','fee_coverage_complete'),
    ('review','activity_normalization','ledger_applied'),
    ('review','activity_normalization','live_orders_enabled'),
    ('review','activity_normalization','ready_for_routing'),
    ('review','activity_normalization','spendable_funds_verified'),
    ('review','collection_observation_review','activity_coverage_verified'),
    ('review','collection_observation_review','automatic_continuation'),
    ('review','collection_observation_review','source_attested'),
    ('review','requested_window_review','boundary_semantics_verified'),
))
def test_activity_release_rejects_every_nested_offline_authority_promotion(
        activity_release_result,path):
    result=copy.deepcopy(activity_release_result);target=result
    for key in path[:-1]:target=target[key]
    target[path[-1]]=True

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_UNEXPECTED_NESTED_AUTHORITY$'):
        trials._validate('activity',result)


def test_nested_authority_invariant_is_consumer_owned(
        activity_release_result,monkeypatch):
    import nexus.broker_activity_review as producer
    result=copy.deepcopy(activity_release_result)
    result['review']['activity_normalization']['live_orders_enabled']=True
    monkeypatch.setattr(producer,'REVIEW_FLAGS',tuple(
        key for key in producer.REVIEW_FLAGS if key!='live_orders_enabled'))

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_UNEXPECTED_NESTED_AUTHORITY$'):
        trials._validate('activity',result)


@pytest.mark.parametrize('value',(1,0,None,'false'))
def test_nested_authority_invariant_requires_exact_false(
        activity_release_result,value):
    result=copy.deepcopy(activity_release_result)
    result['review']['activity_normalization']['live_orders_enabled']=value

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_UNEXPECTED_NESTED_AUTHORITY$'):
        trials._validate('activity',result)


def test_nested_authority_walk_is_cycle_safe_and_rejects_container_subclasses():
    cyclic={'live_orders_enabled':True};cyclic['cycle']=[cyclic]
    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_UNEXPECTED_NESTED_AUTHORITY$'):
        trials._require_no_nested_offline_authority(cyclic)

    class MappingSubclass(dict):
        def items(self):raise AssertionError('must not invoke polymorphic items')

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_UNEXPECTED_NESTED_CONTAINER$'):
        trials._require_no_nested_offline_authority(
            {'nested':MappingSubclass(live_orders_enabled=True)})


def test_activity_review_scope_does_not_trust_producer_limitations(
        activity_release_result,monkeypatch):
    import nexus.broker_activity_review as producer
    result=copy.deepcopy(activity_release_result)
    result['review']['limitations']='synthetic evidence promoted to acceptance'
    monkeypatch.setattr(producer,'REVIEW_LIMITATIONS',
        result['review']['limitations'])

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_ACTIVITY_REVIEW_SCOPE$'):
        trials._validate('activity',result)


def test_activity_acceptance_process_death_profile_is_mandatory_and_cannot_claim_authority():
    from nexus.paper_activity_acceptance_evidence import (
        PUBLIC_FIXTURE_KEYS, fixture_report)
    result=fixture_report();trials._validate('activity_acceptance',result)
    assert set(result)==PUBLIC_FIXTURE_KEYS
    assert result['postcommit_latest_content_replayed'] is True
    assert result['postcommit_all_content_replayed'] is True
    assert result['accepted_transitions_after_commit']==2
    for field in ('missing_status_created_nothing','precommit_death_retained_unbound_transition',
                  'postcommit_death_replayed_bound_transition','precommit_rollback_journal_observed',
                  'fresh_process_journals_unchanged','fresh_process_vault_silent',
                  'postcommit_all_content_replayed','postcommit_all_pacing_request_targets_bound',
                  'postcommit_all_normalized_results_bound','acceptance_store_binding_pinned',
                  'acceptance_object_scope_pinned','acceptance_cleanup_path_pinned',
                  'acceptance_connection_binding_pinned','acceptance_connection_content_pinned',
                  'acceptance_read_close_requires_explicit_retry',
                  'acceptance_connection_content_continuity_pinned',
                  'acceptance_write_binding_pinned','acceptance_write_ack_replayed',
                  'acceptance_write_connection_pinned',
                  'acceptance_write_connection_content_pinned',
                  'acceptance_write_connection_content_continuity_pinned',
                  'acceptance_write_file_identity_pinned',
                  'acceptance_write_committed_content_pinned',
                  'acceptance_commit_durability_replayed',
                  'acceptance_commit_sync_preserves_process_control',
                  'acceptance_read_finalization_preserves_process_control',
                  'acceptance_write_finalization_preserves_process_control',
                  'acceptance_write_close_requires_explicit_recovery',
                  'acceptance_initialization_identity_continuity_pinned',
                  'acceptance_uncommitted_initialization_replayed',
                  'acceptance_rebind_boundary_pinned',
                  'legacy_normalized_result_not_invented','legacy_normalized_history_preserved',
                  'changed_creation_window_targets_refused','changed_cursor_target_refused',
                  'request_target_disagreement_history_preserved'):
        changed=dict(result,**{field:False})
        with pytest.raises(ValueError,match='ACTIVITY_ACCEPTANCE_RECOVERY'):trials._validate('activity_acceptance',changed)
    for field in ('actual_provider_access','actual_vault_access','source_attested','activity_coverage_verified',
                  'fee_execution_links_verified','broker_account_reconciled','spendable_funds_verified',
                  'ready_for_routing','broker_connected','live_orders_enabled','money_movement_enabled','release_approved'):
        changed=dict(result,**{field:True})
        with pytest.raises(ValueError,match='ACTIVITY_ACCEPTANCE_AUTHORITY'):trials._validate('activity_acceptance',changed)
    changed=dict(result,private_extension=True)
    with pytest.raises(ValueError,match='ACTIVITY_ACCEPTANCE_SCHEMA'):
        trials._validate('activity_acceptance',changed)
    class ActivityAcceptanceMapping(dict):
        pass
    changed=ActivityAcceptanceMapping(result)
    with pytest.raises(ValueError,match='ACTIVITY_ACCEPTANCE_SCHEMA'):
        trials._validate('activity_acceptance',changed)
    changed=dict(result,limitations='synthetic evidence promoted')
    with pytest.raises(ValueError,match='ACTIVITY_ACCEPTANCE_SCOPE'):
        trials._validate('activity_acceptance',changed)


def test_request_activity_acceptance_is_mandatory_in_activity_profile():
    from nexus.paper_request_activity_acceptance import PUBLIC_FIXTURE_KEYS
    result=trials._execute('activity');trials._validate('activity',result)
    accepted=result['request_activity_acceptance']
    assert type(accepted) is dict
    assert frozenset(accepted)==PUBLIC_FIXTURE_KEYS
    assert accepted['accepted_history_bound'] and accepted['unbound_activity_rejected']
    assert accepted['final_result_hash_guarded'] is True
    for key in ('accepted_history_bound','unbound_activity_rejected',
                'semantic_reader_failures_rechecked',
                'final_result_hash_guarded',
                'accepted_pacing_request_targets_bound'):
        changed=copy.deepcopy(result);changed['request_activity_acceptance'][key]=False
        with pytest.raises(ValueError,match='REQUEST_ACTIVITY_ACCEPTANCE'):trials._validate('activity',changed)
    changed=copy.deepcopy(result);changed['request_activity_acceptance']['ready_for_routing']=True
    with pytest.raises(ValueError,match='REQUEST_ACTIVITY_ACCEPTANCE_AUTHORITY'):trials._validate('activity',changed)
    changed=copy.deepcopy(result);changed['request_activity_acceptance']['private_extension']=True
    with pytest.raises(ValueError,match='REQUEST_ACTIVITY_ACCEPTANCE_SCHEMA'):
        trials._validate('activity',changed)
    class RequestActivityAcceptanceMapping(dict):
        pass
    changed=copy.deepcopy(result)
    changed['request_activity_acceptance']=RequestActivityAcceptanceMapping(accepted)
    with pytest.raises(ValueError,match='REQUEST_ACTIVITY_ACCEPTANCE_SCHEMA'):
        trials._validate('activity',changed)


def test_activity_profile_requires_exact_public_schemas():
    from nexus.broker_activity_review import (PUBLIC_FIXTURE_KEYS,
        REVIEW_PUBLIC_KEYS)
    from nexus.broker_request_activity_review import (
        PUBLIC_FIXTURE_KEYS as LINK_PUBLIC_FIXTURE_KEYS)
    result=trials._execute('activity');trials._validate('activity',result)
    assert type(result) is dict
    assert frozenset(result)==PUBLIC_FIXTURE_KEYS|frozenset((
        'request_activity_link','request_activity_acceptance'))
    assert type(result['request_activity_link']) is dict
    assert frozenset(result['request_activity_link'])==LINK_PUBLIC_FIXTURE_KEYS
    assert type(result['review']) is dict
    assert frozenset(result['review'])==REVIEW_PUBLIC_KEYS
    changed=copy.deepcopy(result);changed['private_extension']=True
    with pytest.raises(ValueError,match='ACTIVITY_PROFILE_SCHEMA'):
        trials._validate('activity',changed)
    class ActivityProfileMapping(dict):
        pass
    with pytest.raises(ValueError,match='ACTIVITY_PROFILE_SCHEMA'):
        trials._validate('activity',ActivityProfileMapping(result))
    changed=copy.deepcopy(result);changed['request_activity_link']['private_extension']=True
    with pytest.raises(ValueError,match='REQUEST_ACTIVITY_LINK_SCHEMA'):
        trials._validate('activity',changed)
    class RequestActivityLinkMapping(dict):
        pass
    changed=copy.deepcopy(result)
    changed['request_activity_link']=RequestActivityLinkMapping(
        result['request_activity_link'])
    with pytest.raises(ValueError,match='REQUEST_ACTIVITY_LINK_SCHEMA'):
        trials._validate('activity',changed)
    changed=copy.deepcopy(result);changed['review']['private_extension']=True
    with pytest.raises(ValueError,match='ACTIVITY_REVIEW_SCHEMA'):
        trials._validate('activity',changed)
    class ActivityReviewMapping(dict):
        pass
    changed=copy.deepcopy(result)
    changed['review']=ActivityReviewMapping(result['review'])
    with pytest.raises(ValueError,match='ACTIVITY_REVIEW_SCHEMA'):
        trials._validate('activity',changed)
    changed=copy.deepcopy(result)
    changed['review']['limitations']='synthetic evidence promoted'
    with pytest.raises(ValueError,match='ACTIVITY_REVIEW_SCOPE'):
        trials._validate('activity',changed)


def test_activity_profile_requires_fill_type_remainder_negative_fence():
    result=trials._execute('activity')
    trials._validate('activity',result)
    assert result['contradictory_fill_remainder_rejected'] is True
    changed=copy.deepcopy(result)
    changed['contradictory_fill_remainder_rejected']=False
    with pytest.raises(ValueError,match='ACTIVITY_PROFILE'):
        trials._validate('activity',changed)


@pytest.mark.parametrize(('path','reason'), [
    (('intermediate_snapshot_notional_rejected',), 'ACTIVITY_PROFILE'),
    (('intermediate_snapshot_fill_time_rejected',), 'ACTIVITY_PROFILE'),
    (('intermediate_snapshot_prefix_after_time_rejected',), 'ACTIVITY_PROFILE'),
    (('intermediate_snapshot_successor_before_time_rejected',), 'ACTIVITY_PROFILE'),
    (('chronology_journals_unchanged',), 'ACTIVITY_PROFILE'),
    (('request_activity_link','intermediate_snapshot_notional_rejected'),
        'REQUEST_ACTIVITY_LINK'),
    (('request_activity_link',
        'intermediate_request_snapshot_notional_rejected'),
        'REQUEST_ACTIVITY_LINK'),
    (('request_activity_link',
        'intermediate_request_snapshot_fill_time_rejected'),
        'REQUEST_ACTIVITY_LINK'),
    (('request_activity_link','intermediate_snapshot_fill_time_rejected'),
        'REQUEST_ACTIVITY_LINK'),
    (('request_activity_link','intermediate_snapshot_prefix_after_time_rejected'),
        'REQUEST_ACTIVITY_LINK'),
    (('request_activity_link','intermediate_snapshot_successor_before_time_rejected'),
        'REQUEST_ACTIVITY_LINK'),
    (('request_activity_link','chronology_journals_unchanged'),
        'REQUEST_ACTIVITY_LINK'),
])
def test_activity_profile_requires_intermediate_snapshot_fences(
        path, reason):
    result=trials._execute('activity')
    trials._validate('activity',result)
    changed=copy.deepcopy(result)
    target=changed
    for key in path[:-1]:
        target=target[key]
    assert target[path[-1]] is True
    target[path[-1]]=False
    with pytest.raises(ValueError,match=reason):
        trials._validate('activity',changed)


def test_reconciliation_acceptance_profile_requires_exact_binding_and_no_authority():
    from nexus.paper_reconciliation_acceptance import fixture_report
    result=trials._execute('reconciliation_acceptance');trials._validate('reconciliation_acceptance',result)
    assert result['explicit_activity_sse_reconnect_budget'][
        'cursor_commit_durability_diagnostic_preserved'] is True
    for path,value,code in (
        (('account_evidence_bundle','changed_balance_difference_preserved'),False,'ACCOUNT_EVIDENCE_BUNDLE'),
        (('account_evidence_bundle','zero_fee_records_not_promoted'),False,'ACCOUNT_EVIDENCE_BUNDLE'),
        (('account_evidence_bundle','current_head_review_matches'),False,'ACCOUNT_EVIDENCE_BUNDLE'),
        (('account_evidence_bundle','public_summary_checked'),False,'ACCOUNT_EVIDENCE_BUNDLE'),
        (('account_evidence_bundle','stability_guard_bound'),False,'ACCOUNT_EVIDENCE_BUNDLE'),
        (('account_evidence_bundle','guarded_current_head_review_matches'),False,'ACCOUNT_EVIDENCE_BUNDLE'),
        (('account_evidence_bundle','guarded_public_summary_checked'),False,'ACCOUNT_EVIDENCE_BUNDLE'),
        (('account_evidence_bundle','guarded_declared_source_summary_checked'),False,'ACCOUNT_EVIDENCE_BUNDLE'),
        (('account_evidence_bundle','guarded_collection_timing_summary_checked'),False,'ACCOUNT_EVIDENCE_BUNDLE'),
        (('account_evidence_bundle','journal_file_fingerprints_rechecked'),False,'ACCOUNT_EVIDENCE_BUNDLE'),
        (('account_evidence_bundle','semantic_reader_failures_rechecked'),False,'ACCOUNT_EVIDENCE_BUNDLE'),
        (('account_evidence_bundle','private_extension'),True,'ACCOUNT_EVIDENCE_BUNDLE'),
        (('account_evidence_bundle','ready_for_routing'),True,'ACCOUNT_EVIDENCE_BUNDLE_AUTHORITY'),
        (('exact_account_response','private_extension'),True,'EXACT_ACCOUNT_RESPONSE'),
        (('exact_activity_response','private_extension'),True,'EXACT_ACTIVITY_RESPONSE'),
        (('provider_post_reconciliation','exact_post_activity_bound'),False,'PROVIDER_POST_RECONCILIATION'),
        (('provider_post_reconciliation','guarded_account_evidence_bound'),False,'PROVIDER_POST_RECONCILIATION'),
        (('provider_post_reconciliation','gross_only_residual_checked'),False,'PROVIDER_POST_RECONCILIATION'),
        (('provider_post_reconciliation','journal_file_fingerprints_rechecked'),False,'PROVIDER_POST_RECONCILIATION'),
        (('provider_post_reconciliation','semantic_reader_failures_rechecked'),False,'PROVIDER_POST_RECONCILIATION'),
        (('provider_post_reconciliation','unresolved_unknown_rejected'),False,'PROVIDER_POST_RECONCILIATION'),
        (('provider_post_reconciliation','private_extension'),True,'PROVIDER_POST_RECONCILIATION'),
        (('provider_post_reconciliation','ready_for_routing'),True,'PROVIDER_POST_RECONCILIATION_AUTHORITY'),
        (('provider_post_fee_references','accepted_receipt_partition_complete'),False,'PROVIDER_POST_FEE_REFERENCES'),
        (('provider_post_fee_references','all_retained_fees_explicitly_referenced'),False,'PROVIDER_POST_FEE_REFERENCES'),
        (('provider_post_fee_references','references_resolve_to_accepted_original_fills'),False,'PROVIDER_POST_FEE_REFERENCES'),
        (('provider_post_fee_references','journal_file_fingerprints_rechecked'),False,'PROVIDER_POST_FEE_REFERENCES'),
        (('provider_post_fee_references','semantic_reader_failures_rechecked'),False,'PROVIDER_POST_FEE_REFERENCES'),
        (('provider_post_fee_references','date_before_fill_day_rejected'),False,'PROVIDER_POST_FEE_REFERENCES'),
        (('provider_post_fee_references','unreferenced_fee_rejected'),False,'PROVIDER_POST_FEE_REFERENCES'),
        (('provider_post_fee_references','private_extension'),True,'PROVIDER_POST_FEE_REFERENCES'),
        (('provider_post_fee_references','fee_execution_links_verified'),True,'PROVIDER_POST_FEE_REFERENCES_AUTHORITY'),
        (('provider_post_known_fee_reserve','retained_known_fee_debits_covered'),False,'PROVIDER_POST_KNOWN_FEE_RESERVE'),
        (('provider_post_known_fee_reserve','known_fee_adjusted_closing_balances_match'),False,'PROVIDER_POST_KNOWN_FEE_RESERVE'),
        (('provider_post_known_fee_reserve','journal_file_fingerprints_rechecked'),False,'PROVIDER_POST_KNOWN_FEE_RESERVE'),
        (('provider_post_known_fee_reserve','semantic_reader_failures_rechecked'),False,'PROVIDER_POST_KNOWN_FEE_RESERVE'),
        (('provider_post_known_fee_reserve','primary_replay_matches'),False,'PROVIDER_POST_KNOWN_FEE_RESERVE'),
        (('provider_post_known_fee_reserve','private_extension'),True,'PROVIDER_POST_KNOWN_FEE_RESERVE'),
        (('provider_post_known_fee_reserve','spendable_funds_verified'),True,'PROVIDER_POST_KNOWN_FEE_RESERVE_AUTHORITY'),
        (('transport_uncertainty_matrix','post_unknown_outcome_retained_for_original_id'),False,'TRANSPORT_UNCERTAINTY_MATRIX'),
        (('transport_uncertainty_matrix','sse_emergency_stop_independent'),False,'TRANSPORT_UNCERTAINTY_MATRIX'),
        (('transport_uncertainty_matrix','surfaces_verified'),True,'TRANSPORT_UNCERTAINTY_MATRIX'),
        (('transport_uncertainty_matrix','private_extension'),True,'TRANSPORT_UNCERTAINTY_MATRIX'),
        (('transport_uncertainty_matrix','ready_for_routing'),True,'TRANSPORT_UNCERTAINTY_MATRIX_AUTHORITY'),
        (('supplied_activity_sse_links','exact_parent_link_bound'),False,'SUPPLIED_ACTIVITY_SSE_LINKS'),
        (('supplied_activity_sse_links','provider_source_attested'),True,'SUPPLIED_ACTIVITY_SSE_LINKS_AUTHORITY'),
        (('supplied_activity_sse_reconnect','duplicate_redelivery_idempotent'),False,'SUPPLIED_ACTIVITY_SSE_RECONNECT'),
        (('supplied_activity_sse_reconnect','cursor_persisted_durably'),True,'SUPPLIED_ACTIVITY_SSE_RECONNECT_AUTHORITY'),
        (('private_activity_sse_cursor_store','cold_restart_recovers_cursor'),False,'PRIVATE_ACTIVITY_SSE_CURSOR_STORE'),
        (('private_activity_sse_cursor_store','ready_for_routing'),True,'PRIVATE_ACTIVITY_SSE_CURSOR_STORE_AUTHORITY'),
        (('supplied_activity_sse_wire_session','heartbeat_and_linked_events_reviewed'),False,'SUPPLIED_ACTIVITY_SSE_WIRE_SESSION'),
        (('supplied_activity_sse_wire_session','actual_stream_connection'),True,'SUPPLIED_ACTIVITY_SSE_WIRE_SESSION_AUTHORITY'),
        (('explicit_activity_sse_transport','late_pre_open_safety_vetoes_network_silent'),False,'EXPLICIT_ACTIVITY_SSE_TRANSPORT'),
        (('explicit_activity_sse_transport','late_pre_open_time_budget_network_silent'),False,'EXPLICIT_ACTIVITY_SSE_TRANSPORT'),
        (('explicit_activity_sse_transport','bounded_segment_reviewed'),False,'EXPLICIT_ACTIVITY_SSE_TRANSPORT'),
        (('explicit_activity_sse_transport','ready_for_routing'),True,'EXPLICIT_ACTIVITY_SSE_TRANSPORT_AUTHORITY'),
        (('explicit_activity_sse_checkpoint','exact_head_checkpoint_committed'),False,'EXPLICIT_ACTIVITY_SSE_CHECKPOINT'),
        (('explicit_activity_sse_checkpoint','checkpoint_store_scope_pinned'),False,'EXPLICIT_ACTIVITY_SSE_CHECKPOINT'),
        (('explicit_activity_sse_checkpoint','checkpoint_exception_scope_pinned'),False,'EXPLICIT_ACTIVITY_SSE_CHECKPOINT'),
        (('explicit_activity_sse_checkpoint','semantic_review_exception_scope_pinned'),False,'EXPLICIT_ACTIVITY_SSE_CHECKPOINT'),
        (('explicit_activity_sse_checkpoint','malformed_checkpoint_acknowledgement_retained'),False,'EXPLICIT_ACTIVITY_SSE_CHECKPOINT'),
        (('explicit_activity_sse_checkpoint','cold_checkpoint_binding_disagreement_retained'),False,'EXPLICIT_ACTIVITY_SSE_CHECKPOINT'),
        (('explicit_activity_sse_checkpoint','cursor_file_replacement_rejected'),False,'EXPLICIT_ACTIVITY_SSE_CHECKPOINT'),
        (('explicit_activity_sse_checkpoint','cursor_directory_creation_rejected'),False,'EXPLICIT_ACTIVITY_SSE_CHECKPOINT'),
        (('explicit_activity_sse_checkpoint','ready_for_routing'),True,'EXPLICIT_ACTIVITY_SSE_CHECKPOINT_AUTHORITY'),
        (('explicit_activity_sse_reconnect_budget','first_failure_retained_without_retry'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','lost_reservation_ack_replays_without_provider_request'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','lost_retry_result_ack_replays_without_new_attempt'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','cursor_commit_durability_diagnostic_preserved'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','emergency_stop_blocks_before_reconnect_storage'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','control_callback_mutation_blocks_before_provider_request'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','control_callback_cursor_advance_blocks_before_provider_request'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','preopen_cross_store_cursor_advance_blocks_provider_request'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','provider_open_cursor_owner_blocks_competing_checkpoint'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','provider_open_owner_release_failure_closes_response'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','success_exception_rechecks_settled_files'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','failure_exception_rechecks_settled_files'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','pending_checkpoint_result_recovers_without_second_get'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','checkpoint_reconciliation_lost_result_ack_recovers_exactly_once'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','reconciliation_pins_budget_before_cursor_decision'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','reconciliation_exception_rechecks_entry_files'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','pending_checkpoint_exception_rechecks_settled_files'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','reconciliation_exception_rechecks_settled_files'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','checkpoint_reconciliation_replay_is_byte_stable'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','type_confused_replays_rejected'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','emergency_stop_retires_pending_without_external_access'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','emergency_stop_closes_retry_wait_without_new_attempt'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','emergency_stop_blocks_retry_schedule_during_result'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','provider_retry_after_extends_durable_backoff'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','provider_service_retry_after_extends_durable_backoff'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','attempt_completion_anchors_reconnect_cooldown'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','failed_clock_uncertainty_closes_from_trusted_admission'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','checkpoint_uncertainty_closes_without_retry_or_external_access'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','uncertain_outcome_closes_without_retry_or_external_access'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','uncertain_outcome_close_replay_is_byte_stable'),False,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET'),
        (('explicit_activity_sse_reconnect_budget','ready_for_routing'),True,'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET_AUTHORITY'),
        (('installed_activity_sse_acceptance','cold_restart_replays_completed_state'),False,'INSTALLED_ACTIVITY_SSE_ACCEPTANCE'),
        (('installed_activity_sse_acceptance','provider_source_attested'),True,'INSTALLED_ACTIVITY_SSE_ACCEPTANCE_AUTHORITY'),
        (('installed_activity_sse_failure_recovery','before_due_restart_denies_attempt'),False,'INSTALLED_ACTIVITY_SSE_FAILURE_RECOVERY'),
        (('installed_activity_sse_failure_recovery','stopped_restart_denies_due_attempt'),False,'INSTALLED_ACTIVITY_SSE_FAILURE_RECOVERY'),
        (('installed_activity_sse_failure_recovery','ready_for_routing'),True,'INSTALLED_ACTIVITY_SSE_FAILURE_RECOVERY_AUTHORITY'),
        (('installed_activity_sse_explicit_retry','explicit_retry_makes_one_get'),False,'INSTALLED_ACTIVITY_SSE_EXPLICIT_RETRY'),
        (('installed_activity_sse_explicit_retry','completed_restart_denies_third_attempt'),False,'INSTALLED_ACTIVITY_SSE_EXPLICIT_RETRY'),
        (('installed_activity_sse_explicit_retry','ready_for_routing'),True,'INSTALLED_ACTIVITY_SSE_EXPLICIT_RETRY_AUTHORITY'),
        (('installed_activity_sse_revoked_retry','revoked_retry_fails_before_get'),False,'INSTALLED_ACTIVITY_SSE_REVOKED_RETRY'),
        (('installed_activity_sse_revoked_retry','restored_retry_makes_one_get'),False,'INSTALLED_ACTIVITY_SSE_REVOKED_RETRY'),
        (('installed_activity_sse_revoked_retry','ready_for_routing'),True,'INSTALLED_ACTIVITY_SSE_REVOKED_RETRY_AUTHORITY'),
        (('installed_activity_sse_rotated_inflight','inflight_rotation_requires_durable_review'),False,'INSTALLED_ACTIVITY_SSE_ROTATED_INFLIGHT'),
        (('installed_activity_sse_rotated_inflight','independent_stop_process_is_local_only'),False,'INSTALLED_ACTIVITY_SSE_ROTATED_INFLIGHT'),
        (('installed_activity_sse_rotated_inflight','independent_stop_preserves_rotation_review'),False,'INSTALLED_ACTIVITY_SSE_ROTATED_INFLIGHT'),
        (('installed_activity_sse_rotated_inflight','rotated_retry_denied_before_get'),False,'INSTALLED_ACTIVITY_SSE_ROTATED_INFLIGHT'),
        (('installed_activity_sse_rotated_inflight','ready_for_routing'),True,'INSTALLED_ACTIVITY_SSE_ROTATED_INFLIGHT_AUTHORITY'),
        (('exact_response_bundle','session_tail_required'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','full_private_file_set_rechecked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','semantic_reader_failures_rechecked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','semantic_reader_mutation_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','bounded_adjacent_session_start_gap'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','delayed_adjacent_session_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','component_session_timing_envelopes_match'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','outside_session_timing_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','adjacent_account_fields_match'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','adjacent_account_discontinuity_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','overlapping_order_identities_match'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','shared_order_identity_bound'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','cross_response_order_identity_conflict_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','overlapping_order_progress_monotonic'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','shared_order_progress_bound'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','cross_response_order_time_regression_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','cross_response_order_fill_regression_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','cross_response_order_status_regression_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','overlapping_order_fill_deltas_bound'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','retained_fill_limit_prices_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','activity_only_order_average_limit_prices_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','complete_activity_only_fill_averages_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','unobserved_activity_fill_average_limits_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','activity_only_fill_order_update_bounds_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','retained_fill_type_remainders_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','retained_activity_fill_deltas_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','shared_order_fill_delta_bound'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','cross_response_order_fill_activity_missing_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','cross_response_order_fill_activity_gap_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','cross_response_order_fill_activity_time_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','cross_response_order_fill_average_disagreement_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','overlapping_order_fill_activities_partitioned'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','shared_order_fill_partition_bound'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','late_historical_fill_activity_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','repeated_cumulative_fill_state_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','cumulative_fill_time_regression_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','cumulative_fill_remaining_conflict_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','fill_requested_quantity_disagreement_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','activity_requested_quantity_changed_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','activity_limit_price_changed_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','fill_limit_price_disagreement_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','partial_fill_without_remainder_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','terminal_fill_with_remainder_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','activity_only_fill_chain_gap_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','activity_only_fill_after_order_update_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','activity_only_average_limit_disagreement_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','activity_only_complete_fill_average_disagreement_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','activity_only_unobserved_average_limit_disagreement_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','activity_only_unobserved_average_invalid_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','filled_status_quantity_disagreement_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','completion_status_disagreement_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','reported_fee_references_consistent'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','reported_fee_reference_bound'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','reported_fee_exact_timestamp_chronology_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','reported_fee_exact_timestamp_capture_upper_bound_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','retained_fee_exact_timestamp_capture_upper_bound_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','retained_order_update_collection_start_upper_bound_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','reported_account_order_update_capture_upper_bound_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','retained_fill_timestamp_page_receipt_upper_bound_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','retained_fee_exact_timestamp_page_receipt_upper_bound_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','retained_exact_activity_page_receipt_upper_bound_checked'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','page_receipt_exact_activity_scope_bound'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','unreferenced_fee_capture_scope_bound'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','reported_fee_date_only_scope_preserved'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','fee_date_before_fill_day_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','fee_execution_reference_unknown_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','fee_reference_disagreement_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','fee_reference_partial_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','fee_timestamp_before_fill_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','fee_timestamp_after_capture_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','order_update_after_collection_start_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','account_order_update_after_capture_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','unreferenced_fee_timestamp_after_capture_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','fill_timestamp_after_page_receipt_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','fee_timestamp_after_page_receipt_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','retained_activity_order_fill_semantics_bound'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','activity_only_order_fill_semantic_disagreement_rejected'),False,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','private_extension'),True,'EXACT_RESPONSE_BUNDLE'),
        (('exact_response_bundle','ready_for_routing'),True,'EXACT_RESPONSE_BUNDLE_AUTHORITY'),
        (('journals_unchanged',),False,'RECONCILIATION_ACCEPTANCE_REPLAY'),
        (('out_of_window_observations_rejected',),False,'RECONCILIATION_ACCEPTANCE_REPLAY'),
        (('complete_accepted_history_replayed',),False,'RECONCILIATION_ACCEPTANCE_BINDING'),
        (('accepted_pacing_request_targets_bound',),False,'RECONCILIATION_ACCEPTANCE_BINDING'),
        (('declared_windows_cover_observation_envelope',),False,'RECONCILIATION_ACCEPTANCE_BINDING'),
        (('journal_file_fingerprints_rechecked',),False,'RECONCILIATION_ACCEPTANCE_BINDING'),
        (('journal_file_identities_rechecked',),False,'RECONCILIATION_ACCEPTANCE_BINDING'),
        (('journal_store_bindings_rechecked',),False,'RECONCILIATION_ACCEPTANCE_BINDING'),
        (('semantic_reader_failures_rechecked',),False,'RECONCILIATION_ACCEPTANCE_BINDING'),
        (('selected_journal_leaf_links_rejected',),False,'RECONCILIATION_ACCEPTANCE_BINDING'),
        (('identity_replacement_failure_rejected',),False,'RECONCILIATION_ACCEPTANCE_BINDING'),
        (('store_retarget_rejected',),False,'RECONCILIATION_ACCEPTANCE_BINDING'),
        (('stability_guard_bound',),False,'RECONCILIATION_STABILITY_GUARD'),
        (('guard_declared_sources_agree',),False,'RECONCILIATION_STABILITY_GUARD'),
        (('declared_source_mismatch_rejected',),False,'RECONCILIATION_STABILITY_GUARD'),
        (('unavailable_position_balance_rejected',),False,'RECONCILIATION_STABILITY_GUARD'),
        (('cash_buying_power_divergence_rejected',),False,'RECONCILIATION_STABILITY_GUARD'),
        (('guard_retained_fill_events_absent',),False,'RECONCILIATION_STABILITY_GUARD'),
        (('guard_collection_observed_fill_events_absent',),False,'RECONCILIATION_STABILITY_GUARD'),
        (('late_collected_historical_fill_rejected',),False,'RECONCILIATION_STABILITY_GUARD'),
        (('guard_collection_observed_fee_events_absent',),False,'RECONCILIATION_STABILITY_GUARD'),
        (('late_collected_historical_fee_rejected',),False,'RECONCILIATION_STABILITY_GUARD'),
        (('guard_retained_fee_date_overlaps_absent',),False,'RECONCILIATION_STABILITY_GUARD'),
        (('guard_fee_date_overlap_detected',),False,'RECONCILIATION_STABILITY_GUARD'),
        (('guard_observation_windows_verified_quiet',),True,'RECONCILIATION_ACCEPTANCE_AUTHORITY'),
        (('requested_window_boundaries_verified',),True,'RECONCILIATION_ACCEPTANCE_AUTHORITY'),
        (('broker_account_reconciled',),True,'RECONCILIATION_ACCEPTANCE_AUTHORITY')):
        changed=copy.deepcopy(result);target=changed
        for key in path[:-1]:target=target[key]
        target[path[-1]]=value
        with pytest.raises(ValueError,match=code):
            trials._validate('reconciliation_acceptance',changed)
    changed=copy.deepcopy(result)
    changed['explicit_activity_sse_reconnect_budget'][
        'provider_retry_after_extends_durable_backoff']=False
    with pytest.raises(ValueError,match=(
            '^RELEASE_TRIAL_EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET_'
            'PROVIDER_RETRY_AFTER_EXTENDS_DURABLE_BACKOFF$')):
        trials._validate('reconciliation_acceptance',changed)
    changed=copy.deepcopy(result)
    changed['explicit_activity_sse_reconnect_budget'][
        'unreviewed_private_extension']=True
    with pytest.raises(ValueError,match=(
            '^RELEASE_TRIAL_EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET_SCHEMA$')):
        trials._validate('reconciliation_acceptance',changed)
    changed=copy.deepcopy(result)
    del changed['explicit_activity_sse_reconnect_budget'][
        'no_private_identifier_or_credential_echo']
    with pytest.raises(ValueError,match=(
            '^RELEASE_TRIAL_EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET_SCHEMA$')):
        trials._validate('reconciliation_acceptance',changed)
    class ReconnectBudgetMapping(dict):
        pass
    changed=copy.deepcopy(result)
    changed['explicit_activity_sse_reconnect_budget']=ReconnectBudgetMapping(
        changed['explicit_activity_sse_reconnect_budget'])
    with pytest.raises(ValueError,match=(
            '^RELEASE_TRIAL_EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET_SCHEMA$')):
        trials._validate('reconciliation_acceptance',changed)
    class ResponseBundleMapping(dict):
        pass
    changed=copy.deepcopy(result)
    changed['exact_response_bundle']=ResponseBundleMapping(
        changed['exact_response_bundle'])
    with pytest.raises(ValueError,match='EXACT_RESPONSE_BUNDLE'):
        trials._validate('reconciliation_acceptance',changed)
    changed=copy.deepcopy(result);changed['private_extension']=True
    with pytest.raises(ValueError,match='RECONCILIATION_ACCEPTANCE_SCHEMA'):
        trials._validate('reconciliation_acceptance',changed)
    class ReconciliationMapping(dict):
        pass
    changed=ReconciliationMapping(copy.deepcopy(result))
    with pytest.raises(ValueError,match='RECONCILIATION_ACCEPTANCE_SCHEMA'):
        trials._validate('reconciliation_acceptance',changed)


@pytest.fixture(scope='module')
def activity_sse_release_result():
    return trials._execute('reconciliation_acceptance')


@pytest.mark.parametrize('mutation',('extra','missing'))
def test_reconciliation_top_level_schema_does_not_trust_producer_keys(
        activity_sse_release_result,monkeypatch,mutation):
    import nexus.paper_reconciliation_acceptance as producer
    result=copy.deepcopy(activity_sse_release_result)
    public_keys=set(producer.PUBLIC_FIXTURE_KEYS)
    if mutation=='extra':
        result['unreviewed_private_extension']=True
        public_keys.add('unreviewed_private_extension')
    else:
        result.pop('legacy_baseline_absent')
        public_keys.remove('legacy_baseline_absent')
        monkeypatch.setattr(producer,'FIXTURE_CHECKS',tuple(
            key for key in producer.FIXTURE_CHECKS
            if key!='legacy_baseline_absent'))
    monkeypatch.setattr(producer,'PUBLIC_FIXTURE_KEYS',frozenset(public_keys))

    with pytest.raises(ValueError,match=(
            '^RELEASE_TRIAL_RECONCILIATION_ACCEPTANCE_SCHEMA$')):
        trials._validate('reconciliation_acceptance',result)


def test_reconciliation_top_level_schema_does_not_trust_producer_authorities(
        activity_sse_release_result,monkeypatch):
    import nexus.paper_reconciliation_acceptance as producer
    result=copy.deepcopy(activity_sse_release_result)
    result.pop('actual_provider_access')
    monkeypatch.setattr(producer,'FIXTURE_AUTHORITY_FLAGS',tuple(
        key for key in producer.FIXTURE_AUTHORITY_FLAGS
        if key!='actual_provider_access'))
    monkeypatch.setattr(producer,'PUBLIC_FIXTURE_KEYS',frozenset(
        key for key in producer.PUBLIC_FIXTURE_KEYS
        if key!='actual_provider_access'))

    with pytest.raises(ValueError,match=(
            '^RELEASE_TRIAL_RECONCILIATION_ACCEPTANCE_SCHEMA$')):
        trials._validate('reconciliation_acceptance',result)


@pytest.mark.parametrize(('module_name','component','authority_constant',
        'authority_key','code'), (
    ('nexus.paper_account_evidence_review','account_evidence_bundle','FLAGS',
        'source_attested','RELEASE_TRIAL_ACCOUNT_EVIDENCE_BUNDLE_SCHEMA'),
    ('nexus.paper_account_response_review','exact_account_response','FLAGS',
        'source_attested','RELEASE_TRIAL_EXACT_ACCOUNT_RESPONSE_SCHEMA'),
    ('nexus.paper_activity_response_review','exact_activity_response','FLAGS',
        'source_attested','RELEASE_TRIAL_EXACT_ACTIVITY_RESPONSE_SCHEMA'),
    ('nexus.paper_response_bundle_review','exact_response_bundle','FLAGS',
        'source_attested','RELEASE_TRIAL_EXACT_RESPONSE_BUNDLE_SCHEMA'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'AUTHORITY_FLAGS','provider_source_attested',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX_SCHEMA'),
))
@pytest.mark.parametrize('mutation',('extra','missing'))
def test_reconciliation_release_schemas_do_not_trust_producer_keys(
        activity_sse_release_result,monkeypatch,module_name,component,
        authority_constant,authority_key,code,mutation):
    producer=__import__(module_name,fromlist=['PUBLIC_FIXTURE_KEYS'])
    result=copy.deepcopy(activity_sse_release_result)
    public_keys=set(producer.PUBLIC_FIXTURE_KEYS)
    if mutation=='extra':
        result[component]['unreviewed_private_extension']=True
        public_keys.add('unreviewed_private_extension')
    else:
        result[component].pop(authority_key)
        public_keys.remove(authority_key)
        monkeypatch.setattr(producer,authority_constant,tuple(
            key for key in getattr(producer,authority_constant)
            if key!=authority_key))
    monkeypatch.setattr(producer,'PUBLIC_FIXTURE_KEYS',frozenset(public_keys))

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('reconciliation_acceptance',result)


@pytest.mark.parametrize(('module_name','component','authority_constant',
        'authority_key','code'), (
    ('nexus.paper_account_evidence_review','account_evidence_bundle','FLAGS',
        'source_attested','RELEASE_TRIAL_ACCOUNT_EVIDENCE_BUNDLE_AUTHORITY'),
    ('nexus.paper_account_response_review','exact_account_response','FLAGS',
        'source_attested','RELEASE_TRIAL_EXACT_ACCOUNT_RESPONSE_AUTHORITY'),
    ('nexus.paper_activity_response_review','exact_activity_response','FLAGS',
        'source_attested','RELEASE_TRIAL_EXACT_ACTIVITY_RESPONSE_AUTHORITY'),
    ('nexus.paper_response_bundle_review','exact_response_bundle','FLAGS',
        'source_attested','RELEASE_TRIAL_EXACT_RESPONSE_BUNDLE_AUTHORITY'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'AUTHORITY_FLAGS','provider_source_attested',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX_AUTHORITY'),
))
def test_reconciliation_release_authority_does_not_trust_producer_flags(
        activity_sse_release_result,monkeypatch,module_name,component,
        authority_constant,authority_key,code):
    producer=__import__(module_name,fromlist=[authority_constant])
    result=copy.deepcopy(activity_sse_release_result)
    result[component][authority_key]=True
    monkeypatch.setattr(producer,authority_constant,tuple(
        key for key in getattr(producer,authority_constant)
        if key!=authority_key))

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('reconciliation_acceptance',result)


@pytest.mark.parametrize(('module_name','component','check_constant','check_key',
        'code'), (
    ('nexus.paper_account_response_review','exact_account_response','CHECKS',
        'review_checked','RELEASE_TRIAL_EXACT_ACCOUNT_RESPONSE'),
    ('nexus.paper_activity_response_review','exact_activity_response','CHECKS',
        'review_checked','RELEASE_TRIAL_EXACT_ACTIVITY_RESPONSE'),
    ('nexus.paper_response_bundle_review','exact_response_bundle',
        'FIXTURE_CHECKS','retained_order_update_capture_upper_bound_checked',
        'RELEASE_TRIAL_EXACT_RESPONSE_BUNDLE'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS','get_permission_revocation_retained_pending_without_retry',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS','get_permission_check_failure_retained_pending_without_retry',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS','get_clock_check_failure_retained_pending_without_retry',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS',
        'get_recovery_permission_check_failure_retained_pending_without_retry',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS',
        'get_recovery_clock_check_failure_retained_pending_without_retry',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS',
        'get_recovery_post_commit_permission_loss_retained_without_retry',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS',
        'get_recovery_post_commit_clock_failure_retained_without_retry',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS','get_credential_revocation_retained_pending_without_retry',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS','get_credential_change_blocks_next_request',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS','get_credential_check_failure_retained_pending_without_retry',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS',
        'get_recovery_credential_check_failure_retained_pending_without_retry',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS',
        'get_recovery_post_commit_credential_failure_retained_without_retry',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS','recovery_terminal_result_head_advance_blocked',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
    ('nexus.paper_transport_uncertainty_matrix','transport_uncertainty_matrix',
        'CHECKS','recovery_terminal_result_forgery_blocked',
        'RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX'),
))
def test_reconciliation_release_checks_do_not_trust_producer_lists(
        activity_sse_release_result,monkeypatch,module_name,component,
        check_constant,check_key,code):
    producer=__import__(module_name,fromlist=[check_constant])
    result=copy.deepcopy(activity_sse_release_result)
    result[component][check_key]=False
    monkeypatch.setattr(producer,check_constant,tuple(
        key for key in getattr(producer,check_constant) if key!=check_key))

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('reconciliation_acceptance',result)


def test_transport_release_scope_does_not_trust_producer_constants(
        activity_sse_release_result,monkeypatch):
    import nexus.paper_transport_uncertainty_matrix as producer
    result=copy.deepcopy(activity_sse_release_result)
    matrix=result['transport_uncertainty_matrix']
    matrix['mode']='UNREVIEWED_MODE'
    matrix['source']='UNREVIEWED_SOURCE'
    matrix['limitations']='synthetic evidence promoted to acceptance'
    monkeypatch.setattr(producer,'MODE',matrix['mode'])
    monkeypatch.setattr(producer,'SOURCE',matrix['source'])
    monkeypatch.setattr(producer,'LIMITATIONS',matrix['limitations'])

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX$'):
        trials._validate('reconciliation_acceptance',result)


def test_transport_release_accepts_exact_component_digest_references(
        activity_sse_release_result):
    result=copy.deepcopy(activity_sse_release_result)
    labels=set(result['transport_uncertainty_matrix'][
        'component_report_sha256'])

    assert 'get_epoch_revocation' in labels
    assert 'get_credential_revocation' not in labels

    trials._validate('reconciliation_acceptance',result)


@pytest.mark.parametrize('mutation',(
    'wrong_digest','invalid','missing','extra','subclass'))
def test_transport_release_rejects_invalid_component_digest_references(
        activity_sse_release_result,mutation):
    result=copy.deepcopy(activity_sse_release_result)
    digests=result['transport_uncertainty_matrix'][
        'component_report_sha256']
    if mutation=='wrong_digest':
        digests['post_transport']='0'*64
    elif mutation=='invalid':
        digests['post_transport']='A'*64
    elif mutation=='missing':
        digests.pop('post_transport')
    elif mutation=='extra':
        digests['private_component']='0'*64
    else:
        class DigestMapping(dict):
            pass
        result['transport_uncertainty_matrix'][
            'component_report_sha256']=DigestMapping(digests)

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_TRANSPORT_UNCERTAINTY_MATRIX$'):
        trials._validate('reconciliation_acceptance',result)


@pytest.mark.parametrize(('module_name','component','code'), (
    ('nexus.paper_provider_post_reconciliation_review',
        'provider_post_reconciliation',
        'RELEASE_TRIAL_PROVIDER_POST_RECONCILIATION_SCHEMA'),
    ('nexus.paper_provider_post_fee_reference_review',
        'provider_post_fee_references',
        'RELEASE_TRIAL_PROVIDER_POST_FEE_REFERENCES_SCHEMA'),
    ('nexus.paper_provider_post_known_fee_reserve_review',
        'provider_post_known_fee_reserve',
        'RELEASE_TRIAL_PROVIDER_POST_KNOWN_FEE_RESERVE_SCHEMA'),
))
@pytest.mark.parametrize('mutation',('extra','missing'))
def test_provider_post_release_schemas_do_not_trust_producer_keys(
        activity_sse_release_result,monkeypatch,module_name,component,code,
        mutation):
    producer=__import__(module_name,fromlist=['PUBLIC_FIXTURE_KEYS'])
    result=copy.deepcopy(activity_sse_release_result)
    public_keys=set(producer.PUBLIC_FIXTURE_KEYS)
    if mutation=='extra':
        result[component]['unreviewed_private_extension']=True
        public_keys.add('unreviewed_private_extension')
    else:
        result[component].pop('source_attested')
        public_keys.remove('source_attested')
        monkeypatch.setattr(producer,'FLAGS',tuple(
            key for key in producer.FLAGS if key!='source_attested'))
    monkeypatch.setattr(producer,'PUBLIC_FIXTURE_KEYS',frozenset(public_keys))

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('reconciliation_acceptance',result)


@pytest.mark.parametrize(('module_name','component','code'), (
    ('nexus.paper_provider_post_reconciliation_review',
        'provider_post_reconciliation',
        'RELEASE_TRIAL_PROVIDER_POST_RECONCILIATION_AUTHORITY'),
    ('nexus.paper_provider_post_fee_reference_review',
        'provider_post_fee_references',
        'RELEASE_TRIAL_PROVIDER_POST_FEE_REFERENCES_AUTHORITY'),
    ('nexus.paper_provider_post_known_fee_reserve_review',
        'provider_post_known_fee_reserve',
        'RELEASE_TRIAL_PROVIDER_POST_KNOWN_FEE_RESERVE_AUTHORITY'),
))
def test_provider_post_release_authority_does_not_trust_producer_flags(
        activity_sse_release_result,monkeypatch,module_name,component,code):
    producer=__import__(module_name,fromlist=['FLAGS'])
    result=copy.deepcopy(activity_sse_release_result)
    result[component]['source_attested']=True
    monkeypatch.setattr(producer,'FLAGS',())

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('reconciliation_acceptance',result)


@pytest.mark.parametrize(('component','code'), (
    ('installed_activity_sse_acceptance',
        'RELEASE_TRIAL_INSTALLED_ACTIVITY_SSE_ACCEPTANCE_SCHEMA'),
    ('installed_activity_sse_failure_recovery',
        'RELEASE_TRIAL_INSTALLED_ACTIVITY_SSE_FAILURE_RECOVERY_SCHEMA'),
    ('installed_activity_sse_explicit_retry',
        'RELEASE_TRIAL_INSTALLED_ACTIVITY_SSE_EXPLICIT_RETRY_SCHEMA'),
    ('installed_activity_sse_revoked_retry',
        'RELEASE_TRIAL_INSTALLED_ACTIVITY_SSE_REVOKED_RETRY_SCHEMA'),
    ('installed_activity_sse_rotated_inflight',
        'RELEASE_TRIAL_INSTALLED_ACTIVITY_SSE_ROTATED_INFLIGHT_SCHEMA'),
))
@pytest.mark.parametrize('mutation',('extra','missing','mapping'))
def test_installed_activity_sse_release_reports_require_exact_builtin_schema(
        activity_sse_release_result,component,code,mutation):
    result=copy.deepcopy(activity_sse_release_result)
    report=result[component]
    if mutation=='extra':
        report['unreviewed_private_extension']=True
    elif mutation=='missing':
        report.pop('historical_or_synthetic_performance_predicts_profit')
    else:
        class ReportMapping(dict):
            pass
        result[component]=ReportMapping(report)
    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('reconciliation_acceptance',result)


def test_installed_activity_sse_release_authority_does_not_trust_producer_flags(
        activity_sse_release_result,monkeypatch):
    import nexus.paper_activity_sse_acceptance_evidence as producer
    result=copy.deepcopy(activity_sse_release_result)
    result['installed_activity_sse_acceptance']['provider_source_attested']=True
    monkeypatch.setattr(producer,'AUTHORITY_FLAGS',())

    with pytest.raises(ValueError,match=(
            '^RELEASE_TRIAL_INSTALLED_ACTIVITY_SSE_ACCEPTANCE_AUTHORITY$')):
        trials._validate('reconciliation_acceptance',result)


@pytest.mark.parametrize(('component','code'), (
    ('supplied_activity_sse_links',
        'RELEASE_TRIAL_SUPPLIED_ACTIVITY_SSE_LINKS_SCHEMA'),
    ('supplied_activity_sse_reconnect',
        'RELEASE_TRIAL_SUPPLIED_ACTIVITY_SSE_RECONNECT_SCHEMA'),
    ('private_activity_sse_cursor_store',
        'RELEASE_TRIAL_PRIVATE_ACTIVITY_SSE_CURSOR_STORE_SCHEMA'),
    ('supplied_activity_sse_wire_session',
        'RELEASE_TRIAL_SUPPLIED_ACTIVITY_SSE_WIRE_SESSION_SCHEMA'),
    ('explicit_activity_sse_transport',
        'RELEASE_TRIAL_EXPLICIT_ACTIVITY_SSE_TRANSPORT_SCHEMA'),
    ('explicit_activity_sse_checkpoint',
        'RELEASE_TRIAL_EXPLICIT_ACTIVITY_SSE_CHECKPOINT_SCHEMA'),
))
@pytest.mark.parametrize('mutation',('extra','missing','mapping'))
def test_upstream_activity_sse_release_reports_require_exact_builtin_schema(
        activity_sse_release_result,component,code,mutation):
    result=copy.deepcopy(activity_sse_release_result)
    report=result[component]
    if mutation=='extra':
        report['unreviewed_private_extension']=True
    elif mutation=='missing':
        report.pop('source')
    else:
        class ReportMapping(dict):
            pass
        result[component]=ReportMapping(report)
    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('reconciliation_acceptance',result)


def test_explicit_activity_sse_transport_requires_no_actual_stream_connection(
        activity_sse_release_result):
    result=copy.deepcopy(activity_sse_release_result)
    result['explicit_activity_sse_transport']['actual_stream_connection']=True

    with pytest.raises(ValueError,match=(
            '^RELEASE_TRIAL_EXPLICIT_ACTIVITY_SSE_TRANSPORT_AUTHORITY$')):
        trials._validate('reconciliation_acceptance',result)


@pytest.mark.parametrize(('module_name','component','code'), (
    ('nexus.alpaca_activity_sse_review','supplied_activity_sse_links',
        'RELEASE_TRIAL_SUPPLIED_ACTIVITY_SSE_LINKS_AUTHORITY'),
    ('nexus.alpaca_activity_sse_reconnect_review',
        'supplied_activity_sse_reconnect',
        'RELEASE_TRIAL_SUPPLIED_ACTIVITY_SSE_RECONNECT_AUTHORITY'),
    ('nexus.alpaca_activity_sse_cursor_store',
        'private_activity_sse_cursor_store',
        'RELEASE_TRIAL_PRIVATE_ACTIVITY_SSE_CURSOR_STORE_AUTHORITY'),
    ('nexus.alpaca_activity_sse_wire_review',
        'supplied_activity_sse_wire_session',
        'RELEASE_TRIAL_SUPPLIED_ACTIVITY_SSE_WIRE_SESSION_AUTHORITY'),
    ('nexus.alpaca_activity_sse_checkpoint',
        'explicit_activity_sse_checkpoint',
        'RELEASE_TRIAL_EXPLICIT_ACTIVITY_SSE_CHECKPOINT_AUTHORITY'),
    ('nexus.alpaca_activity_sse_reconnect_budget',
        'explicit_activity_sse_reconnect_budget',
        'RELEASE_TRIAL_EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET_AUTHORITY'),
))
def test_upstream_activity_sse_release_authority_does_not_trust_producer_flags(
        activity_sse_release_result,monkeypatch,module_name,component,code):
    producer=__import__(module_name,fromlist=['FLAGS'])
    result=copy.deepcopy(activity_sse_release_result)
    result[component]['provider_source_attested']=True
    monkeypatch.setattr(producer,'FLAGS',())

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('reconciliation_acceptance',result)


def test_activity_acceptance_snapshot_covers_main_rollback_wal_and_shm_files(tmp_path):
    from nexus.paper_activity_acceptance_evidence import _sqlite_files_snapshot
    expected=[]
    for name in ('pacing.sqlite3','activity.sqlite3','acceptance.sqlite3'):
        for suffix in ('','-journal','-wal','-shm'):
            path=tmp_path/(name+suffix);path.write_bytes((name+suffix).encode())
            expected.append(name+suffix)
    before=_sqlite_files_snapshot(tmp_path)
    assert [entry[0] for entry in before]==expected
    (tmp_path/'acceptance.sqlite3-journal').write_bytes(b'changed')
    assert _sqlite_files_snapshot(tmp_path)!=before
    (tmp_path/'acceptance.sqlite3-journal').unlink()
    assert _sqlite_files_snapshot(tmp_path)!=before


@pytest.fixture(scope='module')
def balance_release_result():
    return trials._execute('balance')


@pytest.mark.parametrize(('module_name','component','keys_name','code'),(
    ('nexus.broker_balance_review',None,'PUBLIC_FIXTURE_KEYS',
        'RELEASE_TRIAL_BALANCE_PROFILE_SCHEMA'),
    ('nexus.broker_balance_review','review','REVIEW_PUBLIC_KEYS',
        'RELEASE_TRIAL_BALANCE_REVIEW_SCHEMA'),
    ('nexus.broker_fee_projection','timestamp_profile','TIMESTAMP_PUBLIC_KEYS',
        'RELEASE_TRIAL_BALANCE_TIMESTAMP_SCHEMA'),
))
def test_balance_release_schemas_do_not_trust_producer_extra_keys(
        balance_release_result,monkeypatch,module_name,component,keys_name,code):
    producer=__import__(module_name,fromlist=[keys_name])
    result=copy.deepcopy(balance_release_result)
    target=result if component is None else result[component]
    target['unreviewed_private_extension']=True
    monkeypatch.setattr(producer,keys_name,frozenset((
        *getattr(producer,keys_name),'unreviewed_private_extension')))

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('balance',result)


@pytest.mark.parametrize(('module_name','component','keys_name','key','code'),(
    ('nexus.broker_balance_review',None,'PUBLIC_FIXTURE_KEYS','source',
        'RELEASE_TRIAL_BALANCE_PROFILE_SCHEMA'),
    ('nexus.broker_balance_review','review','REVIEW_PUBLIC_KEYS',
        'account_fields_double_checked','RELEASE_TRIAL_BALANCE_REVIEW_SCHEMA'),
    ('nexus.broker_fee_projection','timestamp_profile','TIMESTAMP_PUBLIC_KEYS',
        'timezone_canonical_digest_stable','RELEASE_TRIAL_BALANCE_TIMESTAMP_SCHEMA'),
))
def test_balance_release_schemas_do_not_trust_producer_missing_keys(
        balance_release_result,monkeypatch,module_name,component,keys_name,key,
        code):
    producer=__import__(module_name,fromlist=[keys_name])
    result=copy.deepcopy(balance_release_result)
    target=result if component is None else result[component]
    target.pop(key)
    monkeypatch.setattr(producer,keys_name,frozenset(
        field for field in getattr(producer,keys_name) if field!=key))

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('balance',result)


def test_balance_release_negative_fences_do_not_trust_producer_checks(
        balance_release_result,monkeypatch):
    import nexus.broker_balance_review as producer
    result=copy.deepcopy(balance_release_result)
    result['negative_checks'].pop('strict_projection_order_terms_enforced')
    monkeypatch.setattr(producer,'NEGATIVE_CHECKS',tuple(
        key for key in producer.NEGATIVE_CHECKS
        if key!='strict_projection_order_terms_enforced'))

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_BALANCE_NEGATIVE_SCHEMA$'):
        trials._validate('balance',result)


def test_balance_release_timestamp_fences_do_not_trust_producer_checks(
        balance_release_result,monkeypatch):
    import nexus.broker_fee_projection as producer
    result=copy.deepcopy(balance_release_result)
    result['timestamp_profile'].pop('rest_nanoseconds_preserved')
    monkeypatch.setattr(producer,'TIMESTAMP_CHECKS',tuple(
        key for key in producer.TIMESTAMP_CHECKS
        if key!='rest_nanoseconds_preserved'))
    monkeypatch.setattr(producer,'TIMESTAMP_PUBLIC_KEYS',frozenset(
        key for key in producer.TIMESTAMP_PUBLIC_KEYS
        if key!='rest_nanoseconds_preserved'))

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_BALANCE_TIMESTAMP_SCHEMA$'):
        trials._validate('balance',result)


@pytest.mark.parametrize(('module_name','component','flags_name','key','code'),(
    ('nexus.broker_balance_review','review','REVIEW_FLAGS','holds_reconciled',
        'RELEASE_TRIAL_BALANCE_AUTHORITY'),
    ('nexus.broker_fee_projection','timestamp_profile','TIMESTAMP_FLAGS',
        'release_approved','RELEASE_TRIAL_BALANCE_TIMESTAMP_AUTHORITY'),
))
def test_balance_release_authority_does_not_trust_producer_flags(
        balance_release_result,monkeypatch,module_name,component,flags_name,key,
        code):
    producer=__import__(module_name,fromlist=[flags_name])
    result=copy.deepcopy(balance_release_result)
    result[component][key]=True
    monkeypatch.setattr(producer,flags_name,tuple(
        field for field in getattr(producer,flags_name) if field!=key))

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('balance',result)


def test_balance_release_scope_does_not_trust_producer_limitations(
        balance_release_result,monkeypatch):
    import nexus.broker_balance_review as producer
    result=copy.deepcopy(balance_release_result)
    result['review']['limitations']='supplied evidence promoted to spendable funds'
    monkeypatch.setattr(producer,'REVIEW_LIMITATIONS',
        result['review']['limitations'])

    with pytest.raises(ValueError,match='^RELEASE_TRIAL_BALANCE_REVIEW_SCOPE$'):
        trials._validate('balance',result)


def test_balance_release_requires_exact_unverified_review_reasons(
        balance_release_result):
    unexpected=copy.deepcopy(balance_release_result)
    unexpected['review']['review_reasons'].append(
        'OPEN_ORDER_HISTORY_SNAPSHOT_DISAGREEMENT')
    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_BALANCE_REVIEW_REASONS$'):
        trials._validate('balance',unexpected)

    missing=copy.deepcopy(balance_release_result)
    missing['review']['review_reasons'].remove(
        'ACCOUNT_SNAPSHOT_SOURCE_UNVERIFIED')
    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_BALANCE_REVIEW_REASONS$'):
        trials._validate('balance',missing)


@pytest.mark.parametrize(('path','value','code'),(
    (('account_sha256',),'0'*64,
        'RELEASE_TRIAL_BALANCE_REVIEW_BINDING'),
    (('input_sha256',),'0'*64,
        'RELEASE_TRIAL_BALANCE_REVIEW_BINDING'),
    (('observed_inventory','private_extension'),True,
        'RELEASE_TRIAL_BALANCE_REVIEW_INVENTORY_SCHEMA'),
    (('observed_inventory','reported_cash'),'0',
        'RELEASE_TRIAL_BALANCE_REVIEW_ACCOUNTING'),
    (('open_order_terms','private_extension'),True,
        'RELEASE_TRIAL_BALANCE_REVIEW_OPEN_TERMS_SCHEMA'),
    (('open_order_terms','remaining_buy_limit_principal_cap_usd'),'999',
        'RELEASE_TRIAL_BALANCE_REVIEW_ACCOUNTING'),
    (('open_order_terms','unique_orders'),False,
        'RELEASE_TRIAL_BALANCE_REVIEW_ACCOUNTING'),
    (('duplicate_records_ignored','private_extension'),True,
        'RELEASE_TRIAL_BALANCE_REVIEW_DUPLICATES_SCHEMA'),
    (('duplicate_records_ignored','orders'),1,
        'RELEASE_TRIAL_BALANCE_REVIEW_ACCOUNTING'),
    (('duplicate_records_ignored','orders'),False,
        'RELEASE_TRIAL_BALANCE_REVIEW_ACCOUNTING'),
    (('linked_history_review','private_extension'),True,
        'RELEASE_TRIAL_BALANCE_LINKED_HISTORY_SCHEMA'),
    (('linked_history_review','input_sha256'),'1'*64,
        'RELEASE_TRIAL_BALANCE_LINKED_HISTORY_ACCOUNTING'),
    (('linked_history_review','input_consistency_ok'),False,
        'RELEASE_TRIAL_BALANCE_LINKED_HISTORY_ACCOUNTING'),
    (('linked_history_review','projection_matches_declared_balances'),False,
        'RELEASE_TRIAL_BALANCE_LINKED_HISTORY_ACCOUNTING'),
    (('linked_history_review','reasons'),
        ['DECLARED_BALANCE_DISAGREEMENT'],
        'RELEASE_TRIAL_BALANCE_LINKED_HISTORY_ACCOUNTING'),
    (('linked_history_review','projected_balances'),{'USD':'0','BTC':'0'},
        'RELEASE_TRIAL_BALANCE_LINKED_HISTORY_ACCOUNTING'),
    (('linked_history_review','orders'),3,
        'RELEASE_TRIAL_BALANCE_LINKED_HISTORY_ACCOUNTING'),
    (('linked_history_review','duplicate_records_ignored','orders'),False,
        'RELEASE_TRIAL_BALANCE_LINKED_HISTORY_ACCOUNTING'),
    (('linked_history_review','mode'),'BROKER_BALANCES_VERIFIED',
        'RELEASE_TRIAL_BALANCE_LINKED_HISTORY_SCOPE'),
    (('linked_history_review','coverage_scope'),'BROKER_ATTESTED',
        'RELEASE_TRIAL_BALANCE_LINKED_HISTORY_SCOPE'),
    (('linked_history_review','limitations'),'Broker balances verified.',
        'RELEASE_TRIAL_BALANCE_LINKED_HISTORY_SCOPE'),
    (('linked_history_review','broker_connected'),True,
        'RELEASE_TRIAL_BALANCE_LINKED_HISTORY_AUTHORITY'),
    (('linked_history_review','cash_path','private_extension'),True,
        'RELEASE_TRIAL_BALANCE_CASH_PATH_SCHEMA'),
    (('linked_history_review','cash_path','declared_debits_covered'),False,
        'RELEASE_TRIAL_BALANCE_CASH_PATH_ACCOUNTING'),
    (('linked_history_review','cash_path','evaluated'),False,
        'RELEASE_TRIAL_BALANCE_CASH_PATH_ACCOUNTING'),
    (('linked_history_review','cash_path','ending_balances_match_aggregate'),
        False,'RELEASE_TRIAL_BALANCE_CASH_PATH_ACCOUNTING'),
    (('linked_history_review','cash_path','aggregate_input_sha256'),'0'*64,
        'RELEASE_TRIAL_BALANCE_CASH_PATH_ACCOUNTING'),
    (('linked_history_review','cash_path','input_sha256'),'0'*64,
        'RELEASE_TRIAL_BALANCE_CASH_PATH_ACCOUNTING'),
    (('linked_history_review','cash_path','fee_reserved_ending_balances'),
        {'USD':'0','BTC':'0'},
        'RELEASE_TRIAL_BALANCE_CASH_PATH_ACCOUNTING'),
    (('linked_history_review','cash_path','execution_groups'),3,
        'RELEASE_TRIAL_BALANCE_CASH_PATH_ACCOUNTING'),
    (('linked_history_review','cash_path','reasons'),
        ['INSUFFICIENT_USD_BEFORE_EXECUTION'],
        'RELEASE_TRIAL_BALANCE_CASH_PATH_ACCOUNTING'),
    (('linked_history_review','cash_path','mode'),'SPENDABLE_FUNDS_VERIFIED',
        'RELEASE_TRIAL_BALANCE_CASH_PATH_SCOPE'),
    (('linked_history_review','cash_path','minimum_balance_scope'),
        'CONTINUOUS','RELEASE_TRIAL_BALANCE_CASH_PATH_SCOPE'),
    (('linked_history_review','cash_path','fee_timing'),'CAUSAL',
        'RELEASE_TRIAL_BALANCE_CASH_PATH_SCOPE'),
    (('linked_history_review','cash_path','limitations'),
        'Spendable funds verified.','RELEASE_TRIAL_BALANCE_CASH_PATH_SCOPE'),
    (('linked_history_review','cash_path','spendable_funds_verified'),True,
        'RELEASE_TRIAL_BALANCE_CASH_PATH_AUTHORITY'),
))
def test_balance_release_rejects_unreviewed_nested_accounting_state(
        balance_release_result,path,value,code):
    result=copy.deepcopy(balance_release_result)
    target=result['review']
    for key in path[:-1]:
        target=target[key]
    target[path[-1]]=value

    with pytest.raises(ValueError,match='^'+code+'$'):
        trials._validate('balance',result)


def test_balance_release_rejects_internally_consistent_forged_fixture_balances(
        balance_release_result):
    result=copy.deepcopy(balance_release_result)
    linked=result['review']['linked_history_review']
    forged={'USD':'0','BTC':'0'}
    linked['projected_balances']=copy.deepcopy(forged)
    linked['declared_balances']=copy.deepcopy(forged)
    linked['cash_path']['fee_reserved_ending_balances']=copy.deepcopy(forged)
    linked['cash_path']['minimum_fee_reserved_balances']=copy.deepcopy(forged)

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_BALANCE_LINKED_HISTORY_ACCOUNTING$'):
        trials._validate('balance',result)


def test_balance_release_rejects_internally_consistent_forged_nested_digests(
        balance_release_result):
    result=copy.deepcopy(balance_release_result)
    linked=result['review']['linked_history_review']
    linked['input_sha256']='1'*64
    linked['cash_path']['aggregate_input_sha256']='1'*64
    linked['cash_path']['input_sha256']=(
        'f2ade3a2207f2c2439e5314b472e22ec66d138201a9d25bde132829df242961a')

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_BALANCE_LINKED_HISTORY_ACCOUNTING$'):
        trials._validate('balance',result)


def test_balance_trial_requires_both_accounting_and_negative_fences_without_spending_authority():
    from nexus.broker_balance_review import fixture_report
    result=fixture_report();trials._validate('balance',result)
    for field in ('holds_reconciled','broker_account_reconciled','spendable_funds_verified','ready_for_routing',
                  'source_coverage_verified','fee_coverage_complete','ledger_applied','live_orders_enabled'):
        altered=copy.deepcopy(result);altered['review'][field]=True
        with pytest.raises(ValueError,match='BALANCE_AUTHORITY'): trials._validate('balance',altered)
    assert result['negative_checks'][
        'cross_snapshot_client_id_rebinding_rejected'] is True
    assert result['negative_checks'][
        'cross_snapshot_broker_id_client_rebinding_rejected'] is True
    for field in ('missing_available_btc_is_unknown','cash_disagreement_detected',
                  'cross_snapshot_client_id_rebinding_rejected',
                  'cross_snapshot_broker_id_client_rebinding_rejected'):
        altered=copy.deepcopy(result);altered['negative_checks'][field]=False
        with pytest.raises(ValueError,match='BALANCE_NEGATIVE_FENCES'): trials._validate('balance',altered)


def test_balance_trial_requires_strict_projection_order_terms_treatment():
    result=trials._execute('balance')
    key='strict_projection_order_terms_enforced'
    assert result['negative_checks'].get(key) is True
    trials._validate('balance',result)
    for value in (False,1,'true',None):
        changed=copy.deepcopy(result);changed['negative_checks'][key]=value
        with pytest.raises(ValueError,match='^RELEASE_TRIAL_BALANCE_NEGATIVE_FENCES$'):
            trials._validate('balance',changed)
    del result['negative_checks'][key]
    with pytest.raises(ValueError,match='^RELEASE_TRIAL_BALANCE_NEGATIVE_SCHEMA$'):
        trials._validate('balance',result)


def test_balance_trial_requires_exact_public_schemas():
    from nexus.broker_balance_review import (NEGATIVE_CHECKS,
        PUBLIC_FIXTURE_KEYS, REVIEW_PUBLIC_KEYS)
    from nexus.broker_fee_projection import TIMESTAMP_PUBLIC_KEYS
    result=trials._execute('balance');trials._validate('balance',result)
    assert type(result) is dict and frozenset(result)==PUBLIC_FIXTURE_KEYS
    assert type(result['review']) is dict
    assert frozenset(result['review'])==REVIEW_PUBLIC_KEYS
    assert type(result['negative_checks']) is dict
    assert frozenset(result['negative_checks'])==frozenset(NEGATIVE_CHECKS)
    assert type(result['timestamp_profile']) is dict
    assert frozenset(result['timestamp_profile'])==TIMESTAMP_PUBLIC_KEYS
    changed=copy.deepcopy(result);changed['private_extension']=True
    with pytest.raises(ValueError,match='BALANCE_PROFILE_SCHEMA'):
        trials._validate('balance',changed)
    class BalanceProfileMapping(dict):
        pass
    with pytest.raises(ValueError,match='BALANCE_PROFILE_SCHEMA'):
        trials._validate('balance',BalanceProfileMapping(result))
    changed=copy.deepcopy(result);changed['review']['private_extension']=True
    with pytest.raises(ValueError,match='BALANCE_REVIEW_SCHEMA'):
        trials._validate('balance',changed)
    class BalanceReviewMapping(dict):
        pass
    changed=copy.deepcopy(result);changed['review']=BalanceReviewMapping(result['review'])
    with pytest.raises(ValueError,match='BALANCE_REVIEW_SCHEMA'):
        trials._validate('balance',changed)
    changed=copy.deepcopy(result);changed['review']['limitations']='spendable funds verified'
    with pytest.raises(ValueError,match='BALANCE_REVIEW_SCOPE'):
        trials._validate('balance',changed)
    changed=copy.deepcopy(result);changed['negative_checks']['private_extension']=True
    with pytest.raises(ValueError,match='BALANCE_NEGATIVE_SCHEMA'):
        trials._validate('balance',changed)
    class BalanceNegativeMapping(dict):
        pass
    changed=copy.deepcopy(result)
    changed['negative_checks']=BalanceNegativeMapping(result['negative_checks'])
    with pytest.raises(ValueError,match='BALANCE_NEGATIVE_SCHEMA'):
        trials._validate('balance',changed)
    changed=copy.deepcopy(result);changed['timestamp_profile']['private_extension']=True
    with pytest.raises(ValueError,match='BALANCE_TIMESTAMP_SCHEMA'):
        trials._validate('balance',changed)
    class BalanceTimestampMapping(dict):
        pass
    changed=copy.deepcopy(result)
    changed['timestamp_profile']=BalanceTimestampMapping(result['timestamp_profile'])
    with pytest.raises(ValueError,match='BALANCE_TIMESTAMP_SCHEMA'):
        trials._validate('balance',changed)
    for field in ('atomic_snapshot','broker_connected','automatic_retry'):
        changed=copy.deepcopy(result);changed['review'][field]=True
        with pytest.raises(ValueError,match='BALANCE_AUTHORITY'):
            trials._validate('balance',changed)


def test_reconciliation_trial_requires_partial_fill_fee_history_rejection():
    result=trials._execute('reconciliation_acceptance')
    reserve=result['provider_post_known_fee_reserve']
    key='partial_fill_fee_history_rejected'
    assert reserve.get(key) is True
    trials._validate('reconciliation_acceptance',result)
    for value in (False,1,'true',None):
        changed=copy.deepcopy(result)
        changed['provider_post_known_fee_reserve'][key]=value
        with pytest.raises(ValueError,
                match='^RELEASE_TRIAL_PROVIDER_POST_KNOWN_FEE_RESERVE$'):
            trials._validate('reconciliation_acceptance',changed)
    changed=copy.deepcopy(result)
    del changed['provider_post_known_fee_reserve'][key]
    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_PROVIDER_POST_KNOWN_FEE_RESERVE_SCHEMA$'):
        trials._validate('reconciliation_acceptance',changed)


def test_pacing_trial_requires_exact_root_and_typed_operation_schemas():
    from nexus.paper_read_pacing import OPERATION_PUBLIC_KEYS
    result=trials._execute('pacing');trials._validate('pacing',result)
    assert type(result) is dict
    assert frozenset(result)==trials.PACING_PUBLIC_KEYS
    assert type(result['typed_operations']) is dict
    assert frozenset(result['typed_operations'])==OPERATION_PUBLIC_KEYS
    changed=copy.deepcopy(result);changed['private_extension']=True
    with pytest.raises(ValueError,match='PACING_PROFILE_SCHEMA'):
        trials._validate('pacing',changed)
    class PacingProfileMapping(dict):
        pass
    with pytest.raises(ValueError,match='PACING_PROFILE_SCHEMA'):
        trials._validate('pacing',PacingProfileMapping(result))
    changed=copy.deepcopy(result)
    changed['limitations']='broker-wide distributed quota verified'
    with pytest.raises(ValueError,match='PACING_PROFILE_SCOPE'):
        trials._validate('pacing',changed)
    changed=copy.deepcopy(result)
    changed['typed_operations']['private_extension']=True
    with pytest.raises(ValueError,match='TYPED_READ_OPERATIONS_SCHEMA'):
        trials._validate('pacing',changed)
    class TypedOperationsMapping(dict):
        pass
    changed=copy.deepcopy(result)
    changed['typed_operations']=TypedOperationsMapping(
        result['typed_operations'])
    with pytest.raises(ValueError,match='TYPED_READ_OPERATIONS_SCHEMA'):
        trials._validate('pacing',changed)


@pytest.fixture(scope='module')
def collection_release_result():
    return trials._execute('collection')


def test_collection_release_schema_does_not_trust_producer_extra_keys(
        collection_release_result,monkeypatch):
    import nexus.activity_collection_evidence as producer
    result=copy.deepcopy(collection_release_result)
    result['unreviewed_private_extension']=True
    monkeypatch.setattr(producer,'PUBLIC_FIXTURE_KEYS',frozenset((
        *producer.PUBLIC_FIXTURE_KEYS,'unreviewed_private_extension')))

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_COLLECTION_PROFILE_SCOPE$'):
        trials._validate('collection',result)


def test_collection_release_scope_does_not_trust_producer_limitations(
        collection_release_result,monkeypatch):
    import nexus.activity_collection_evidence as producer
    result=copy.deepcopy(collection_release_result)
    result['limitations']='synthetic evidence promoted to acceptance'
    monkeypatch.setattr(producer,'LIMITATIONS',result['limitations'])

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_COLLECTION_PROFILE_SCOPE$'):
        trials._validate('collection',result)


def test_collection_release_authority_does_not_trust_producer_flags(
        collection_release_result,monkeypatch):
    import nexus.paper_activity_acceptance_probe as producer
    result=copy.deepcopy(collection_release_result)
    result['request_derived_collection']['release_approved']=True
    monkeypatch.setattr(producer,'FLAGS',tuple(
        key for key in producer.FLAGS if key!='release_approved'))

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_REQUEST_DERIVED_COLLECTION_AUTHORITY$'):
        trials._validate('collection',result)


def test_collection_trial_keeps_page_cap_and_cursor_evidence_without_coverage_authority():
    from nexus.activity_collection_evidence import (LIMITATIONS,
        PUBLIC_FIXTURE_KEYS)
    result=trials._execute('collection');trials._validate('collection',result)
    assert type(result) is dict
    assert frozenset(result)==PUBLIC_FIXTURE_KEYS|{'request_derived_collection'}
    assert result['limitations']==LIMITATIONS
    assert type(result['request_derived_collection']) is dict
    assert frozenset(result['request_derived_collection'])==trials.REQUEST_COLLECTION_PUBLIC_KEYS
    for field in ('source_attested','activity_coverage_verified','ready_for_routing',
                  'automatic_continuation','broker_connected','live_orders_enabled'):
        with pytest.raises(ValueError,match='COLLECTION_AUTHORITY'): trials._validate('collection',dict(result,**{field:True}))
    with pytest.raises(ValueError,match='PROFILE_FAILED'):
        trials._validate('collection',dict(result,passed=False))
    with pytest.raises(ValueError,match='COLLECTION_PROFILE'):
        trials._validate('collection',dict(result,source='BROADER_SOURCE'))
    with pytest.raises(ValueError,match='COLLECTION_SCOPE'): trials._validate('collection',dict(result,cursor_chain_preserved=False))
    with pytest.raises(ValueError,match='COLLECTION_RETENTION'): trials._validate('collection',dict(result,retained_pages=1))
    for field in trials.REQUEST_COLLECTION_CHECKS:
        altered=copy.deepcopy(result);altered['request_derived_collection'][field]=False
        with pytest.raises(ValueError,match='REQUEST_DERIVED_COLLECTION'):trials._validate('collection',altered)
    from nexus.paper_activity_acceptance_probe import FLAGS
    for field in (*FLAGS,'actual_provider_access','actual_vault_access'):
        altered=copy.deepcopy(result);altered['request_derived_collection'][field]=True
        with pytest.raises(ValueError,match='REQUEST_DERIVED_COLLECTION_AUTHORITY'):
            trials._validate('collection',altered)


def test_collection_trial_rejects_extensions_mapping_subclasses_and_altered_scope():
    result=trials._execute('collection')
    changed=copy.deepcopy(result);del changed['request_derived_collection']
    with pytest.raises(ValueError,match='COLLECTION_PROFILE_SCOPE'):
        trials._validate('collection',changed)
    changed=copy.deepcopy(result);changed['private_extension']=True
    with pytest.raises(ValueError,match='COLLECTION_PROFILE_SCOPE'):
        trials._validate('collection',changed)
    class CollectionMapping(dict):
        pass
    with pytest.raises(ValueError,match='COLLECTION_PROFILE_SCOPE'):
        trials._validate('collection',CollectionMapping(result))
    changed=copy.deepcopy(result);changed['limitations']='Broader scope.'
    with pytest.raises(ValueError,match='COLLECTION_PROFILE_SCOPE'):
        trials._validate('collection',changed)
    changed=copy.deepcopy(result)
    changed['request_derived_collection']['private_extension']=True
    with pytest.raises(ValueError,match='REQUEST_DERIVED_COLLECTION_SCHEMA'):
        trials._validate('collection',changed)
    changed=copy.deepcopy(result)
    changed['request_derived_collection']=CollectionMapping(
        changed['request_derived_collection'])
    with pytest.raises(ValueError,match='REQUEST_DERIVED_COLLECTION_SCHEMA'):
        trials._validate('collection',changed)


def test_retained_balance_trial_rejects_stale_or_authorized_gross_fee_inference():
    from nexus.retained_balance_review import fixture_report
    result=fixture_report();trials._validate('retained_balance',result)
    changed=copy.deepcopy(result);changed['stale_head_rejected']=False
    with pytest.raises(ValueError,match='RETAINED_BALANCE_FENCES'): trials._validate('retained_balance',changed)
    for field in ('date_only_fee_residual_not_promoted','exact_timestamped_fee_residual_compared'):
        changed=copy.deepcopy(result);changed[field]=False
        with pytest.raises(ValueError,match='RETAINED_BALANCE_ARITHMETIC'): trials._validate('retained_balance',changed)
    changed=copy.deepcopy(result);changed['review']['gross_fill_review']['residual_equals_exact_interval_fee_debits']={'USD':True,'BTC':True}
    with pytest.raises(ValueError,match='RETAINED_BALANCE_ARITHMETIC'): trials._validate('retained_balance',changed)
    for field in ('source_coverage_verified','fee_coverage_complete','fee_execution_links_verified','holds_reconciled',
                  'broker_account_reconciled','spendable_funds_verified','ready_for_routing','ledger_applied','live_orders_enabled','admission_reserved'):
        changed=copy.deepcopy(result);changed['review'][field]=True
        with pytest.raises(ValueError,match='RETAINED_BALANCE_AUTHORITY'): trials._validate('retained_balance',changed)
    for field in ('fee_posting_interval_verified','fee_debits_allocated_to_interval','fee_execution_links_verified','fee_reserved_funding_verified'):
        changed=copy.deepcopy(result);changed['review']['gross_fill_review'][field]=True
        with pytest.raises(ValueError,match='RETAINED_BALANCE_AUTHORITY'): trials._validate('retained_balance',changed)


def test_retained_balance_trial_requires_exact_bound_reconciliation_schemas():
    from nexus.broker_activity_review import (REVIEW_PUBLIC_KEYS as
        ACTIVITY_REVIEW_PUBLIC_KEYS)
    from nexus.retained_balance_review import (GROSS_PUBLIC_KEYS,LIMITATIONS,
        PUBLIC_FIXTURE_KEYS,REVIEW_PUBLIC_KEYS)
    result=trials._execute('retained_balance')
    trials._validate('retained_balance',result)
    assert type(result) is dict and frozenset(result)==PUBLIC_FIXTURE_KEYS
    assert type(result['review']) is dict
    assert frozenset(result['review'])==REVIEW_PUBLIC_KEYS
    assert result['review']['limitations']==LIMITATIONS
    assert type(result['review']['gross_fill_review']) is dict
    assert frozenset(result['review']['gross_fill_review'])==GROSS_PUBLIC_KEYS
    assert type(result['review']['retained_activity_review']) is dict
    assert frozenset(result['review']['retained_activity_review'])==ACTIVITY_REVIEW_PUBLIC_KEYS
    class BalanceMapping(dict):
        pass
    changed=copy.deepcopy(result);changed['private_extension']=True
    with pytest.raises(ValueError,match='RETAINED_BALANCE_PROFILE_SCHEMA'):
        trials._validate('retained_balance',changed)
    with pytest.raises(ValueError,match='RETAINED_BALANCE_PROFILE_SCHEMA'):
        trials._validate('retained_balance',BalanceMapping(result))
    changed=copy.deepcopy(result);changed['review']['private_extension']=True
    with pytest.raises(ValueError,match='RETAINED_BALANCE_REVIEW_SCHEMA'):
        trials._validate('retained_balance',changed)
    changed=copy.deepcopy(result);changed['review']=BalanceMapping(changed['review'])
    with pytest.raises(ValueError,match='RETAINED_BALANCE_REVIEW_SCHEMA'):
        trials._validate('retained_balance',changed)
    changed=copy.deepcopy(result);changed['review']['limitations']='Broader scope.'
    with pytest.raises(ValueError,match='RETAINED_BALANCE_REVIEW_SCOPE'):
        trials._validate('retained_balance',changed)
    changed=copy.deepcopy(result)
    changed['review']['gross_fill_review']['private_extension']=True
    with pytest.raises(ValueError,match='RETAINED_BALANCE_GROSS_SCHEMA'):
        trials._validate('retained_balance',changed)
    changed=copy.deepcopy(result)
    changed['review']['gross_fill_review']=BalanceMapping(
        changed['review']['gross_fill_review'])
    with pytest.raises(ValueError,match='RETAINED_BALANCE_GROSS_SCHEMA'):
        trials._validate('retained_balance',changed)
    changed=copy.deepcopy(result)
    changed['review']['retained_activity_review']['private_extension']=True
    with pytest.raises(ValueError,match='RETAINED_BALANCE_ACTIVITY_SCHEMA'):
        trials._validate('retained_balance',changed)
    changed=copy.deepcopy(result)
    changed['review']['retained_activity_review']=BalanceMapping(
        changed['review']['retained_activity_review'])
    with pytest.raises(ValueError,match='RETAINED_BALANCE_ACTIVITY_SCHEMA'):
        trials._validate('retained_balance',changed)
    changed=copy.deepcopy(result)
    changed['review']['retained_activity_review']['limitations']='Broader scope.'
    with pytest.raises(ValueError,match='RETAINED_BALANCE_ACTIVITY_SCOPE'):
        trials._validate('retained_balance',changed)
    changed=copy.deepcopy(result);changed['review']['input_sha256']='0'*64
    with pytest.raises(ValueError,match='RETAINED_BALANCE_REVIEW_BINDING'):
        trials._validate('retained_balance',changed)
    changed=copy.deepcopy(result)
    changed['review']['gross_fill_review']['gross_only_minimum_group_end_balances']['USD']='901'
    with pytest.raises(ValueError,match='RETAINED_BALANCE_REPLAY'):
        trials._validate('retained_balance',changed)


def test_inspection_inventory_trial_preserves_unknown_units_and_denies_authority():
    result=trials._inspection_inventory_trial();trials._validate('inspection_inventory',result)
    changed=copy.deepcopy(result);changed['observations'][1]['observed_inventory']['cash']='1000'
    with pytest.raises(ValueError,match='INVENTORY_UNKNOWN_FIELDS'): trials._validate('inspection_inventory',changed)
    changed=copy.deepcopy(result);changed['observations'][2]['observed_inventory']['btc_available']='2'
    with pytest.raises(ValueError,match='INVENTORY_UNKNOWN_FIELDS'): trials._validate('inspection_inventory',changed)
    for field in ('ready_for_routing','spendable_funds_verified','broker_account_reconciled','broker_connected',
                  'ledger_applied','live_orders_enabled','atomic_snapshot'):
        changed=copy.deepcopy(result);changed['observations'][0][field]=True
        with pytest.raises(ValueError,match='INVENTORY_AUTHORITY'): trials._validate('inspection_inventory',changed)


def test_inventory_trial_rejects_missing_or_corrupt_portable_evidence():
    result=trials._inspection_inventory_trial();trials._validate('inspection_inventory',result)
    changed=copy.deepcopy(result);changed['portable_tamper_rejected']=False
    with pytest.raises(ValueError,match='INVENTORY_EXPORT_FENCES'):trials._validate('inspection_inventory',changed)
    changed=copy.deepcopy(result);changed['observations'][0]['portable_observation']['manifest_sha256']='0'*64
    with pytest.raises(ValueError,match='PAPER_OBSERVATION_INVALID'):trials._validate('inspection_inventory',changed)


def test_inventory_trial_consumes_exact_broker_paper_scope():
    result=trials._inspection_inventory_trial();trials._validate('inspection_inventory',result)
    class InventoryMapping(dict):pass
    cases=[]
    cases.append((dict(result,unconsumed=True),'INSPECTION_PROFILE_SCHEMA'))
    cases.append((InventoryMapping(result),'INSPECTION_PROFILE_SCHEMA'))
    changed=copy.deepcopy(result);changed['btc_quote_observation']['unconsumed']=True
    cases.append((changed,'BTC_QUOTE_OBSERVATION_SCHEMA'))
    changed=copy.deepcopy(result);changed['btc_quote_observation']=InventoryMapping(changed['btc_quote_observation'])
    cases.append((changed,'BTC_QUOTE_OBSERVATION_SCHEMA'))
    changed=copy.deepcopy(result);changed['btc_quote_bundle']['cipher']='PLAINTEXT'
    cases.append((changed,'BTC_QUOTE_BUNDLE_POLICY'))
    changed=copy.deepcopy(result);changed['asset_rules_observation']['unconsumed']=True
    cases.append((changed,'ASSET_RULES_SCHEMA'))
    changed=copy.deepcopy(result);changed['asset_rules_observation']['asset']=InventoryMapping(changed['asset_rules_observation']['asset'])
    cases.append((changed,'ASSET_RULES_SCHEMA'))
    changed=copy.deepcopy(result);changed['asset_rules_observation']['read_timing']['extra']=0
    cases.append((changed,'ASSET_RULES_SCHEMA'))
    changed=copy.deepcopy(result);changed['asset_rules_observation']['requests_completed']=True
    cases.append((changed,'ASSET_RULES_READER'))
    changed=copy.deepcopy(result);changed['asset_rules_observation']['broker_connected']=0
    cases.append((changed,'ASSET_RULES_AUTHORITY'))
    changed=copy.deepcopy(result);changed['observations']=tuple(changed['observations'])
    cases.append((changed,'INVENTORY_REPORT_SCHEMA'))
    changed=copy.deepcopy(result);changed['observations'][0]['unconsumed']=True
    cases.append((changed,'INVENTORY_REPORT_SCHEMA'))
    changed=copy.deepcopy(result);changed['observations'][0]=InventoryMapping(changed['observations'][0])
    cases.append((changed,'INVENTORY_REPORT_SCHEMA'))
    changed=copy.deepcopy(result);changed['observations'][0]['observed_inventory']['extra']=None
    cases.append((changed,'INVENTORY_NESTED_SCHEMA'))
    changed=copy.deepcopy(result);changed['observations'][0]['read_timing']['started_at']=True
    cases.append((changed,'INVENTORY_REPORT_SCOPE'))
    changed=copy.deepcopy(result);changed['observations'][0]['open_order_terms']['extra']=False
    cases.append((changed,'INVENTORY_NESTED_SCHEMA'))
    changed=copy.deepcopy(result);changed['observations'][0]['open_order_terms']['reported_rows']=True
    cases.append((changed,'INVENTORY_OPEN_TERMS'))
    changed=copy.deepcopy(result);changed['get_requests']=True
    cases.append((changed,'INVENTORY_READ_SCOPE'))
    changed=copy.deepcopy(result);changed['limitations']='Broader scope.'
    cases.append((changed,'INSPECTION_PROFILE_SCOPE'))
    for changed,code in cases:
        with pytest.raises(ValueError,match=code):
            trials._validate('inspection_inventory',changed)


def test_portable_observation_review_trial_rejects_boundary_or_authority_promotion():
    from nexus.paper_observation_review import fixture_report
    result=fixture_report();trials._validate('observation_review',result)
    changed=copy.deepcopy(result);changed['boundary_review']['arithmetic_evaluated']=True
    with pytest.raises(ValueError,match='OBSERVATION_REVIEW_BOUNDARY'):trials._validate('observation_review',changed)
    for field,value in (('encrypted_pair_review_matches',False),('decrypted_file_writes',True)):
        changed=copy.deepcopy(result);changed[field]=value
        with pytest.raises(ValueError,match='OBSERVATION_REVIEW_ENCRYPTED_INPUTS'):trials._validate('observation_review',changed)
    changed=copy.deepcopy(result);changed['stale_head_rejected']=False
    with pytest.raises(ValueError,match='OBSERVATION_REVIEW_HEAD'):trials._validate('observation_review',changed)
    for field in ('admission_reserved','source_attested','source_coverage_verified','balance_instants_verified',
        'observation_windows_verified_quiet','atomic_snapshot','fee_coverage_complete','fee_execution_links_verified',
        'holds_reconciled','broker_account_reconciled','spendable_funds_verified','ledger_applied',
        'ready_for_routing','broker_connected','live_orders_enabled','automatic_retry','automatic_continuation'):
        changed=copy.deepcopy(result);changed['review'][field]=True
        with pytest.raises(ValueError,match='OBSERVATION_REVIEW_AUTHORITY'):trials._validate('observation_review',changed)


def test_portable_observation_review_trial_requires_exact_bound_schemas():
    from nexus.broker_activity_review import REVIEW_PUBLIC_KEYS as ACTIVITY_PUBLIC_KEYS
    from nexus.paper_observation_review import (OBSERVATION_BALANCE_REVIEW_PUBLIC_KEYS,
        PUBLIC_FIXTURE_KEYS, REVIEW_PUBLIC_KEYS)
    from nexus.retained_balance_review import GROSS_PUBLIC_KEYS
    result=trials._execute('observation_review')
    trials._validate('observation_review',result)
    assert type(result) is dict and frozenset(result)==PUBLIC_FIXTURE_KEYS
    for name in ('review','boundary_review'):
        assert type(result[name]) is dict
        assert frozenset(result[name])==REVIEW_PUBLIC_KEYS
        assert type(result[name]['retained_activity_review']) is dict
        assert frozenset(result[name]['retained_activity_review'])==ACTIVITY_PUBLIC_KEYS
    assert type(result['review']['retained_balance_review']) is dict
    assert frozenset(result['review']['retained_balance_review'])==OBSERVATION_BALANCE_REVIEW_PUBLIC_KEYS
    assert type(result['review']['retained_balance_review']['gross_fill_review']) is dict
    assert frozenset(result['review']['retained_balance_review']['gross_fill_review'])==GROSS_PUBLIC_KEYS
    class ObservationMapping(dict): pass
    cases=(
        (('private_extension',),True,'OBSERVATION_REVIEW_PROFILE_SCHEMA'),
        (('review','private_extension'),True,'OBSERVATION_REVIEW_SCHEMA'),
        (('boundary_review','private_extension'),True,'OBSERVATION_REVIEW_SCHEMA'),
        (('review','retained_activity_review','private_extension'),True,
            'OBSERVATION_REVIEW_ACTIVITY_SCHEMA'),
        (('review','retained_balance_review','private_extension'),True,
            'OBSERVATION_REVIEW_BALANCE_SCHEMA'),
        (('review','retained_balance_review','gross_fill_review','private_extension'),True,
            'OBSERVATION_REVIEW_GROSS_SCHEMA'),
        (('review','limitations'),'Broader scope.','OBSERVATION_REVIEW_SCOPE'),
        (('review','input_sha256'),'0'*64,'OBSERVATION_REVIEW_BINDING'),
        (('review','account_sha256'),'0'*64,'OBSERVATION_REVIEW_BINDING'),
        (('review','retained_activity_review','head_sha256'),'0'*64,
            'OBSERVATION_REVIEW_ACTIVITY_BINDING'),
        (('review','retained_balance_review','input_sha256'),'0'*64,
            'OBSERVATION_REVIEW_BALANCE_BINDING'),
        (('review','retained_balance_review','gross_fill_review',
            'gross_only_minimum_group_end_balances','USD'),'901',
            'OBSERVATION_REVIEW_GROSS_REPLAY'),
    )
    for path,value,code in cases:
        changed=copy.deepcopy(result);target=changed
        for key in path[:-1]: target=target[key]
        target[path[-1]]=value
        with pytest.raises(ValueError,match=code):
            trials._validate('observation_review',changed)
    with pytest.raises(ValueError,match='OBSERVATION_REVIEW_PROFILE_SCHEMA'):
        trials._validate('observation_review',ObservationMapping(result))
    changed=copy.deepcopy(result)
    changed['review']=ObservationMapping(changed['review'])
    with pytest.raises(ValueError,match='OBSERVATION_REVIEW_SCHEMA'):
        trials._validate('observation_review',changed)


@pytest.mark.parametrize(('profile','module_name','paths','keys_name','code'),(
    ('observation_review','nexus.paper_observation_review',((),),
        'PUBLIC_FIXTURE_KEYS','OBSERVATION_REVIEW_PROFILE_SCHEMA'),
    ('observation_review','nexus.paper_observation_review',
        (('review',),('boundary_review',)),
        'REVIEW_PUBLIC_KEYS','OBSERVATION_REVIEW_SCHEMA'),
    ('observation_review','nexus.paper_observation_review',
        (('review','retained_balance_review'),),
        'OBSERVATION_BALANCE_REVIEW_PUBLIC_KEYS','OBSERVATION_REVIEW_BALANCE_SCHEMA'),
    ('observation_review','nexus.retained_balance_review',
        (('review','retained_balance_review','gross_fill_review'),),
        'GROSS_PUBLIC_KEYS','OBSERVATION_REVIEW_GROSS_SCHEMA'),
    ('observation_review','nexus.broker_activity_review',
        (('review','retained_activity_review'),
            ('boundary_review','retained_activity_review')),
        'REVIEW_PUBLIC_KEYS','OBSERVATION_REVIEW_ACTIVITY_SCHEMA'),
    ('retained_balance','nexus.retained_balance_review',((),),
        'PUBLIC_FIXTURE_KEYS','RETAINED_BALANCE_PROFILE_SCHEMA'),
    ('retained_balance','nexus.retained_balance_review',(('review',),),
        'REVIEW_PUBLIC_KEYS','RETAINED_BALANCE_REVIEW_SCHEMA'),
    ('retained_balance','nexus.retained_balance_review',
        (('review','gross_fill_review'),),
        'GROSS_PUBLIC_KEYS','RETAINED_BALANCE_GROSS_SCHEMA'),
    ('retained_balance','nexus.broker_activity_review',
        (('review','retained_activity_review'),),
        'REVIEW_PUBLIC_KEYS','RETAINED_BALANCE_ACTIVITY_SCHEMA'),
))
def test_observation_and_retained_balance_release_schemas_do_not_trust_producer_growth(
        monkeypatch,profile,module_name,paths,keys_name,code):
    producer=__import__(module_name,fromlist=[keys_name])
    result=trials._execute(profile)
    for path in paths:
        target=result
        for key in path: target=target[key]
        target['unreviewed_private_extension']=True
    monkeypatch.setattr(producer,keys_name,frozenset((
        *getattr(producer,keys_name),'unreviewed_private_extension')))

    with pytest.raises(ValueError,match='^RELEASE_TRIAL_'+code+'$'):
        trials._validate(profile,result)


@pytest.mark.parametrize(
    ('profile','module_name','paths','field','keys_name','flags_name','code'),(
    ('observation_review','nexus.paper_observation_review',((),),'source',
        'PUBLIC_FIXTURE_KEYS',None,'OBSERVATION_REVIEW_PROFILE_SCHEMA'),
    ('observation_review','nexus.paper_observation_review',
        (('review',),('boundary_review',)),'automatic_retry',
        'REVIEW_PUBLIC_KEYS','REVIEW_AUTHORITY_FLAGS','OBSERVATION_REVIEW_SCHEMA'),
    ('observation_review','nexus.paper_observation_review',
        (('review','retained_balance_review'),),'automatic_retry',
        'OBSERVATION_BALANCE_REVIEW_PUBLIC_KEYS',None,
        'OBSERVATION_REVIEW_BALANCE_SCHEMA'),
    ('observation_review','nexus.retained_balance_review',
        (('review','retained_balance_review','gross_fill_review'),),
        'fee_reserved_funding_verified','GROSS_PUBLIC_KEYS','GROSS_AUTHORITY_FLAGS',
        'OBSERVATION_REVIEW_GROSS_SCHEMA'),
    ('observation_review','nexus.broker_activity_review',
        (('review','retained_activity_review'),
            ('boundary_review','retained_activity_review')),
        'automatic_continuation','REVIEW_PUBLIC_KEYS','REVIEW_FLAGS',
        'OBSERVATION_REVIEW_ACTIVITY_SCHEMA'),
    ('retained_balance','nexus.retained_balance_review',((),),'source',
        'PUBLIC_FIXTURE_KEYS',None,'RETAINED_BALANCE_PROFILE_SCHEMA'),
    ('retained_balance','nexus.retained_balance_review',(('review',),),
        'automatic_retry','REVIEW_PUBLIC_KEYS','REVIEW_AUTHORITY_FLAGS',
        'RETAINED_BALANCE_REVIEW_SCHEMA'),
    ('retained_balance','nexus.retained_balance_review',
        (('review','gross_fill_review'),),'fee_reserved_funding_verified',
        'GROSS_PUBLIC_KEYS','GROSS_AUTHORITY_FLAGS','RETAINED_BALANCE_GROSS_SCHEMA'),
    ('retained_balance','nexus.broker_activity_review',
        (('review','retained_activity_review'),),'automatic_continuation',
        'REVIEW_PUBLIC_KEYS','REVIEW_FLAGS','RETAINED_BALANCE_ACTIVITY_SCHEMA'),
))
def test_observation_and_retained_balance_release_schemas_do_not_trust_producer_shrinkage(
        monkeypatch,profile,module_name,paths,field,keys_name,flags_name,code):
    producer=__import__(module_name,fromlist=[keys_name])
    result=trials._execute(profile)
    for path in paths:
        target=result
        for key in path: target=target[key]
        target.pop(field)
    monkeypatch.setattr(producer,keys_name,frozenset(
        key for key in getattr(producer,keys_name) if key!=field))
    if flags_name is not None and field in getattr(producer,flags_name):
        monkeypatch.setattr(producer,flags_name,tuple(
            key for key in getattr(producer,flags_name) if key!=field))

    with pytest.raises(ValueError,match='^RELEASE_TRIAL_'+code+'$'):
        trials._validate(profile,result)


@pytest.mark.parametrize(('profile','module_name','path','field','flags_name','code'),(
    ('observation_review','nexus.paper_observation_review',('review',),
        'ready_for_routing','REVIEW_AUTHORITY_FLAGS','OBSERVATION_REVIEW_AUTHORITY'),
    ('observation_review','nexus.retained_balance_review',
        ('review','retained_balance_review'),'ready_for_routing',
        'REVIEW_AUTHORITY_FLAGS','OBSERVATION_REVIEW_BALANCE_AUTHORITY'),
    ('observation_review','nexus.retained_balance_review',
        ('review','retained_balance_review','gross_fill_review'),
        'fee_reserved_funding_verified','GROSS_AUTHORITY_FLAGS',
        'OBSERVATION_REVIEW_GROSS_AUTHORITY'),
    ('observation_review','nexus.broker_activity_review',
        ('review','retained_activity_review'),'ready_for_routing',
        'REVIEW_FLAGS','OBSERVATION_REVIEW_ACTIVITY_AUTHORITY'),
    ('retained_balance','nexus.retained_balance_review',('review',),
        'ready_for_routing','REVIEW_AUTHORITY_FLAGS','RETAINED_BALANCE_AUTHORITY'),
    ('retained_balance','nexus.retained_balance_review',
        ('review','gross_fill_review'),'fee_reserved_funding_verified',
        'GROSS_AUTHORITY_FLAGS','RETAINED_BALANCE_AUTHORITY'),
    ('retained_balance','nexus.broker_activity_review',
        ('review','retained_activity_review'),'ready_for_routing',
        'REVIEW_FLAGS','RETAINED_BALANCE_ACTIVITY_AUTHORITY'),
))
def test_observation_and_retained_balance_authority_does_not_trust_producer_flags(
        monkeypatch,profile,module_name,path,field,flags_name,code):
    producer=__import__(module_name,fromlist=[flags_name])
    result=trials._execute(profile);target=result
    for key in path: target=target[key]
    target[field]=True
    monkeypatch.setattr(producer,flags_name,tuple(
        key for key in getattr(producer,flags_name) if key!=field))

    with pytest.raises(ValueError,match='^RELEASE_TRIAL_'+code+'$'):
        trials._validate(profile,result)


def test_observation_release_nested_schemas_do_not_trust_producer_shrinkage(
        monkeypatch):
    from nexus import paper_observation_review as producer
    result=trials._execute('observation_review')
    for review in (result['review'],result['boundary_review']):
        review['observation_windows']['opening'].pop('completed_at')
        review['observation_windows']['closing'].pop('completed_at')
    monkeypatch.setattr(producer,'WINDOW_PUBLIC_KEYS',frozenset(('started_at',)))

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_OBSERVATION_REVIEW_WINDOWS_SCHEMA$'):
        trials._validate('observation_review',result)


def test_observation_release_boundary_counts_do_not_trust_producer_shrinkage(
        monkeypatch):
    from nexus import paper_observation_review as producer
    result=trials._execute('observation_review')
    for review in (result['review'],result['boundary_review']):
        review['observation_windows'].pop('closing')
        review['boundary_fills_by_window'].pop('closing')
    monkeypatch.setattr(producer,'BOUNDARY_COUNTS_PUBLIC_KEYS',
        frozenset(('opening',)))

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_OBSERVATION_REVIEW_WINDOWS_SCHEMA$'):
        trials._validate('observation_review',result)


def test_observation_release_sample_schema_does_not_trust_producer_shrinkage(
        monkeypatch):
    from nexus import paper_observation_review as producer
    result=trials._execute('observation_review')
    assert result['boundary_review']['boundary_fill_samples']
    result['boundary_review']['boundary_fill_samples'][0].pop('activity_id')
    monkeypatch.setattr(producer,'BOUNDARY_SAMPLE_PUBLIC_KEYS',frozenset((
        'occurred_at','windows')))

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_OBSERVATION_REVIEW_BOUNDARY_SCHEMA$'):
        trials._validate('observation_review',result)


@pytest.mark.parametrize(('profile','module_name','paths','constant_name','value','code'),(
    ('observation_review','nexus.paper_observation_review',
        (('review','limitations'),('boundary_review','limitations')),
        'LIMITATIONS','Broader observation scope.','OBSERVATION_REVIEW_SCOPE'),
    ('observation_review','nexus.paper_observation_review',
        (('review','change_scope'),('boundary_review','change_scope')),
        'CHANGE_SCOPE','UNBOUNDED_CHANGE_SCOPE','OBSERVATION_REVIEW_SCOPE'),
    ('observation_review','nexus.retained_balance_review',
        (('review','retained_balance_review','limitations'),),
        'LIMITATIONS','Broader nested balance scope.',
        'OBSERVATION_REVIEW_BALANCE_BINDING'),
    ('observation_review','nexus.retained_balance_review',
        (('review','retained_balance_review','gross_fill_review','arithmetic_scope'),),
        'GROSS_ARITHMETIC_SCOPE','FEES_MAY_BE_INFERRED',
        'OBSERVATION_REVIEW_GROSS_SCOPE'),
    ('observation_review','nexus.retained_balance_review',
        (('review','retained_balance_review','gross_fill_review','time_scope'),),
        'GROSS_TIME_SCOPE','DATE_ONLY_FEES_ARE_EXACT',
        'OBSERVATION_REVIEW_GROSS_SCOPE'),
    ('observation_review','nexus.retained_balance_review',
        (('review','retained_balance_review','gross_fill_review','fee_scope'),),
        'GROSS_FEE_SCOPE','ALL_FEES_ARE_LINKED',
        'OBSERVATION_REVIEW_GROSS_SCOPE'),
    ('observation_review','nexus.broker_activity_review',
        (('review','retained_activity_review','limitations'),
            ('boundary_review','retained_activity_review','limitations')),
        'REVIEW_LIMITATIONS','Broader retained activity scope.',
        'OBSERVATION_REVIEW_ACTIVITY_SCOPE'),
    ('retained_balance','nexus.retained_balance_review',
        (('review','limitations'),),'LIMITATIONS','Broader balance scope.',
        'RETAINED_BALANCE_REVIEW_SCOPE'),
    ('retained_balance','nexus.retained_balance_review',
        (('review','gross_fill_review','arithmetic_scope'),),
        'GROSS_ARITHMETIC_SCOPE','FEES_MAY_BE_INFERRED',
        'RETAINED_BALANCE_GROSS_SCOPE'),
    ('retained_balance','nexus.retained_balance_review',
        (('review','gross_fill_review','time_scope'),),
        'GROSS_TIME_SCOPE','DATE_ONLY_FEES_ARE_EXACT',
        'RETAINED_BALANCE_GROSS_SCOPE'),
    ('retained_balance','nexus.retained_balance_review',
        (('review','gross_fill_review','fee_scope'),),
        'GROSS_FEE_SCOPE','ALL_FEES_ARE_LINKED',
        'RETAINED_BALANCE_GROSS_SCOPE'),
    ('retained_balance','nexus.broker_activity_review',
        (('review','retained_activity_review','limitations'),),
        'REVIEW_LIMITATIONS','Broader retained activity scope.',
        'RETAINED_BALANCE_ACTIVITY_SCOPE'),
))
def test_observation_and_retained_balance_scopes_do_not_trust_producer_constants(
        monkeypatch,profile,module_name,paths,constant_name,value,code):
    producer=__import__(module_name,fromlist=[constant_name])
    result=trials._execute(profile)
    for path in paths:
        target=result
        for key in path[:-1]: target=target[key]
        target[path[-1]]=value
    monkeypatch.setattr(producer,constant_name,value)

    with pytest.raises(ValueError,match='^RELEASE_TRIAL_'+code+'$'):
        trials._validate(profile,result)


@pytest.mark.parametrize(('profile','module_name','review_paths','code'),(
    ('observation_review','nexus.paper_observation_review',
        (('review',),('boundary_review',)),'OBSERVATION_REVIEW_SCOPE'),
    ('retained_balance','nexus.retained_balance_review',
        (('review',),),'RETAINED_BALANCE_REVIEW_SCOPE'),
))
def test_observation_and_retained_balance_policy_does_not_trust_producer_constant(
        monkeypatch,profile,module_name,review_paths,code):
    from nexus.alpaca_paper_contract import sha
    producer=__import__(module_name,fromlist=['POLICY'])
    result=trials._execute(profile)
    for path in review_paths:
        target=result
        for key in path: target=target[key]
        target['policy']='nexus.broader-producer-policy.v999'
        scope={key:target[key] for key in ('policy','account_sha256','head_sha256')}
        if profile=='observation_review':
            scope.update(opening_manifest_sha256=target['opening_manifest_sha256'],
                closing_manifest_sha256=target['closing_manifest_sha256'])
        else:
            scope.update(opening_balances=target['opening_balances'],
                opening_at=target['opening_at'],observed_balances=target['observed_balances'],
                observed_at=target['observed_at'])
        target['input_sha256']=sha(scope)
    monkeypatch.setattr(producer,'POLICY','nexus.broader-producer-policy.v999')

    with pytest.raises(ValueError,match='^RELEASE_TRIAL_'+code+'$'):
        trials._validate(profile,result)


def test_observation_nested_balance_policy_does_not_trust_producer_constant(
        monkeypatch):
    from nexus import retained_balance_review as producer
    from nexus.alpaca_paper_contract import sha
    result=trials._execute('observation_review')
    target=result['review']['retained_balance_review']
    target['policy']='nexus.broader-producer-policy.v999'
    target['input_sha256']=sha({key:target[key] for key in (
        'policy','account_sha256','head_sha256','opening_balances','opening_at',
        'observed_balances','observed_at')})
    monkeypatch.setattr(producer,'POLICY','nexus.broader-producer-policy.v999')

    with pytest.raises(ValueError,
            match='^RELEASE_TRIAL_OBSERVATION_REVIEW_BALANCE_BINDING$'):
        trials._validate('observation_review',result)


def test_observation_sample_limit_does_not_trust_producer_constant(monkeypatch):
    from nexus import paper_observation_review as producer
    result=trials._execute('observation_review')
    result['review']['boundary_sample_limit']=21
    result['boundary_review']['boundary_sample_limit']=21
    monkeypatch.setattr(producer,'MAX_SAMPLES',21)

    with pytest.raises(ValueError,match='^RELEASE_TRIAL_OBSERVATION_REVIEW_SCOPE$'):
        trials._validate('observation_review',result)


def test_open_terms_trial_rejects_partial_totals_or_promoted_hold_authority():
    from nexus.paper_open_order_terms import fixture_report, FLAGS
    result=fixture_report();trials._validate('open_order_terms',result)
    changed=copy.deepcopy(result);changed['unsupported']['remaining_buy_limit_principal_cap_usd']='250'
    with pytest.raises(ValueError,match='OPEN_TERMS_UNKNOWN'):trials._validate('open_order_terms',changed)
    for field in FLAGS:
        changed=copy.deepcopy(result);changed['observed'][field]=True
        with pytest.raises(ValueError,match='OPEN_TERMS_AUTHORITY'):trials._validate('open_order_terms',changed)


def test_open_terms_trial_requires_exact_public_schemas():
    from nexus.paper_open_order_terms import fixture_report
    class OpenTermsMapping(dict): pass
    result=fixture_report()
    for path in (('private_extension',),('observed','private_extension'),
            ('unsupported','private_extension')):
        changed=copy.deepcopy(result);target=changed
        for key in path[:-1]: target=target[key]
        target[path[-1]]=True
        code='OPEN_TERMS_PROFILE_SCHEMA' if len(path)==1 else 'OPEN_TERMS_REPORT_SCHEMA'
        with pytest.raises(ValueError,match=code):
            trials._validate('open_order_terms',changed)
    with pytest.raises(ValueError,match='OPEN_TERMS_PROFILE_SCHEMA'):
        trials._validate('open_order_terms',OpenTermsMapping(result))
    changed=copy.deepcopy(result);changed['observed']=OpenTermsMapping(changed['observed'])
    with pytest.raises(ValueError,match='OPEN_TERMS_REPORT_SCHEMA'):
        trials._validate('open_order_terms',changed)


@pytest.mark.parametrize(('path','value','code'),(
    (('source',),'BROADER_FIXTURE','OPEN_TERMS_PROFILE'),
    (('broker_connected',),True,'OPEN_TERMS_PROFILE_AUTHORITY'),
    (('observed','scope'),'BROADER_SCOPE','OPEN_TERMS_SCOPE'),
    (('observed','status'),'REVIEW_REQUIRED','OPEN_TERMS_OBSERVED'),
    (('observed','unsupported_rows'),1,'OPEN_TERMS_OBSERVED'),
    (('observed','review_reasons'),['PRIVATE_REASON'],'OPEN_TERMS_OBSERVED'),
    (('observed','normalized_terms_sha256'),'0'*64,'OPEN_TERMS_OBSERVED'),
    (('observed','summary_sha256'),'0'*64,'OPEN_TERMS_SUMMARY'),
    (('unsupported','reported_rows'),3,'OPEN_TERMS_UNSUPPORTED'),
    (('unsupported','supported_unique_orders'),2,'OPEN_TERMS_UNSUPPORTED'),
    (('unsupported','duplicate_rows_ignored'),1,'OPEN_TERMS_UNSUPPORTED'),
    (('unsupported','review_reasons'),[],'OPEN_TERMS_UNSUPPORTED'),
    (('unsupported','summary_sha256'),'0'*64,'OPEN_TERMS_SUMMARY'),
))
def test_open_terms_trial_consumes_all_fixed_evidence(path,value,code):
    from nexus.paper_open_order_terms import fixture_report
    changed=copy.deepcopy(fixture_report());target=changed
    for key in path[:-1]: target=target[key]
    target[path[-1]]=value
    with pytest.raises(ValueError,match=code):
        trials._validate('open_order_terms',changed)


def test_encrypted_observation_profile_cannot_claim_password_storage_or_replaced_originals():
    from nexus.encrypted_observation import AUTHORITY_FLAGS, fixture_report
    result=fixture_report();trials._validate('encrypted_observation',result)
    for field in AUTHORITY_FLAGS:
        changed=copy.deepcopy(result);changed[field]=True
        with pytest.raises(ValueError,match='ENCRYPTED_OBSERVATION_AUTHORITY'):trials._validate('encrypted_observation',changed)


def test_encrypted_observation_trial_requires_exact_public_schema():
    from nexus.encrypted_observation import fixture_report
    class EncryptedObservationMapping(dict): pass
    result=fixture_report();changed=copy.deepcopy(result);changed['private_extension']=True
    with pytest.raises(ValueError,match='ENCRYPTED_OBSERVATION_SCHEMA'):
        trials._validate('encrypted_observation',changed)
    with pytest.raises(ValueError,match='ENCRYPTED_OBSERVATION_SCHEMA'):
        trials._validate('encrypted_observation',EncryptedObservationMapping(result))


@pytest.mark.parametrize(('field','value','code'),(
    ('source','BROADER_SOURCE','ENCRYPTED_OBSERVATION_SCOPE'),
    ('limitations','Broader acceptance.','ENCRYPTED_OBSERVATION_SCOPE'),
    ('kdf','SCRYPT_PROVIDER_SELECTED','ENCRYPTED_OBSERVATION_POLICY'),
    ('cipher','AES256GCM_REUSED_NONCE','ENCRYPTED_OBSERVATION_POLICY'),
    ('roundtrip_matches',1,'ENCRYPTED_OBSERVATION_CRYPTO'),
))
def test_encrypted_observation_trial_consumes_fixed_scope(field,value,code):
    from nexus.encrypted_observation import fixture_report
    changed=copy.deepcopy(fixture_report());changed[field]=value
    with pytest.raises(ValueError,match=code):
        trials._validate('encrypted_observation',changed)


def test_security_policy_files_are_bound_to_source_fingerprint(tmp_path):
    for directory in ('nexus','tests','tools','.github/workflows','dashboard','installer'):(tmp_path/directory).mkdir(parents=True,exist_ok=True)
    for name in ('pyproject.toml','dashboard/portal_preview.html','installer/NexusOperative.iss'):(tmp_path/name).write_text('fixture')
    for name in ('.gitignore','.gitleaks.toml','.github/CODEOWNERS','.github/dependabot.yml'):
        before=trials.source_digest(tmp_path);path=tmp_path/name;path.write_text('policy')
        added=trials.source_digest(tmp_path);assert before!=added
        path.write_text('updated policy');assert trials.source_digest(tmp_path)!=added


def test_exchange_admission_crash_fixture_closes_windows_sensitive_connections(
        tmp_path,monkeypatch):
    """Temporary-directory cleanup must not inherit open SQLite handles."""
    from contextlib import contextmanager,closing
    import sqlite3
    from nexus import forward_drill
    opened=[]

    @contextmanager
    def tracking(resource):
        opened.append(resource)
        with closing(resource) as managed:
            yield managed

    monkeypatch.setattr(forward_drill,'closing',tracking)
    result=forward_drill._exchange_admission_crash(tmp_path/'crash')
    assert result['passed'] and len(opened)==2
    for connection in opened:
        with pytest.raises(sqlite3.ProgrammingError,match='closed'):
            connection.execute('SELECT 1')


def test_forward_trial_coverage_cannot_promote_injected_evidence_to_market_acceptance(
        synthetic_forward_profile):
    from nexus.forward_trial_review import FLAGS
    result=synthetic_forward_profile
    trials._validate('forward',result)
    stale=copy.deepcopy(result)
    stale['recovered']['coverage_review']['limitations']='obsolete coverage rules'
    with pytest.raises(ValueError,match='FORWARD_COVERAGE_SCOPE'):
        trials._validate('forward',stale)
    for target,field,code in ((result,'unconsumed','FORWARD_PROFILE_SCHEMA'),
        (result['recovered'],'unconsumed','FORWARD_RECOVERY_SCHEMA'),
        (result['fault_injection'],'unconsumed','FORWARD_FAULT_SCHEMA'),
        (result['fault_injection']['process_control_cleanup'],'unconsumed',
            'FORWARD_PROCESS_CONTROL_SCHEMA'),
        (result['scheduler_cadence'],'unconsumed','FORWARD_SCHEDULER_CADENCE_SCHEMA'),
        (result['scheduler_cadence']['nominal'],'unconsumed',
            'FORWARD_SCHEDULER_CADENCE_CASE_SCHEMA'),
        (result['exchange_admission_crash'],'unconsumed',
            'FORWARD_EXCHANGE_ADMISSION_CRASH_SCHEMA'),
        (result['recovered']['sessions'][0],'unconsumed','FORWARD_SESSION_SCHEMA'),
        (result['cycle_latency'],'unconsumed','FORWARD_LATENCY_SCHEMA'),
        (result['recovered']['coverage_review'],'unconsumed','FORWARD_COVERAGE_SCHEMA')):
        changed=copy.deepcopy(result)
        if target is result:changed[field]=True
        elif target is result['recovered']:changed['recovered'][field]=True
        elif target is result['fault_injection']:changed['fault_injection'][field]=True
        elif target is result['fault_injection']['process_control_cleanup']:
            changed['fault_injection']['process_control_cleanup'][field]=True
        elif target is result['scheduler_cadence']:
            changed['scheduler_cadence'][field]=True
        elif target is result['scheduler_cadence']['nominal']:
            changed['scheduler_cadence']['nominal'][field]=True
        elif target is result['exchange_admission_crash']:
            changed['exchange_admission_crash'][field]=True
        elif target is result['recovered']['sessions'][0]:changed['recovered']['sessions'][0][field]=True
        elif target is result['cycle_latency']:changed['cycle_latency'][field]=True
        else:changed['recovered']['coverage_review'][field]=True
        with pytest.raises(ValueError,match=code):trials._validate('forward',changed)
    changed=copy.deepcopy(result);changed['passed']=1
    with pytest.raises(ValueError,match='FORWARD_SCOPE'):trials._validate('forward',changed)
    changed=copy.deepcopy(result);changed['broker_connected']=1
    with pytest.raises(ValueError,match='FORWARD_AUTHORITY'):trials._validate('forward',changed)
    changed=copy.deepcopy(result)
    changed['recovered']['intermediate_event_policy_identity_rejected']=False
    with pytest.raises(ValueError,match='FORWARD_RECOVERY'):
        trials._validate('forward',changed)
    changed=copy.deepcopy(result)
    changed['recovered']['intermediate_event_lifecycle_rejected']=False
    with pytest.raises(ValueError,match='FORWARD_RECOVERY'):
        trials._validate('forward',changed)
    for name,field,value in (
        ('nominal','start_intervals',[7.0,7.0]),
        ('overrun','cycle_starts',[100.0,105.0]),
        ('overrun','overrun_seconds',0.0),
        ('invalid_clock','fetches',1),
        ('clock_regression','scheduler_reasons',[]),
        ('stalled_clock','ownership_released',False),
        ('nominal','burst_catchup_allowed',True)):
        changed=copy.deepcopy(result);changed['scheduler_cadence'][name][field]=value
        with pytest.raises(ValueError,match='FORWARD_SCHEDULER_CADENCE_EVIDENCE'):
            trials._validate('forward',changed)
    changed=copy.deepcopy(result);changed['scheduler_cadence']['passed']=1
    with pytest.raises(ValueError,match='FORWARD_SCHEDULER_CADENCE_EVIDENCE'):
        trials._validate('forward',changed)
    changed=copy.deepcopy(result);changed['scheduler_cadence']['live_orders_enabled']=True
    with pytest.raises(ValueError,match='FORWARD_SCHEDULER_CADENCE_AUTHORITY'):
        trials._validate('forward',changed)
    for field,value in (('process_terminated',False),
        ('marker_count_stable',False),('tail_review_required',False),
        ('trial_coverage_granted',True),('exit_code',80)):
        changed=copy.deepcopy(result)
        changed['exchange_admission_crash'][field]=value
        with pytest.raises(ValueError,match=
                'FORWARD_EXCHANGE_ADMISSION_CRASH_EVIDENCE'):
            trials._validate('forward',changed)
    changed=copy.deepcopy(result);changed['fault_injection']['source_loss']['fetches']=2
    with pytest.raises(ValueError,match='FORWARD_FAULT_EVIDENCE'):trials._validate('forward',changed)
    for field,value in (('post_pause_fetches',1),('worker_started',False),
        ('order_hash_preserved',False),('evidence_hash_preserved',False),('cold_reopen_disabled',False),
        ('healthy_reason','AUTOMATIC_RESTART')):
        changed=copy.deepcopy(result);changed['fault_injection']['source_loss'][field]=value
        with pytest.raises(ValueError,match='FORWARD_FAULT_EVIDENCE'):trials._validate('forward',changed)
    changed=copy.deepcopy(result)
    changed['fault_injection']['clock_regression']['review_reasons']=[]
    with pytest.raises(ValueError,match='FORWARD_FAULT_EVIDENCE'):trials._validate('forward',changed)
    changed=copy.deepcopy(result)
    changed['fault_injection']['invalid_clock']['reopened_evidence_sha256']='0'*64
    with pytest.raises(ValueError,match='FORWARD_FAULT_EVIDENCE'):trials._validate('forward',changed)
    changed=copy.deepcopy(result)
    changed['fault_injection']['stale_quote']['reopened_orders_sha256']='0'*64
    with pytest.raises(ValueError,match='FORWARD_FAULT_EVIDENCE'):trials._validate('forward',changed)
    changed=copy.deepcopy(result);changed['fault_injection']['live_orders_enabled']=True
    with pytest.raises(ValueError,match='FORWARD_FAULT_EVIDENCE'):trials._validate('forward',changed)
    changed=copy.deepcopy(result)
    changed['fault_injection']['process_control_cleanup']['keyboard_interrupt']['ownership_released']=False
    with pytest.raises(ValueError,match='FORWARD_PROCESS_CONTROL_EVIDENCE'):
        trials._validate('forward',changed)
    changed=copy.deepcopy(result);changed['recovered']['sessions'][0]['session']=result['recovered']['sessions'][1]['session']
    with pytest.raises(ValueError,match='FORWARD_SESSION_BINDING'):trials._validate('forward',changed)
    for field,value,code in (
        ('review_receipt_sha256','0'*63,'FORWARD_SESSION_BINDING'),
        ('review_reason_codes_sha256','0'*63,'FORWARD_SESSION_BINDING'),
        ('cut_evidence_stable',False,'FORWARD_SESSION_EVIDENCE'),
        ('cut_binding_verified',True,'FORWARD_SESSION_EVIDENCE'),
        ('order_snapshot_stable',False,'FORWARD_SESSION_EVIDENCE')):
        changed=copy.deepcopy(result);changed['recovered']['sessions'][0][field]=value
        with pytest.raises(ValueError,match=code):trials._validate('forward',changed)
    changed=copy.deepcopy(result);changed['cycle_latency']['p50_ms']=changed['cycle_latency']['p99_ms']+1
    with pytest.raises(ValueError,match='FORWARD_LATENCY_SCHEMA'):trials._validate('forward',changed)
    for field,value in (('retained_observations',279),('after','1970-01-01T00:16:41Z'),
        ('review_reasons',[]),('evidence_snapshot_sha256','0'*63),
        ('over_limit_coverage_gaps',0),('over_limit_coverage_gap_seconds','1299'),
        ('modeled_execution_events_in_window',39),
        ('bundle_bound_modeled_execution_events_in_window',1),
        ('unreconciled_modeled_execution_events_in_window',39),
        ('reconciliation_bundle_sha256','0'*64),
        ('retained_exchange_admissions',0),('exchange_admissions_in_window',0),
        ('exchange_admission_incidents_in_window',999),
        ('retained_exchange_admissions',True)):
        changed=copy.deepcopy(result);changed['recovered']['coverage_review'][field]=value
        with pytest.raises(ValueError,match='FORWARD_COVERAGE_EVIDENCE'):trials._validate('forward',changed)
    changed=copy.deepcopy(result)
    for field in ('modeled_execution_events_in_window',
            'bundle_bound_modeled_execution_events_in_window',
            'unreconciled_modeled_execution_events_in_window',
            'reconciliation_bundle_sha256'):
        changed=copy.deepcopy(result);del changed['recovered']['coverage_review'][field]
        with pytest.raises(ValueError,match='FORWARD_COVERAGE_SCHEMA'):
            trials._validate('forward',changed)
    for field in ('retained_exchange_admissions','exchange_admissions_in_window',
            'exchange_admission_incidents_in_window'):
        changed=copy.deepcopy(result);del changed['recovered']['coverage_review'][field]
        with pytest.raises(ValueError,match='FORWARD_COVERAGE_EVIDENCE'):
            trials._validate('forward',changed)
    changed=copy.deepcopy(result);changed['recovered']['coverage_review']['declared_public_covered_seconds']='1'
    with pytest.raises(ValueError,match='FORWARD_COVERAGE_SCOPE'):trials._validate('forward',changed)
    for field,value in (('incident_free_coverage_target_met',True),
        ('operational_incidents_present',False)):
        changed=copy.deepcopy(result);changed['recovered']['coverage_review'][field]=value
        with pytest.raises(ValueError,match='FORWARD_COVERAGE_SCOPE'):trials._validate('forward',changed)
    for field,value in (('retained_quote_recheck_applied',False),('recorded_eligibility_disagreements_in_window',1),
        ('recorded_eligibility_disagreements_in_window',False),('revalidated_eligible_observations_in_window',0),
        ('revalidated_rejected_observations_in_window',0),('eligibility_count_scope','VERIFIED_MARKET_COVERAGE')):
        changed=copy.deepcopy(result);changed['recovered']['coverage_review'][field]=value
        with pytest.raises(ValueError,match='FORWARD_COVERAGE_REVALIDATION'):trials._validate('forward',changed)
    for field in FLAGS:
        changed=copy.deepcopy(result);changed['recovered']['coverage_review'][field]=True
        with pytest.raises(ValueError,match='FORWARD_COVERAGE_AUTHORITY'):trials._validate('forward',changed)


def test_recovery_trial_consumes_exact_restored_scope():
    from pathlib import Path
    from nexus.release_roadmap import REVISION
    path=Path(__file__).resolve().parents[1]/'validation'/('release_trials_'+REVISION.replace('.','_')+'.json')
    result=json.loads(path.read_text())['profiles']['recovery'];trials._validate('recovery',result)
    class RecoveryMapping(dict):pass
    for changed,code in ((dict(result,unconsumed=True),'RECOVERY_PROFILE_SCHEMA'),
        (RecoveryMapping(result),'RECOVERY_PROFILE_SCHEMA')):
        with pytest.raises(ValueError,match=code):trials._validate('recovery',changed)
    cold=result['cold_halt_independence']
    changed=copy.deepcopy(result);changed['cold_halt_independence']=dict(cold,unconsumed=True)
    with pytest.raises(ValueError,match='RECOVERY_COLD_HALT_SCHEMA'):
        trials._validate('recovery',changed)
    for field in ('verified_halt_without_portfolio',
            'clear_requires_portfolio_reconciliation','positive_files_unchanged',
            'negative_files_unchanged','engagement_remained_off',
            'missing_history_artifacts_rejected'):
        changed=copy.deepcopy(result);changed['cold_halt_independence'][field]=False
        with pytest.raises(ValueError,match='RECOVERY_COLD_HALT_FENCES'):
            trials._validate('recovery',changed)
    for field in ('broker_connected','live_orders_enabled','money_movement_enabled',
            'automatic_start','automatic_repair','release_approved'):
        changed=copy.deepcopy(result);changed['cold_halt_independence'][field]=True
        with pytest.raises(ValueError,match='RECOVERY_COLD_HALT_AUTHORITY'):
            trials._validate('recovery',changed)
    changed=copy.deepcopy(result);changed['recovered']['unconsumed']=True
    with pytest.raises(ValueError,match='RECOVERY_RESULT_SCHEMA'):trials._validate('recovery',changed)
    changed=copy.deepcopy(result);changed['recovered']=RecoveryMapping(changed['recovered'])
    with pytest.raises(ValueError,match='RECOVERY_RESULT_SCHEMA'):trials._validate('recovery',changed)
    for field,value,code in (('verified_files',True,'RECOVERY_SCOPE'),
        ('broker_connected',0,'RECOVERY_AUTHORITY')):
        changed=copy.deepcopy(result);changed[field]=value
        with pytest.raises(ValueError,match=code):trials._validate('recovery',changed)
    for field,value,code in (('session','0'*15,'RECOVERY_ORDER_BINDING'),
        ('session_order_ids',[],'RECOVERY_ORDER_BINDING'),
        ('quote_observations',True,'RESTORE_ACCOUNTING'),
        ('source_modes',['PUBLIC_READER_SINGLE_SOURCE_UNATTESTED'],'RESTORE_ACCOUNTING'),
        ('policy_sha256','0'*64,'RECOVERY_EVIDENCE_BINDING'),
        ('account_sha256','0'*63,'RECOVERY_EVIDENCE_BINDING')):
        changed=copy.deepcopy(result);changed['recovered'][field]=value
        with pytest.raises(ValueError,match=code):trials._validate('recovery',changed)
    for field,value,code in (
        ('review_receipt_sha256','0'*63,'RECOVERY_EVIDENCE_BINDING'),
        ('review_reason_codes_sha256','0'*63,'RECOVERY_EVIDENCE_BINDING'),
        ('cut_evidence_stable',False,'RESTORE_ACCOUNTING'),
        ('cut_binding_verified',False,'RESTORE_ACCOUNTING'),
        ('order_snapshot_stable',False,'RESTORE_ACCOUNTING')):
        changed=copy.deepcopy(result);changed['recovered'][field]=value
        with pytest.raises(ValueError,match=code):trials._validate('recovery',changed)


@pytest.mark.parametrize('field',trials.FIRST_RUN_HTTP_CHECKS)
def test_http_first_run_acceptance_requires_each_scope_check(field):
    result=http_report();result['first_run_defaults'][field]=False
    with pytest.raises(trials.ReleaseTrialError,match='HTTP_FIRST_RUN_DEFAULTS'):trials._validate('http',result)

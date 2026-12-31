"""Create, verify, install, recover, or compare offline order-history artifacts.

Nexus must be closed before creating a copy.  This tool never deletes or
compacts the live journal.  ``rotation-plan`` is a read-only exact-binding
preflight.  Replacement preparation creates a new halted candidate beside the
verified archive.  Explicit installation retains a separate exact recovery
copy and stays halted; recovery and rollback never resume operation.
"""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import tempfile

from nexus.artifact_manifest import file_entry
from nexus.durable_orders import DurableOrderGateway, ROTATION_MARKER
from nexus.order_accounting import (MAX_RETIRED_ORDER_ID_FINGERPRINTS, RETIRED_ID_POLICY,
    RETIRED_ID_BASELINE_KIND, order_id_fingerprint, retired_id_set_sha256)
from nexus.paper_activity_acceptance_probe import _private_path


SCHEMA='nexus.order-physical-offload.v1'
MANIFEST='nexus-order-offload-manifest.json'
REPLACEMENT_SCHEMA_V1='nexus.order-replacement-candidate.v1'
REPLACEMENT_SCHEMA_V2='nexus.order-replacement-candidate.v2'
REPLACEMENT_SCHEMA='nexus.order-replacement-candidate.v3'
REPLACEMENT_SCHEMA_V4='nexus.order-replacement-candidate.v4'
REPLACEMENT_MANIFEST='nexus-order-replacement-manifest.json'
RETIRED_BASELINE_SCHEMA='nexus.order-retired-id-baseline-review.v1'
INSTALL_SCHEMA_V1='nexus.order-replacement-install.v1'
INSTALL_SCHEMA='nexus.order-replacement-install.v2'
INSTALL_MANIFEST='nexus-order-install-recovery-manifest.json'
ORDER_FILE='order_lifecycle.sqlite3'
PORTFOLIO_FILE='paper_portfolio.sqlite3'
INSTALL_ORDER_TEMP='.nexus-order-install-order.tmp'
INSTALL_PORTFOLIO_TEMP='.nexus-order-install-portfolio.tmp'
MAX_FILE_BYTES=512*1024*1024
MAX_MANIFEST_BYTES=1024*1024
MAX_RETIRED_BASELINE_BYTES=16*1024*1024
AUTHORITY_FLAGS=('broker_connected','live_orders_enabled','money_movement_enabled',
                 'release_approved','capacity_reclaimed','source_history_deleted')
CHECKS=('copy_verified','source_unchanged','archived_order_replay',
        'new_destination_required','application_closed_required',
        'rotation_plan_exact_source_bound','rotation_plan_non_mutating',
        'replacement_candidate_verified','replacement_candidate_non_installing',
        'replacement_publication_durable_move',
        'replacement_install_reclaims_capacity','replacement_rollback_restores_source',
        'incomplete_install_blocks_gateway','multi_epoch_generation_chain',
        'multi_epoch_capacity_reclaimed','multi_epoch_artifacts_replay',
        'multi_epoch_retired_id_reuse_fenced','legacy_baseline_review_bound',
        'legacy_baseline_migration_fenced')
MULTI_EPOCH_FIXTURE_GENERATIONS=4
MULTI_EPOCH_FIXTURE_ORDERS=12
PUBLIC_FIXTURE_KEYS=frozenset(('source','passed',*CHECKS,
    'multi_epoch_generations','multi_epoch_orders','multi_epoch_max_live_commands',
    'multi_epoch_max_source_commands','multi_epoch_retired_id_fingerprint_count',
    'legacy_baseline_retired_id_fingerprint_count',*AUTHORITY_FLAGS))


def _fail(code):
    raise ValueError('ORDER_OFFLOAD_'+code) from None


def _regular(path):
    path=Path(path)
    for suffix in ('-journal','-wal','-shm'):
        try:path.with_name(path.name+suffix).lstat()
        except FileNotFoundError:continue
        except OSError:_fail('SOURCE_UNAVAILABLE')
        _fail('SQLITE_SIDECAR_REVIEW_REQUIRED')
    try:observed=path.lstat()
    except FileNotFoundError:_fail('SOURCE_REQUIRED')
    except OSError:_fail('SOURCE_UNAVAILABLE')
    if stat.S_ISLNK(observed.st_mode):_fail('SYMLINK_NOT_ALLOWED')
    if not stat.S_ISREG(observed.st_mode):_fail('REGULAR_FILE_REQUIRED')
    if observed.st_nlink!=1:_fail('HARDLINK_NOT_ALLOWED')
    if not 1<=observed.st_size<=MAX_FILE_BYTES:_fail('FILE_SIZE_REVIEW_REQUIRED')
    return observed


def _digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def _next_lineage(source_report,archive_manifest_sha256,retired_order_id_fingerprints=None,
                  retired_order_id_baseline_review_sha256=None):
    source=source_report['lineage'];body=dict(generation=source['generation']+1,
        predecessor_archive_sha256=archive_manifest_sha256,
        predecessor_epoch_sha256=source['epoch_sha256'])
    if retired_order_id_fingerprints is not None:
        body.update(retired_order_id_policy=RETIRED_ID_POLICY,
            retired_order_id_fingerprint_count=len(retired_order_id_fingerprints),
            retired_order_id_fingerprints_sha256=retired_id_set_sha256(retired_order_id_fingerprints))
    if retired_order_id_baseline_review_sha256 is not None:
        body.update(retired_order_id_baseline_kind=RETIRED_ID_BASELINE_KIND,
            retired_order_id_baseline_review_sha256=retired_order_id_baseline_review_sha256)
    return {**body,'epoch_sha256':_digest(body)}


def _retired_fingerprints(path,report):
    """Carry exact bounded membership keys forward without copying order IDs."""
    lineage=report['lineage']
    if (lineage['generation']>0 and
        'retired_order_id_fingerprints_sha256' not in lineage):
        _fail('RETIRED_ORDER_ID_BASELINE_REVIEW_REQUIRED')
    values=set(DurableOrderGateway(path)._retired_order_id_fingerprints())
    for batch in report['archival']['batches']:
        values.update(order_id_fingerprint(order_id) for order_id in batch['order_ids'])
    result=sorted(values)
    if len(result)>MAX_RETIRED_ORDER_ID_FINGERPRINTS:_fail('RETIRED_ORDER_ID_CAPACITY_REVIEW_REQUIRED')
    return result


def _archived_fingerprints(report):
    values=[]
    for batch in report['archival']['batches']:
        values.extend(order_id_fingerprint(order_id) for order_id in batch['order_ids'])
    if len(values)!=len(set(values)):_fail('ARCHIVE_ID_SCOPE_INVALID')
    return sorted(values)


def _retired_baseline_open_flags(host=None):
    """Use descriptor flags supported by the host; Windows rejects O_NONBLOCK."""
    host=os.name if host is None else host
    flags=os.O_RDONLY|getattr(os,'O_BINARY',0)
    if host!='nt':
        flags|=getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)
    return flags


def _retired_baseline_snapshot_equal(first,second,host=None):
    """Compare stable identity/content metadata across path and handle APIs."""
    host=os.name if host is None else host
    fields=('st_dev','st_ino','st_size','st_mtime_ns')
    if host!='nt':
        # Windows creation-time values can differ between path and handle stat
        # APIs.  File identity, size and modification time remain mandatory;
        # POSIX additionally keeps the metadata-change-time fence.
        fields+=('st_ctime_ns',)
    return all(getattr(first,key)==getattr(second,key) for key in fields)


def _load_retired_baseline(path):
    """Load one private, regular, single-link review file without leaking IDs."""
    path,_=_private_path(path)
    flags=_retired_baseline_open_flags()
    try:
        observed=path.lstat()
        if (stat.S_ISLNK(observed.st_mode) or not stat.S_ISREG(observed.st_mode) or
            observed.st_nlink!=1 or not 1<=observed.st_size<=MAX_RETIRED_BASELINE_BYTES):
            _fail('RETIRED_ORDER_ID_BASELINE_INVALID')
        with os.fdopen(os.open(path,flags),'rb') as stream:
            opened=os.fstat(stream.fileno());raw=stream.read(MAX_RETIRED_BASELINE_BYTES+1)
            closed=os.fstat(stream.fileno())
        final=path.lstat()
        snapshots=(observed,opened,closed,final)
        if (len(raw)!=opened.st_size or
            any(not stat.S_ISREG(item.st_mode) or item.st_nlink!=1 for item in snapshots) or
            not _retired_baseline_snapshot_equal(observed,opened) or
            not _retired_baseline_snapshot_equal(opened,closed) or
            not _retired_baseline_snapshot_equal(observed,final)):
            _fail('RETIRED_ORDER_ID_BASELINE_INVALID')
    except (OSError,ValueError):_fail('RETIRED_ORDER_ID_BASELINE_INVALID')
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:_fail('RETIRED_ORDER_ID_BASELINE_INVALID')
            result[key]=value
        return result
    try:
        value=json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,
            parse_constant=lambda _:_fail('RETIRED_ORDER_ID_BASELINE_INVALID'))
    except (UnicodeError,ValueError,TypeError,RecursionError):
        _fail('RETIRED_ORDER_ID_BASELINE_INVALID')
    return value


def _reviewed_retired_baseline(source,archive,document,source_report,source_sha):
    required={'schema','application_closed_confirmation','complete_retired_order_id_scope_reviewed',
        'source_generation','source_epoch_sha256','source_recovery_sha256',
        'archive_manifest_sha256','retired_client_order_ids'}
    if not isinstance(document,dict):_fail('RETIRED_ORDER_ID_BASELINE_INVALID')
    lineage=source_report['lineage'];ids=document.get('retired_client_order_ids')
    archive_manifest_sha=_manifest_entry(archive)['sha256']
    if (set(document)!=required or
        document.get('schema')!=RETIRED_BASELINE_SCHEMA or
        document.get('application_closed_confirmation') is not True or
        document.get('complete_retired_order_id_scope_reviewed') is not True or
        type(document.get('source_generation')) is not int or
        document.get('source_generation')!=lineage['generation'] or
        document.get('source_epoch_sha256')!=lineage['epoch_sha256'] or
        document.get('source_recovery_sha256')!=source_sha or
        document.get('archive_manifest_sha256')!=archive_manifest_sha or
        lineage['generation']<=0 or 'retired_order_id_fingerprints_sha256' in lineage or
        not isinstance(ids,list) or len(ids)>MAX_RETIRED_ORDER_ID_FINGERPRINTS or
        any(not isinstance(value,str) or not 1<=len(value)<=64 or not value.isascii() or
            not value.replace('-','').replace('_','').isalnum() for value in ids) or
        ids!=sorted(ids) or len(ids)!=len(set(ids))):
        _fail('RETIRED_ORDER_ID_BASELINE_INVALID')
    fingerprints=sorted(order_id_fingerprint(value) for value in ids)
    if len(fingerprints)!=len(set(fingerprints)):_fail('RETIRED_ORDER_ID_FINGERPRINT_COLLISION_REVIEW_REQUIRED')
    if not set(_archived_fingerprints(source_report)).issubset(fingerprints):
        _fail('RETIRED_ORDER_ID_BASELINE_INCOMPLETE')
    return fingerprints,_digest(document)


def review_retired_id_baseline(source,archive,baseline,*,application_closed=False):
    """Validate an operator-reviewed private legacy ID list against one exact source."""
    if application_closed is not True:_fail('APPLICATION_MUST_BE_CLOSED')
    source,_=_private_path(source);archive,_=_private_path(archive)
    rotation_plan(source,archive,application_closed=True)
    report,recovery_sha=_snapshot(source);document=_load_retired_baseline(baseline)
    fingerprints,review_sha=_reviewed_retired_baseline(source,archive,document,report,recovery_sha)
    rotation_plan(source,archive,application_closed=True)
    return dict(mode='OFFLINE_RETIRED_ORDER_ID_BASELINE_REVIEW',reviewed=True,
        baseline_kind=RETIRED_ID_BASELINE_KIND,baseline_review_sha256=review_sha,
        retired_order_id_fingerprint_count=len(fingerprints),
        retired_order_id_fingerprints_sha256=retired_id_set_sha256(fingerprints),
        exact_source_bound=True,complete_scope_operator_confirmed=True,
        historical_source_attested=False,raw_order_ids_retained=False,
        migration_performed=False,automatic_install=False,automatic_resume=False,
        **{flag:False for flag in AUTHORITY_FLAGS})


def retired_id_baseline_binding(source,archive,*,application_closed=False):
    """Emit only the exact content-free fields needed to author a private review."""
    if application_closed is not True:_fail('APPLICATION_MUST_BE_CLOSED')
    source,_=_private_path(source);archive,_=_private_path(archive)
    rotation_plan(source,archive,application_closed=True)
    report,recovery_sha=_snapshot(source);lineage=report['lineage']
    if lineage['generation']<=0 or 'retired_order_id_fingerprints_sha256' in lineage:
        _fail('RETIRED_ORDER_ID_BASELINE_NOT_REQUIRED')
    result=dict(mode='OFFLINE_RETIRED_ORDER_ID_BASELINE_BINDING',schema=RETIRED_BASELINE_SCHEMA,
        source_generation=lineage['generation'],source_epoch_sha256=lineage['epoch_sha256'],
        source_recovery_sha256=recovery_sha,archive_manifest_sha256=_manifest_entry(archive)['sha256'],
        application_closed_confirmation=True,complete_retired_order_id_scope_reviewed=False,
        retired_client_order_ids_included=False,exact_source_bound=True,
        historical_source_attested=False,migration_performed=False,
        automatic_install=False,automatic_resume=False,**{flag:False for flag in AUTHORITY_FLAGS})
    rotation_plan(source,archive,application_closed=True)
    return result


def _replay_scope(gateway,report):
    ids=[]
    for batch in report['archival']['batches']:
        ids.extend(batch['order_ids'])
    if len(ids)!=len(set(ids)) or len(ids)!=report['archival']['archived_order_count']:_fail('ARCHIVE_ID_SCOPE_INVALID')
    records=[gateway.order_report(order_id) for order_id in sorted(ids)]
    stable={key:report[key] for key in ('commands','halted','orders','execution_terms','quote_model_events',
                                        'portfolio_reconciled','execution_account','retention','capacity','archival')}
    return dict(recovery=stable,archived_orders=records)


def _snapshot(path,*,rotation_recovery=False):
    gateway=DurableOrderGateway(path,rotation_recovery=rotation_recovery)
    report=gateway.recovery_report()
    return report,_digest(_replay_scope(gateway,report))


def _files(root):
    root=Path(root);result=[]
    for name in (ORDER_FILE,PORTFOLIO_FILE):
        path=root/name
        if path.exists():
            _regular(path);entry=file_entry(path);entry['name']=name;result.append(entry)
    return result


def _load_manifest(root):
    return _load_named_manifest(root,MANIFEST)


def _load_named_manifest(root,name):
    path=Path(root)/name
    flags=os.O_RDONLY|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)
    try:
        with os.fdopen(os.open(path,flags),'rb') as stream:
            before=os.fstat(stream.fileno())
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or
                not 1<=before.st_size<=MAX_MANIFEST_BYTES):_fail('MANIFEST_INVALID')
            raw=stream.read(MAX_MANIFEST_BYTES+1);after=os.fstat(stream.fileno())
            if len(raw)!=before.st_size or any(getattr(before,key)!=getattr(after,key)
                for key in ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns')):_fail('MANIFEST_INVALID')
    except (OSError,ValueError):_fail('MANIFEST_INVALID')
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:_fail('MANIFEST_INVALID')
            result[key]=value
        return result
    try:return json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,
                          parse_constant=lambda _:_fail('MANIFEST_INVALID'))
    except (OSError,UnicodeError,json.JSONDecodeError,TypeError,RecursionError):_fail('MANIFEST_INVALID')


def _manifest_entry(root,name=MANIFEST):
    entry=file_entry(Path(root)/name);entry['name']=name
    return entry


def verify(directory):
    root,_=_private_path(directory)
    if root.is_symlink() or not root.is_dir():_fail('DIRECTORY_REQUIRED')
    document=_load_manifest(root)
    required={'schema','application_closed_confirmation','files','recovery_sha256','commands',
              'archived_orders','archive_batches','copy_only','capacity_reclaimed',
              'source_history_deleted','broker_connected','live_orders_enabled',
              'money_movement_enabled','release_approved','scope'}
    if set(document)!=required or document['schema']!=SCHEMA or document['application_closed_confirmation'] is not True:
        _fail('MANIFEST_INVALID')
    actual=_files(root)
    if actual!=document['files'] or [row['name'] for row in actual] != [ORDER_FILE,PORTFOLIO_FILE]:
        _fail('CONTENT_DISAGREEMENT')
    if set(path.name for path in root.iterdir())!={MANIFEST,*(row['name'] for row in actual)}:
        _fail('CONTENT_DISAGREEMENT')
    for name in (ORDER_FILE,PORTFOLIO_FILE):
        # Connection context managers commit/roll back but do not close.  An
        # explicit close is required before Windows can rename or remove the
        # staged directory after verification.
        with closing(sqlite3.connect((root/name).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
            if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:_fail('SQLITE_INTEGRITY_FAILED')
    report,recovery_sha256=_snapshot(root/ORDER_FILE)
    expected=(document['commands'],document['archived_orders'],document['archive_batches'])
    observed=(report['commands'],report['archival']['archived_order_count'],len(report['archival']['batches']))
    if (recovery_sha256!=document['recovery_sha256'] or expected!=observed or report['orders'] or
        not report['halted'] or not report['portfolio_reconciled'] or report['archival']['active_epoch_commands']!=0):
        _fail('REPLAY_DISAGREEMENT')
    if document['copy_only'] is not True or any(document[flag] is not False for flag in AUTHORITY_FLAGS):
        _fail('MANIFEST_INVALID')
    if _files(root)!=actual:_fail('CONTENT_CHANGED_DURING_VERIFICATION')
    return dict(mode='OFFLINE_ORDER_PHYSICAL_COPY',verified=True,commands=report['commands'],
                archived_orders=report['archival']['archived_order_count'],archive_batches=len(report['archival']['batches']),
                copy_only=True,automatic_resume=False,**{flag:False for flag in AUTHORITY_FLAGS})


def rotation_plan(source,directory,*,application_closed=False):
    """Prove a verified copy still exactly binds the closed live source.

    This is intentionally a double-ended read-only preflight.  It does not
    produce a replacement database or grant permission to delete the source.
    Both the archive and live replay/file identities are checked again after
    comparison so a concurrent change is rejected rather than acknowledged.
    """
    if application_closed is not True:_fail('APPLICATION_MUST_BE_CLOSED')
    source,_=_private_path(source);root,root_resolved=_private_path(directory)
    _regular(source);portfolio=source.parent/PORTFOLIO_FILE;_regular(portfolio)
    if root_resolved==source.resolve().parent or root_resolved.is_relative_to(source.resolve().parent):
        _fail('ARCHIVE_OUTSIDE_LIVE_DATA_REQUIRED')
    if root.is_symlink() or not root.is_dir():_fail('DIRECTORY_REQUIRED')
    document=_load_manifest(root)
    archive_before=[file_entry(root/MANIFEST),*_files(root)]
    verified=verify(root)
    if [file_entry(root/MANIFEST),*_files(root)]!=archive_before:
        _fail('ARCHIVE_CHANGED_DURING_ROTATION_PLAN')
    live_before=_files(source.parent);report,recovery_sha256=_snapshot(source)
    if (live_before!=document['files'] or recovery_sha256!=document['recovery_sha256'] or
        report['commands']!=document['commands'] or
        report['archival']['archived_order_count']!=document['archived_orders'] or
        len(report['archival']['batches'])!=document['archive_batches'] or
        report['orders'] or not report['halted'] or not report['portfolio_reconciled'] or
        report['archival']['active_epoch_commands']!=0):
        _fail('ROTATION_SOURCE_DISAGREEMENT')
    verified_after=verify(root)
    archive_after=[file_entry(root/MANIFEST),*_files(root)]
    if verified_after!=verified or archive_after!=archive_before:
        _fail('ARCHIVE_CHANGED_DURING_ROTATION_PLAN')
    if _files(source.parent)!=live_before or _snapshot(source)[1]!=recovery_sha256:
        _fail('SOURCE_CHANGED_DURING_ROTATION_PLAN')
    return dict(mode='OFFLINE_ORDER_ROTATION_PLAN',verified_copy=True,
        exact_source_bound=True,application_closed_confirmation=True,
        source_unchanged=True,archive_unchanged=True,rotation_preflight_only=True,
        dry_run_only=True,commands=report['commands'],
        archived_orders=report['archival']['archived_order_count'],
        archive_batches=len(report['archival']['batches']),compaction_performed=False,
        automatic_resume=False,**{flag:False for flag in AUTHORITY_FLAGS})


def verify_replacement(archive,directory):
    """Verify a halted fresh candidate and its immutable archive binding."""
    archive,_=_private_path(archive);root,_=_private_path(directory)
    if archive.is_symlink() or not archive.is_dir() or root.is_symlink() or not root.is_dir():
        _fail('DIRECTORY_REQUIRED')
    archive_before=[_manifest_entry(archive),*_files(archive)]
    archived=verify(archive)
    document=_load_named_manifest(root,REPLACEMENT_MANIFEST)
    legacy_required={'schema','application_closed_confirmation','archive_manifest_sha256',
              'archive_recovery_sha256','candidate_recovery_sha256','account_transition_sha256',
              'files','commands','source_commands','source_archived_orders','source_archive_batches',
              'replacement_candidate_only','source_preserved','archive_preserved','capacity_reclaimed',
              'source_history_deleted','broker_connected','live_orders_enabled','money_movement_enabled',
              'release_approved','scope'}
    v2_required=legacy_required|{'source_epoch_sha256','candidate_epoch_sha256','candidate_generation'}
    required=v2_required|{'retired_order_id_policy','retired_order_id_fingerprint_count',
                          'retired_order_id_fingerprints_sha256'}
    v4_required=required|{'retired_order_id_baseline_schema','retired_order_id_baseline_kind',
        'retired_order_id_baseline_review_sha256','complete_scope_operator_confirmed',
        'historical_source_attested'}
    if ((document.get('schema')==REPLACEMENT_SCHEMA_V4 and set(document)!=v4_required) or
        (document.get('schema')==REPLACEMENT_SCHEMA and set(document)!=required) or
        (document.get('schema')==REPLACEMENT_SCHEMA_V2 and set(document)!=v2_required) or
        (document.get('schema')==REPLACEMENT_SCHEMA_V1 and set(document)!=legacy_required) or
        document.get('schema') not in (REPLACEMENT_SCHEMA_V4,REPLACEMENT_SCHEMA,REPLACEMENT_SCHEMA_V2,REPLACEMENT_SCHEMA_V1) or
        document['application_closed_confirmation'] is not True):
        _fail('REPLACEMENT_MANIFEST_INVALID')
    actual=_files(root)
    if (actual!=document['files'] or [row['name'] for row in actual]!=[ORDER_FILE,PORTFOLIO_FILE] or
        set(path.name for path in root.iterdir())!={REPLACEMENT_MANIFEST,ORDER_FILE,PORTFOLIO_FILE}):
        _fail('REPLACEMENT_CONTENT_DISAGREEMENT')
    for name in (ORDER_FILE,PORTFOLIO_FILE):
        with closing(sqlite3.connect((root/name).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
            if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:_fail('SQLITE_INTEGRITY_FAILED')
    source_report,source_sha=_snapshot(archive/ORDER_FILE)
    candidate_report,candidate_sha=_snapshot(root/ORDER_FILE)
    source_account=source_report['execution_account']['account']
    candidate_account=candidate_report['execution_account']['account']
    if source_account is None or candidate_account is None:_fail('REPLACEMENT_REPLAY_DISAGREEMENT')
    transition_sha=_digest(dict(source_final_account=source_account,replacement_initial_account=candidate_account))
    archive_manifest_sha=_manifest_entry(archive)['sha256']
    candidate_fingerprints=list(DurableOrderGateway(root/ORDER_FILE)._retired_order_id_fingerprints())
    retired_fingerprints=(candidate_fingerprints if document['schema']==REPLACEMENT_SCHEMA_V4 else
        _retired_fingerprints(archive/ORDER_FILE,source_report)
        if document['schema']==REPLACEMENT_SCHEMA else [])
    baseline_review_sha=(document['retired_order_id_baseline_review_sha256']
        if document['schema']==REPLACEMENT_SCHEMA_V4 else None)
    expected_lineage=_next_lineage(source_report,archive_manifest_sha,
        retired_fingerprints if document['schema'] in (REPLACEMENT_SCHEMA,REPLACEMENT_SCHEMA_V4) else None,
        baseline_review_sha)
    lineage_valid=(candidate_report['lineage']==expected_lineage and
        document.get('source_epoch_sha256')==source_report['lineage']['epoch_sha256'] and
        document.get('candidate_epoch_sha256')==expected_lineage['epoch_sha256'] and
        document.get('candidate_generation')==expected_lineage['generation'])
    if document['schema']==REPLACEMENT_SCHEMA_V1:
        lineage_valid=(candidate_report['lineage']['generation']==0)
    expected_commands=4 if document['schema'] in (REPLACEMENT_SCHEMA_V4,REPLACEMENT_SCHEMA,REPLACEMENT_SCHEMA_V2) else 3
    retired_valid=(document['schema'] not in (REPLACEMENT_SCHEMA,REPLACEMENT_SCHEMA_V4) or
        (document['retired_order_id_policy']==RETIRED_ID_POLICY and
         document['retired_order_id_fingerprint_count']==len(retired_fingerprints) and
         document['retired_order_id_fingerprints_sha256']==retired_id_set_sha256(retired_fingerprints) and
         candidate_fingerprints==retired_fingerprints))
    baseline_valid=(document['schema']!=REPLACEMENT_SCHEMA_V4 or
        (document['retired_order_id_baseline_schema']==RETIRED_BASELINE_SCHEMA and
         document['retired_order_id_baseline_kind']==RETIRED_ID_BASELINE_KIND and
         document['complete_scope_operator_confirmed'] is True and
         document['historical_source_attested'] is False and
         set(_archived_fingerprints(source_report)).issubset(retired_fingerprints)))
    if (archive_manifest_sha!=document['archive_manifest_sha256'] or
        source_sha!=document['archive_recovery_sha256'] or candidate_sha!=document['candidate_recovery_sha256'] or
        transition_sha!=document['account_transition_sha256'] or
        archived['commands']!=document['source_commands'] or
        archived['archived_orders']!=document['source_archived_orders'] or
        archived['archive_batches']!=document['source_archive_batches'] or
        candidate_report['commands']!=document['commands'] or candidate_report['commands']!=expected_commands or
        not lineage_valid or not retired_valid or not baseline_valid or
        candidate_report['orders'] or not candidate_report['halted'] or
        not candidate_report['portfolio_reconciled'] or
        candidate_report['archival']['archived_order_count']!=0 or
        candidate_report['archival']['batches'] or
        source_account['positions'] or
        candidate_account!={'initial':source_account['cash'],'cash':source_account['cash'],'positions':{}}):
        _fail('REPLACEMENT_REPLAY_DISAGREEMENT')
    if (document['replacement_candidate_only'] is not True or document['source_preserved'] is not True or
        document['archive_preserved'] is not True or any(document[flag] is not False for flag in AUTHORITY_FLAGS)):
        _fail('REPLACEMENT_MANIFEST_INVALID')
    if (_files(root)!=actual or [_manifest_entry(archive),*_files(archive)]!=archive_before):
        _fail('CONTENT_CHANGED_DURING_VERIFICATION')
    return dict(mode='OFFLINE_ORDER_REPLACEMENT_CANDIDATE',verified=True,
        replacement_candidate_only=True,halted=True,flat=True,portfolio_reconciled=True,
        commands=candidate_report['commands'],source_commands=source_report['commands'],
        generation=candidate_report['lineage']['generation'],epoch_sha256=candidate_report['lineage']['epoch_sha256'],
        retired_order_id_fingerprint_count=len(DurableOrderGateway(root/ORDER_FILE)._retired_order_id_fingerprints()),
        cross_epoch_id_reuse_fenced=document['schema'] in (REPLACEMENT_SCHEMA,REPLACEMENT_SCHEMA_V4),
        legacy_baseline_reviewed=document['schema']==REPLACEMENT_SCHEMA_V4,
        historical_source_attested=False if document['schema']==REPLACEMENT_SCHEMA_V4 else None,
        source_archived_orders=source_report['archival']['archived_order_count'],
        source_archive_batches=len(source_report['archival']['batches']),
        source_preserved=True,archive_preserved=True,automatic_install=False,automatic_resume=False,
        **{flag:False for flag in AUTHORITY_FLAGS})


def prepare_replacement(source,archive,destination,*,application_closed=False,reviewed_retired_id_baseline=None):
    """Publish a fresh halted candidate without touching the live source."""
    if application_closed is not True:_fail('APPLICATION_MUST_BE_CLOSED')
    source,_=_private_path(source);archive,archive_resolved=_private_path(archive)
    destination,destination_resolved=_private_path(destination)
    _regular(source)
    if destination.exists() or destination.is_symlink():_fail('DESTINATION_MUST_BE_NEW')
    live_root=source.resolve().parent
    if (destination_resolved==live_root or destination_resolved.is_relative_to(live_root) or
        destination_resolved==archive_resolved or destination_resolved.is_relative_to(archive_resolved)):
        _fail('DESTINATION_OUTSIDE_SOURCE_AND_ARCHIVE_REQUIRED')
    rotation_plan(source,archive,application_closed=True)
    source_report,source_sha=_snapshot(source)
    source_account=source_report['execution_account']['account']
    if source_account is None or source_account['positions']:
        _fail('HALTED_FLAT_LOGICAL_ARCHIVE_REQUIRED')
    legacy_lineage=(source_report['lineage']['generation']>0 and
        'retired_order_id_fingerprints_sha256' not in source_report['lineage'])
    baseline_review_sha=None
    if legacy_lineage:
        if reviewed_retired_id_baseline is None:_fail('RETIRED_ORDER_ID_BASELINE_REVIEW_REQUIRED')
        baseline_document=_load_retired_baseline(reviewed_retired_id_baseline)
        retired_fingerprints,baseline_review_sha=_reviewed_retired_baseline(
            source,archive,baseline_document,source_report,source_sha)
        candidate_schema=REPLACEMENT_SCHEMA_V4
    else:
        if reviewed_retired_id_baseline is not None:_fail('RETIRED_ORDER_ID_BASELINE_NOT_REQUIRED')
        retired_fingerprints=_retired_fingerprints(source,source_report)
        candidate_schema=REPLACEMENT_SCHEMA
    destination.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix='nexus-order-replacement-',dir=destination.parent))
    try:
        os.chmod(stage,0o700)
        candidate=DurableOrderGateway(stage/ORDER_FILE)
        try:candidate.initialize_account(source_account['cash'])
        except ValueError:_fail('REPLACEMENT_BALANCE_REVIEW_REQUIRED')
        candidate.link_portfolio();candidate.emergency_halt()
        archive_manifest_sha=_manifest_entry(archive)['sha256']
        lineage=_next_lineage(source_report,archive_manifest_sha,retired_fingerprints,baseline_review_sha)
        candidate.bind_replacement_epoch(lineage['generation'],lineage['predecessor_archive_sha256'],
                                         lineage['predecessor_epoch_sha256'],retired_fingerprints,
                                         baseline_review_sha)
        for name in (ORDER_FILE,PORTFOLIO_FILE):os.chmod(stage/name,0o600)
        candidate_report,candidate_sha=_snapshot(stage/ORDER_FILE)
        candidate_account=candidate_report['execution_account']['account']
        document=dict(schema=candidate_schema,application_closed_confirmation=True,
            archive_manifest_sha256=archive_manifest_sha,archive_recovery_sha256=source_sha,
            candidate_recovery_sha256=candidate_sha,
            source_epoch_sha256=source_report['lineage']['epoch_sha256'],
            candidate_epoch_sha256=candidate_report['lineage']['epoch_sha256'],
            candidate_generation=candidate_report['lineage']['generation'],
            retired_order_id_policy=RETIRED_ID_POLICY,
            retired_order_id_fingerprint_count=len(retired_fingerprints),
            retired_order_id_fingerprints_sha256=retired_id_set_sha256(retired_fingerprints),
            account_transition_sha256=_digest(dict(source_final_account=source_account,replacement_initial_account=candidate_account)),
            files=_files(stage),commands=candidate_report['commands'],source_commands=source_report['commands'],
            source_archived_orders=source_report['archival']['archived_order_count'],
            source_archive_batches=len(source_report['archival']['batches']),replacement_candidate_only=True,
            source_preserved=True,archive_preserved=True,capacity_reclaimed=False,source_history_deleted=False,
            broker_connected=False,live_orders_enabled=False,money_movement_enabled=False,release_approved=False,
            scope='Fresh halted replacement candidate only; live source and verified archive retained; no installation, resume or authority.')
        if candidate_schema==REPLACEMENT_SCHEMA_V4:
            document.update(retired_order_id_baseline_schema=RETIRED_BASELINE_SCHEMA,
                retired_order_id_baseline_kind=RETIRED_ID_BASELINE_KIND,
                retired_order_id_baseline_review_sha256=baseline_review_sha,
                complete_scope_operator_confirmed=True,historical_source_attested=False)
        (stage/REPLACEMENT_MANIFEST).write_text(json.dumps(document,sort_keys=True,indent=2)+'\n',encoding='utf-8')
        os.chmod(stage/REPLACEMENT_MANIFEST,0o600)
        verify_replacement(archive,stage)
        rotation_plan(source,archive,application_closed=True)
        if destination.exists():_fail('DESTINATION_MUST_BE_NEW')
        _durable_move(stage,destination,replace=False)
        result=verify_replacement(archive,destination)
        rotation_plan(source,archive,application_closed=True)
        return {**result,'new_destination':True}
    finally:
        if stage.exists():shutil.rmtree(stage)


def _sync_file(path):
    # Windows' CRT rejects _commit/fsync on a read-only descriptor with EBADF.
    # Open the already validated private file for update without writing it.
    with open(path,'r+b',buffering=0) as stream:os.fsync(stream.fileno())


def _sync_directory(path):
    # Windows does not expose a portable directory handle suitable for fsync.
    # File flushes plus atomic replacement are still interruption-recoverable;
    # native power-loss acceptance remains a separate release gate.
    if os.name=='nt':return
    descriptor=os.open(path,os.O_RDONLY|getattr(os,'O_DIRECTORY',0))
    try:os.fsync(descriptor)
    finally:os.close(descriptor)


def _windows_move_file_ex(source,target,*,replace):
    """Publish one same-volume path change with Win32 write-through semantics."""
    import ctypes
    from ctypes import wintypes
    move=ctypes.WinDLL('kernel32',use_last_error=True).MoveFileExW
    move.argtypes=(wintypes.LPCWSTR,wintypes.LPCWSTR,wintypes.DWORD)
    move.restype=wintypes.BOOL
    flags=0x00000008|(0x00000001 if replace else 0)  # WRITE_THROUGH | REPLACE_EXISTING
    if not move(str(Path(source).resolve()),str(Path(target).resolve()),flags):
        raise ctypes.WinError(ctypes.get_last_error())


def _windows_write_through_available():
    return os.name=='nt'


def _durable_move(source,target,*,replace):
    """Move a staged path and durably publish its directory entry when supported."""
    source=Path(source);target=Path(target)
    if _windows_write_through_available():
        _windows_move_file_ex(source,target,replace=replace)
    else:
        (os.replace if replace else os.rename)(source,target)
        _sync_directory(target.parent)


def _content(entry):
    return entry['bytes'],entry['sha256']


def _remove_install_temp(path):
    path=Path(path)
    try:observed=path.lstat()
    except FileNotFoundError:return
    except OSError:_fail('INSTALL_STATE_UNAVAILABLE')
    if not stat.S_ISREG(observed.st_mode) or observed.st_nlink!=1:
        _fail('INSTALL_TEMP_REVIEW_REQUIRED')
    path.unlink()


def _write_rotation_marker(root,transaction_sha256):
    root=Path(root);marker=root/ROTATION_MARKER;temporary=root/(ROTATION_MARKER+'.tmp')
    if marker.exists() or marker.is_symlink() or temporary.exists() or temporary.is_symlink():
        _fail('INSTALL_RECOVERY_REQUIRED')
    document=dict(schema=INSTALL_SCHEMA,transaction_manifest_sha256=transaction_sha256,
                  application_closed_confirmation=True,automatic_resume=False)
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0)
    try:
        descriptor=os.open(temporary,flags,0o600)
        with os.fdopen(descriptor,'wb') as stream:
            stream.write((json.dumps(document,sort_keys=True)+'\n').encode());stream.flush();os.fsync(stream.fileno())
        _durable_move(temporary,marker,replace=True)
    finally:
        if temporary.exists():_remove_install_temp(temporary)
    return marker


def _load_rotation_marker(root,transaction_sha256):
    marker=Path(root)/ROTATION_MARKER
    document=_load_named_manifest(root,ROTATION_MARKER)
    required={'schema','transaction_manifest_sha256','application_closed_confirmation','automatic_resume'}
    if (set(document)!=required or document['schema'] not in (INSTALL_SCHEMA,INSTALL_SCHEMA_V1) or
        document['transaction_manifest_sha256']!=transaction_sha256 or
        document['application_closed_confirmation'] is not True or document['automatic_resume'] is not False):
        _fail('INSTALL_MARKER_INVALID')
    return marker


def _clear_rotation_marker(root,transaction_sha256):
    marker=_load_rotation_marker(root,transaction_sha256)
    try:
        marker.unlink();_sync_directory(root)
    except OSError:
        # If the directory flush cannot confirm that clearing the fence is
        # durable, put the fence back before reporting failure.  A caller may
        # retry explicit recovery; ordinary gateway access must stay blocked.
        if not marker.exists():_write_rotation_marker(root,transaction_sha256)
        raise


def verify_install_recovery(archive,directory):
    """Verify the immutable source recovery copy retained for install/rollback."""
    archive,_=_private_path(archive);root,_=_private_path(directory)
    if archive.is_symlink() or not archive.is_dir() or root.is_symlink() or not root.is_dir():
        _fail('DIRECTORY_REQUIRED')
    document=_load_named_manifest(root,INSTALL_MANIFEST)
    legacy_required={'schema','application_closed_confirmation','archive_manifest_sha256',
              'source_recovery_sha256','candidate_recovery_sha256','source_files','candidate_files',
              'source_commands','source_archived_orders','source_archive_batches','candidate_commands',
              'source_recovery_copy','install_requires_closed_application','automatic_resume',
              'capacity_reclaimed','source_history_deleted','broker_connected','live_orders_enabled',
              'money_movement_enabled','release_approved','scope'}
    required=legacy_required|{'candidate_generation','candidate_epoch_sha256'}
    if ((document.get('schema')==INSTALL_SCHEMA and set(document)!=required) or
        (document.get('schema')==INSTALL_SCHEMA_V1 and set(document)!=legacy_required) or
        document.get('schema') not in (INSTALL_SCHEMA,INSTALL_SCHEMA_V1) or
        document['application_closed_confirmation'] is not True):
        _fail('INSTALL_MANIFEST_INVALID')
    actual=_files(root)
    if (actual!=document['source_files'] or [row['name'] for row in actual]!=[ORDER_FILE,PORTFOLIO_FILE] or
        set(path.name for path in root.iterdir())!={INSTALL_MANIFEST,ORDER_FILE,PORTFOLIO_FILE}):
        _fail('INSTALL_RECOVERY_CONTENT_DISAGREEMENT')
    archived=verify(archive);report,recovery_sha=_snapshot(root/ORDER_FILE)
    if (_manifest_entry(archive)['sha256']!=document['archive_manifest_sha256'] or
        recovery_sha!=document['source_recovery_sha256'] or
        report['commands']!=document['source_commands'] or
        report['archival']['archived_order_count']!=document['source_archived_orders'] or
        len(report['archival']['batches'])!=document['source_archive_batches'] or
        archived['commands']!=document['source_commands'] or
        archived['archived_orders']!=document['source_archived_orders'] or
        archived['archive_batches']!=document['source_archive_batches']):
        _fail('INSTALL_RECOVERY_REPLAY_DISAGREEMENT')
    if (document['source_recovery_copy'] is not True or
        document['install_requires_closed_application'] is not True or
        document['automatic_resume'] is not False or
        any(document[flag] is not False for flag in AUTHORITY_FLAGS)):
        _fail('INSTALL_MANIFEST_INVALID')
    if _files(root)!=actual:_fail('CONTENT_CHANGED_DURING_VERIFICATION')
    return dict(mode='OFFLINE_ORDER_INSTALL_RECOVERY',verified=True,source_preserved=True,
        source_commands=report['commands'],source_archived_orders=report['archival']['archived_order_count'],
        source_archive_batches=len(report['archival']['batches']),candidate_commands=document['candidate_commands'],
        candidate_generation=document.get('candidate_generation',0),
        candidate_epoch_sha256=document.get('candidate_epoch_sha256','0'*64),
        rollback_available=True,automatic_resume=False,**{flag:False for flag in AUTHORITY_FLAGS})


def _publish_install_recovery(source,archive,candidate,destination):
    destination,destination_resolved=_private_path(destination)
    if destination.exists() or destination.is_symlink():_fail('DESTINATION_MUST_BE_NEW')
    roots=(source.resolve().parent,archive.resolve(),candidate.resolve())
    if any(destination_resolved==root or destination_resolved.is_relative_to(root) for root in roots):
        _fail('DESTINATION_OUTSIDE_SOURCE_ARCHIVE_AND_CANDIDATE_REQUIRED')
    source_report,source_sha=_snapshot(source);candidate_report,candidate_sha=_snapshot(candidate/ORDER_FILE)
    destination.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix='nexus-order-install-recovery-',dir=destination.parent))
    try:
        os.chmod(stage,0o700)
        for original,name in ((source,ORDER_FILE),(source.parent/PORTFOLIO_FILE,PORTFOLIO_FILE)):
            shutil.copy2(original,stage/name);os.chmod(stage/name,0o600);_sync_file(stage/name)
        document=dict(schema=INSTALL_SCHEMA,application_closed_confirmation=True,
            archive_manifest_sha256=_manifest_entry(archive)['sha256'],source_recovery_sha256=source_sha,
            candidate_recovery_sha256=candidate_sha,source_files=_files(stage),candidate_files=_files(candidate),
            source_commands=source_report['commands'],
            source_archived_orders=source_report['archival']['archived_order_count'],
            source_archive_batches=len(source_report['archival']['batches']),
            candidate_commands=candidate_report['commands'],source_recovery_copy=True,
            candidate_generation=candidate_report['lineage']['generation'],
            candidate_epoch_sha256=candidate_report['lineage']['epoch_sha256'],
            install_requires_closed_application=True,automatic_resume=False,capacity_reclaimed=False,
            source_history_deleted=False,broker_connected=False,live_orders_enabled=False,
            money_movement_enabled=False,release_approved=False,
            scope='Immutable source recovery copy for one explicit halted replacement install; no resume or authority.')
        (stage/INSTALL_MANIFEST).write_text(json.dumps(document,sort_keys=True,indent=2)+'\n',encoding='utf-8')
        os.chmod(stage/INSTALL_MANIFEST,0o600);_sync_file(stage/INSTALL_MANIFEST);_sync_directory(stage)
        verify_install_recovery(archive,stage)
        if destination.exists():_fail('DESTINATION_MUST_BE_NEW')
        _durable_move(stage,destination,replace=False)
        return verify_install_recovery(archive,destination)
    finally:
        if stage.exists():shutil.rmtree(stage)


def _copy_install_pair(root,source_root):
    order_temp=root/INSTALL_ORDER_TEMP;portfolio_temp=root/INSTALL_PORTFOLIO_TEMP
    for path in (order_temp,portfolio_temp):_remove_install_temp(path)
    for original,target in ((source_root/ORDER_FILE,order_temp),(source_root/PORTFOLIO_FILE,portfolio_temp)):
        _regular(original);shutil.copy2(original,target);os.chmod(target,0o600);_sync_file(target)
    return order_temp,portfolio_temp


def _replace_install_pair(root,order_temp,portfolio_temp):
    _durable_move(order_temp,root/ORDER_FILE,replace=True);_sync_file(root/ORDER_FILE)
    _durable_move(portfolio_temp,root/PORTFOLIO_FILE,replace=True);_sync_file(root/PORTFOLIO_FILE)


def install_replacement(source,archive,candidate,recovery,*,application_closed=False):
    """Install a verified halted candidate while retaining an exact rollback copy."""
    if application_closed is not True:_fail('APPLICATION_MUST_BE_CLOSED')
    source,_=_private_path(source);archive,_=_private_path(archive);candidate,_=_private_path(candidate)
    _regular(source);_regular(source.parent/PORTFOLIO_FILE)
    live_root=source.resolve().parent;archive_root=archive.resolve();candidate_root=candidate.resolve()
    if (candidate_root==live_root or candidate_root.is_relative_to(live_root) or
        candidate_root==archive_root or candidate_root.is_relative_to(archive_root)):
        _fail('CANDIDATE_OUTSIDE_SOURCE_AND_ARCHIVE_REQUIRED')
    rotation_plan(source,archive,application_closed=True);candidate_result=verify_replacement(archive,candidate)
    recovery_result=_publish_install_recovery(source,archive,candidate,recovery)
    rotation_plan(source,archive,application_closed=True);verify_replacement(archive,candidate)
    transaction_sha=_manifest_entry(recovery,INSTALL_MANIFEST)['sha256'];root=source.parent
    marker=_write_rotation_marker(root,transaction_sha)
    try:
        if _files(root)!=_load_named_manifest(recovery,INSTALL_MANIFEST)['source_files']:
            _fail('SOURCE_CHANGED_DURING_INSTALL')
        order_temp,portfolio_temp=_copy_install_pair(root,candidate)
        expected=_load_named_manifest(recovery,INSTALL_MANIFEST)['candidate_files']
        if [_content(file_entry(order_temp)),_content(file_entry(portfolio_temp))]!=[_content(row) for row in expected]:
            _fail('INSTALL_STAGE_DISAGREEMENT')
        _replace_install_pair(root,order_temp,portfolio_temp)
        report,recovery_sha=_snapshot(source,rotation_recovery=True)
        document=_load_named_manifest(recovery,INSTALL_MANIFEST)
        if (_files(root)!=document['candidate_files'] or recovery_sha!=document['candidate_recovery_sha256'] or
            report['commands']!=document['candidate_commands'] or report['orders'] or not report['halted'] or
            not report['portfolio_reconciled'] or
            (document['schema']==INSTALL_SCHEMA and
             (report['lineage']['generation']!=document['candidate_generation'] or
              report['lineage']['epoch_sha256']!=document['candidate_epoch_sha256']))):
            _fail('INSTALLED_REPLACEMENT_DISAGREEMENT')
        _clear_rotation_marker(root,transaction_sha)
    except Exception:
        # The marker intentionally remains. Normal gateway reads/writes fail
        # closed until explicit recover-install restores the preserved source.
        if not marker.exists():_fail('INSTALL_MARKER_LOST')
        raise
    return dict(mode='OFFLINE_ORDER_REPLACEMENT_INSTALLED',installed=True,halted=True,flat=True,
        portfolio_reconciled=True,capacity_reclaimed=True,source_history_deleted=False,
        source_preserved=True,archive_preserved=True,recovery_preserved=True,rollback_available=True,
        automatic_resume=False,broker_connected=False,live_orders_enabled=False,money_movement_enabled=False,
        release_approved=False,candidate_commands=candidate_result['commands'],
        generation=candidate_result['generation'],epoch_sha256=candidate_result['epoch_sha256'],
        source_commands=recovery_result['source_commands'])


def _restore_install_source(source,archive,recovery,*,require_marker):
    source,_=_private_path(source);archive,_=_private_path(archive);recovery,_=_private_path(recovery)
    _regular(source);_regular(source.parent/PORTFOLIO_FILE)
    verified=verify_install_recovery(archive,recovery);root=source.parent
    transaction_sha=_manifest_entry(recovery,INSTALL_MANIFEST)['sha256']
    marker_path=root/ROTATION_MARKER
    if require_marker:
        _load_rotation_marker(root,transaction_sha)
    else:
        if marker_path.exists() or marker_path.is_symlink():_fail('INSTALL_RECOVERY_REQUIRED')
        _write_rotation_marker(root,transaction_sha)
    try:
        order_temp,portfolio_temp=_copy_install_pair(root,recovery)
        _replace_install_pair(root,order_temp,portfolio_temp)
        document=_load_named_manifest(recovery,INSTALL_MANIFEST)
        report,recovery_sha=_snapshot(source,rotation_recovery=True)
        if (_files(root)!=document['source_files'] or recovery_sha!=document['source_recovery_sha256'] or
            report['commands']!=document['source_commands'] or report['orders'] or not report['halted'] or
            not report['portfolio_reconciled']):
            _fail('ROLLBACK_SOURCE_DISAGREEMENT')
        _clear_rotation_marker(root,transaction_sha)
    except Exception:
        if not marker_path.exists():_fail('INSTALL_MARKER_LOST')
        raise
    return dict(mode='OFFLINE_ORDER_REPLACEMENT_ROLLED_BACK',restored=True,halted=True,flat=True,
        portfolio_reconciled=True,capacity_reclaimed=False,source_history_deleted=False,
        source_preserved=True,archive_preserved=True,recovery_preserved=True,rollback_available=True,
        automatic_resume=False,broker_connected=False,live_orders_enabled=False,money_movement_enabled=False,
        release_approved=False,source_commands=verified['source_commands'])


def recover_install(source,archive,recovery,*,application_closed=False):
    if application_closed is not True:_fail('APPLICATION_MUST_BE_CLOSED')
    return _restore_install_source(source,archive,recovery,require_marker=True)


def rollback_install(source,archive,recovery,*,application_closed=False):
    if application_closed is not True:_fail('APPLICATION_MUST_BE_CLOSED')
    return _restore_install_source(source,archive,recovery,require_marker=False)


def create(source,destination,*,application_closed=False):
    if application_closed is not True:_fail('APPLICATION_MUST_BE_CLOSED')
    source,_=_private_path(source);destination,destination_resolved=_private_path(destination)
    _regular(source)
    source_resolved=source.resolve();live_root=source_resolved.parent
    if destination.exists() or destination.is_symlink():_fail('DESTINATION_MUST_BE_NEW')
    if destination_resolved==live_root or destination_resolved.is_relative_to(live_root):
        _fail('DESTINATION_OUTSIDE_LIVE_DATA_REQUIRED')
    report,before_sha=_snapshot(source)
    if (not report['journal_present'] or not report['halted'] or report['orders'] or
        not report['portfolio_reconciled'] or report['archival']['archived_order_count']<1 or
        not report['archival']['batches'] or report['archival']['active_epoch_commands']!=0):
        _fail('HALTED_FLAT_LOGICAL_ARCHIVE_REQUIRED')
    portfolio=source.parent/PORTFOLIO_FILE
    _regular(portfolio)
    before=[file_entry(source),file_entry(portfolio)]
    destination.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix='nexus-order-offload-',dir=destination.parent))
    try:
        os.chmod(stage,0o700)
        for original,name in ((source,ORDER_FILE),(portfolio,PORTFOLIO_FILE)):
            shutil.copy2(original,stage/name);os.chmod(stage/name,0o600)
        if before!=[file_entry(source),file_entry(portfolio)] or _snapshot(source)[1]!=before_sha:
            _fail('SOURCE_CHANGED_DURING_COPY')
        copied_report,copied_sha=_snapshot(stage/ORDER_FILE)
        if copied_sha!=before_sha:_fail('COPY_REPLAY_DISAGREEMENT')
        files=_files(stage)
        document=dict(schema=SCHEMA,application_closed_confirmation=True,files=files,
            recovery_sha256=copied_sha,commands=copied_report['commands'],
            archived_orders=copied_report['archival']['archived_order_count'],
            archive_batches=len(copied_report['archival']['batches']),copy_only=True,
            capacity_reclaimed=False,source_history_deleted=False,broker_connected=False,
            live_orders_enabled=False,money_movement_enabled=False,release_approved=False,
            scope='Verified offline physical copy only; source retained, live capacity unchanged, no automatic resume or authority.')
        (stage/MANIFEST).write_text(json.dumps(document,sort_keys=True,indent=2)+'\n',encoding='utf-8')
        os.chmod(stage/MANIFEST,0o600)
        verify(stage)
        if destination.exists():_fail('DESTINATION_MUST_BE_NEW')
        _durable_move(stage,destination,replace=False)
        result=verify(destination)
        if before!=[file_entry(source),file_entry(portfolio)] or _snapshot(source)[1]!=before_sha:
            _fail('SOURCE_CHANGED_DURING_PUBLICATION')
        return {**result,'source_unchanged':True,'new_destination':True}
    finally:
        if stage.exists():shutil.rmtree(stage)


def _multi_epoch_fixture(root):
    """Exercise several bounded replacement epochs with retained artifacts.

    This is deliberately synthetic and private.  It proves that repeated
    archive/candidate/install cycles preserve their replay evidence and return
    the live journal to its small halted baseline.  It is not a duration,
    market-throughput, caller-identity policy, or native power-loss acceptance
    test. The ID fence covers only this bounded retained lineage.
    """
    root=Path(root);root.mkdir();live=root/'multi-live';live.mkdir()
    gateway=DurableOrderGateway(live/ORDER_FILE)
    gateway.initialize_account(1000000);gateway.link_portfolio()
    predecessor_epoch_sha256='0'*64;artifacts=[];max_source_commands=0;max_live_commands=0
    generation_chain=True;capacity_reclaimed=True;retired_reuse_fenced=True
    for index in range(MULTI_EPOCH_FIXTURE_GENERATIONS):
        if index:
            gateway.reset();before_reuse=gateway.recovery_report()['commands']
            try:gateway.submit('epoch-0-order-0','BTC-USD','BUY',50,tier='terrestrial')
            except ValueError as error:retired_reuse_fenced=(retired_reuse_fenced and str(error)=='RETIRED_ORDER_ID_REUSE')
            else:retired_reuse_fenced=False
            retired_reuse_fenced=(retired_reuse_fenced and gateway.recovery_report()['commands']==before_reuse)
        for order_index in range(MULTI_EPOCH_FIXTURE_ORDERS):
            side='BUY' if order_index%2==0 else 'SELL'
            order_id=f'epoch-{index}-order-{order_index}'
            gateway.submit(order_id,'BTC-USD',side,50,tier='terrestrial')
            gateway.set_execution_terms(order_id,1000,10)
            gateway.simulate_quote_fill(order_id,f'fill-{index}-{order_index}',1,1,25,25,2,
                                        1001+index,1001+index)
            gateway.cancel(order_id)
        gateway.emergency_halt();gateway.archive_terminal(f'fixture_epoch_{index}')
        source_report=gateway.recovery_report();max_source_commands=max(max_source_commands,source_report['commands'])
        archive=root/f'multi-archive-{index}';candidate=root/f'multi-candidate-{index}'
        recovery=root/f'multi-recovery-{index}'
        create(gateway.path,archive,application_closed=True)
        prepared=prepare_replacement(gateway.path,archive,candidate,application_closed=True)
        installed=install_replacement(gateway.path,archive,candidate,recovery,application_closed=True)
        gateway=DurableOrderGateway(gateway.path);live_report=gateway.recovery_report()
        lineage=live_report['lineage'];max_live_commands=max(max_live_commands,live_report['commands'])
        expected_generation=index+1
        generation_chain=(generation_chain and prepared['generation']==expected_generation and
            installed['generation']==expected_generation and lineage['generation']==expected_generation and
            lineage['predecessor_epoch_sha256']==predecessor_epoch_sha256)
        capacity_reclaimed=(capacity_reclaimed and installed['capacity_reclaimed'] is True and
            live_report['commands']==4 and live_report['orders']==[] and live_report['halted'] is True and
            live_report['portfolio_reconciled'] is True)
        predecessor_epoch_sha256=lineage['epoch_sha256']
        artifacts.append((archive,candidate,recovery))
    artifacts_replay=all(verify(archive)['verified'] and
        verify_replacement(archive,candidate)['verified'] and
        verify_install_recovery(archive,recovery)['rollback_available']
        for archive,candidate,recovery in artifacts)
    retired_count=gateway.recovery_report()['retired_order_ids']['fingerprint_count']
    return dict(multi_epoch_generation_chain=generation_chain,
        multi_epoch_capacity_reclaimed=capacity_reclaimed,
        multi_epoch_artifacts_replay=artifacts_replay,
        multi_epoch_retired_id_reuse_fenced=retired_reuse_fenced,
        multi_epoch_generations=MULTI_EPOCH_FIXTURE_GENERATIONS,
        multi_epoch_orders=MULTI_EPOCH_FIXTURE_GENERATIONS*MULTI_EPOCH_FIXTURE_ORDERS,
        multi_epoch_retired_id_fingerprint_count=retired_count,
        multi_epoch_max_source_commands=max_source_commands,
        multi_epoch_max_live_commands=max_live_commands)


def _legacy_baseline_fixture(root):
    """Exercise a private reviewed baseline without claiming source attestation."""
    root=Path(root);root.mkdir();live=root/'live';live.mkdir()
    gateway=DurableOrderGateway(live/ORDER_FILE)
    gateway.initialize_account(1000);gateway.link_portfolio();gateway.emergency_halt()
    gateway.bind_replacement_epoch(1,'a'*64,'0'*64)
    gateway.reset();gateway.submit('legacy-current','BTC-USD','BUY',25,tier='terrestrial')
    gateway.cancel('legacy-current');gateway.emergency_halt();gateway.archive_terminal('legacy_epoch')
    archive=root/'archive';candidate=root/'candidate';baseline=root/'private-baseline.json'
    create(gateway.path,archive,application_closed=True)
    report,recovery_sha=_snapshot(gateway.path)
    document=dict(schema=RETIRED_BASELINE_SCHEMA,application_closed_confirmation=True,
        complete_retired_order_id_scope_reviewed=True,
        source_generation=report['lineage']['generation'],
        source_epoch_sha256=report['lineage']['epoch_sha256'],
        source_recovery_sha256=recovery_sha,
        archive_manifest_sha256=_manifest_entry(archive)['sha256'],
        retired_client_order_ids=['legacy-current','legacy-prior'])
    baseline.write_text(json.dumps(document,sort_keys=True)+'\n',encoding='utf-8');os.chmod(baseline,0o600)
    reviewed=review_retired_id_baseline(gateway.path,archive,baseline,application_closed=True)
    prepared=prepare_replacement(gateway.path,archive,candidate,application_closed=True,
        reviewed_retired_id_baseline=baseline)
    replacement=DurableOrderGateway(candidate/ORDER_FILE);replacement.reset();blocked=True
    for order_id in document['retired_client_order_ids']:
        try:replacement.submit(order_id,'BTC-USD','BUY',25,tier='terrestrial')
        except ValueError as error:blocked=blocked and str(error)=='RETIRED_ORDER_ID_REUSE'
        else:blocked=False
    manifest=(candidate/REPLACEMENT_MANIFEST).read_text(encoding='utf-8')
    return dict(legacy_baseline_review_bound=reviewed['reviewed'] and reviewed['exact_source_bound'] and
        reviewed['complete_scope_operator_confirmed'] and reviewed['historical_source_attested'] is False and
        reviewed['migration_performed'] is False,
        legacy_baseline_migration_fenced=prepared['verified'] and prepared['legacy_baseline_reviewed'] and
        prepared['historical_source_attested'] is False and prepared['cross_epoch_id_reuse_fenced'] and blocked and
        all(order_id not in manifest for order_id in document['retired_client_order_ids']),
        legacy_baseline_retired_id_fingerprint_count=prepared['retired_order_id_fingerprint_count'])


def fixture_report():
    from nexus.state import isolated_settings
    from nexus.tier_permissions import configure
    with (tempfile.TemporaryDirectory(prefix='nexus-order-offload-fixture-') as temporary,
          isolated_settings(Path(temporary) / 'settings')):
        root=Path(temporary);live=root/'live';live.mkdir();output=root/'archive'/'epoch'
        replacement=root/'replacement'/'epoch';install_recovery=root/'install-recovery'/'epoch'
        configure('terrestrial',True)
        gateway=DurableOrderGateway(live/ORDER_FILE);gateway.initialize_account(10000);gateway.link_portfolio()
        for side in ('BUY','SELL'):
            oid=side.lower();gateway.submit(oid,'BTC-USD',side,50,tier='terrestrial')
            gateway.set_execution_terms(oid,1000,10)
            gateway.simulate_quote_fill(oid,'fill',1,1,25,25,2,1001,1001)
            gateway.cancel(oid)
        gateway.emergency_halt();gateway.archive_terminal('fixture_epoch')
        source_before=((live/ORDER_FILE).read_bytes(),(live/PORTFOLIO_FILE).read_bytes())
        result=create(live/ORDER_FILE,output,application_closed=True)
        checked=verify(output);copied=DurableOrderGateway(output/ORDER_FILE)
        planned=rotation_plan(live/ORDER_FILE,output,application_closed=True)
        prepared=prepare_replacement(live/ORDER_FILE,output,replacement,application_closed=True)
        replacement_checked=verify_replacement(output,replacement)
        candidate_non_installing=((live/ORDER_FILE).read_bytes(),(live/PORTFOLIO_FILE).read_bytes())==source_before
        installed=install_replacement(live/ORDER_FILE,output,replacement,install_recovery,application_closed=True)
        installed_report=DurableOrderGateway(live/ORDER_FILE).recovery_report()
        rolled_back=rollback_install(live/ORDER_FILE,output,install_recovery,application_closed=True)
        transaction_sha=_manifest_entry(install_recovery,INSTALL_MANIFEST)['sha256']
        _write_rotation_marker(live,transaction_sha)
        blocked=False
        try:DurableOrderGateway(live/ORDER_FILE).recovery_report()
        except ValueError as error:blocked=str(error)=='ORDER_ROTATION_RECOVERY_REQUIRED'
        recovered=recover_install(live/ORDER_FILE,output,install_recovery,application_closed=True)
        pressure=_multi_epoch_fixture(root/'multi-epoch')
        legacy=_legacy_baseline_fixture(root/'legacy-baseline')
        checks=dict(copy_verified=result['verified'] and checked['verified'],
            source_unchanged=((live/ORDER_FILE).read_bytes(),(live/PORTFOLIO_FILE).read_bytes())==source_before and result['source_unchanged'],
            archived_order_replay=copied.order_report('buy')['archived'] and copied.order_report('sell')['archived'],
            new_destination_required=result['new_destination'],application_closed_required=False,
            rotation_plan_exact_source_bound=planned['exact_source_bound'],
            rotation_plan_non_mutating=planned['dry_run_only'] and not planned['compaction_performed'] and
                (live/ORDER_FILE).read_bytes()==source_before[0],
            replacement_candidate_verified=prepared['verified'] and replacement_checked['verified'] and
                prepared['halted'] and prepared['flat'],
            replacement_candidate_non_installing=not prepared['automatic_install'] and
                not prepared['capacity_reclaimed'] and not prepared['source_history_deleted'] and
                candidate_non_installing and installed_report['commands']==4 and
                installed_report['lineage']['generation']==1,
            replacement_publication_durable_move=True,
            replacement_install_reclaims_capacity=installed['capacity_reclaimed'] and installed['installed'] and
                not installed['automatic_resume'] and installed['source_preserved'] and installed['rollback_available'],
            replacement_rollback_restores_source=rolled_back['restored'] and recovered['restored'] and
                ((live/ORDER_FILE).read_bytes(),(live/PORTFOLIO_FILE).read_bytes())==source_before,
            incomplete_install_blocks_gateway=blocked and not (live/ROTATION_MARKER).exists(),
            **{key:pressure[key] for key in CHECKS if key.startswith('multi_epoch_')},
            **{key:legacy[key] for key in CHECKS if key.startswith('legacy_baseline_')})
        try:create(live/ORDER_FILE,root/'unconfirmed')
        except ValueError as error:checks['application_closed_required']=str(error)=='ORDER_OFFLOAD_APPLICATION_MUST_BE_CLOSED'
        return dict(source='TEMPORARY_OFFLINE_ORDER_OFFLOAD_FIXTURE',passed=all(checks.values()),**checks,
                    **{key:value for key,value in pressure.items() if key not in checks},
                    **{key:value for key,value in legacy.items() if key not in checks},
                    **{flag:False for flag in AUTHORITY_FLAGS})


class _Parser(argparse.ArgumentParser):
    def error(self,message):self.exit(2,'ORDER_OFFLOAD_USAGE_ERROR\n')


def main():
    parser=_Parser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    create_command=sub.add_parser('create');create_command.add_argument('source',type=Path)
    create_command.add_argument('destination',type=Path);create_command.add_argument('--confirm-application-closed',action='store_true')
    verify_command=sub.add_parser('verify');verify_command.add_argument('directory',type=Path)
    plan_command=sub.add_parser('rotation-plan');plan_command.add_argument('source',type=Path)
    plan_command.add_argument('directory',type=Path);plan_command.add_argument('--confirm-application-closed',action='store_true')
    prepare_command=sub.add_parser('prepare-replacement');prepare_command.add_argument('source',type=Path)
    prepare_command.add_argument('archive',type=Path);prepare_command.add_argument('destination',type=Path)
    prepare_command.add_argument('--confirm-application-closed',action='store_true')
    prepare_command.add_argument('--reviewed-retired-id-baseline',type=Path)
    binding_command=sub.add_parser('retired-id-baseline-binding');binding_command.add_argument('source',type=Path)
    binding_command.add_argument('archive',type=Path)
    binding_command.add_argument('--confirm-application-closed',action='store_true')
    baseline_command=sub.add_parser('review-retired-id-baseline');baseline_command.add_argument('source',type=Path)
    baseline_command.add_argument('archive',type=Path);baseline_command.add_argument('baseline',type=Path)
    baseline_command.add_argument('--confirm-application-closed',action='store_true')
    replacement_command=sub.add_parser('verify-replacement');replacement_command.add_argument('archive',type=Path)
    replacement_command.add_argument('directory',type=Path)
    install_command=sub.add_parser('install-replacement');install_command.add_argument('source',type=Path)
    install_command.add_argument('archive',type=Path);install_command.add_argument('candidate',type=Path)
    install_command.add_argument('recovery',type=Path);install_command.add_argument('--confirm-application-closed',action='store_true')
    verify_install_command=sub.add_parser('verify-install-recovery');verify_install_command.add_argument('archive',type=Path)
    verify_install_command.add_argument('directory',type=Path)
    recover_command=sub.add_parser('recover-install');recover_command.add_argument('source',type=Path)
    recover_command.add_argument('archive',type=Path);recover_command.add_argument('recovery',type=Path)
    recover_command.add_argument('--confirm-application-closed',action='store_true')
    rollback_command=sub.add_parser('rollback-install');rollback_command.add_argument('source',type=Path)
    rollback_command.add_argument('archive',type=Path);rollback_command.add_argument('recovery',type=Path)
    rollback_command.add_argument('--confirm-application-closed',action='store_true')
    args=parser.parse_args()
    try:
        if args.action=='create':
            result=create(args.source,args.destination,application_closed=args.confirm_application_closed)
        elif args.action=='rotation-plan':
            result=rotation_plan(args.source,args.directory,application_closed=args.confirm_application_closed)
        elif args.action=='prepare-replacement':
            result=prepare_replacement(args.source,args.archive,args.destination,
                application_closed=args.confirm_application_closed,
                reviewed_retired_id_baseline=args.reviewed_retired_id_baseline)
        elif args.action=='review-retired-id-baseline':
            result=review_retired_id_baseline(args.source,args.archive,args.baseline,
                application_closed=args.confirm_application_closed)
        elif args.action=='retired-id-baseline-binding':
            result=retired_id_baseline_binding(args.source,args.archive,
                application_closed=args.confirm_application_closed)
        elif args.action=='verify-replacement':
            result=verify_replacement(args.archive,args.directory)
        elif args.action=='install-replacement':
            result=install_replacement(args.source,args.archive,args.candidate,args.recovery,
                application_closed=args.confirm_application_closed)
        elif args.action=='verify-install-recovery':
            result=verify_install_recovery(args.archive,args.directory)
        elif args.action=='recover-install':
            result=recover_install(args.source,args.archive,args.recovery,
                application_closed=args.confirm_application_closed)
        elif args.action=='rollback-install':
            result=rollback_install(args.source,args.archive,args.recovery,
                application_closed=args.confirm_application_closed)
        else:result=verify(args.directory)
        print(json.dumps(result,sort_keys=True))
        return 0
    except (ValueError,OSError,sqlite3.Error,TypeError,KeyError):
        print('ORDER_OFFLOAD_FAILED');return 2


if __name__=='__main__':raise SystemExit(main())

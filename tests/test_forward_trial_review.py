"""Disposable real SQLite chains; declared public labels are never attestation."""
from contextlib import closing,contextmanager
from decimal import localcontext
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest
from nexus import (forward_trial_review as trial, forward_evidence as evidence,
    forward_event_evidence as events, forward_trial_reconciliation as reconciliation)
from nexus.forward_reconciliation_review import (modeled_execution_set_sha256,
    reconciliation_sha256,review_receipt)
from nexus import forward_sessions
from nexus.paper_policy import admit
from nexus.paper_forward import PaperForwardRunner

START=1767225600  # 2026-01-01 UTC
AFTER='2026-01-01T00:00:00Z'


def until(seconds):
    from datetime import datetime,timezone
    return datetime.fromtimestamp(START+seconds,timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def database(tmp_path,monkeypatch,sessions,*,admissions=False):
    monkeypatch.setenv('NEXUS_PORTABLE_DATA',str(tmp_path));runner=PaperForwardRunner();policy=admit('btc_momentum_experiment_v1')
    with closing(runner._db()) as db,db:
        for index,(points,source,state) in enumerate(sessions):
            sid=f'{index+1:016x}';previous=evidence.GENESIS;rows=[]
            if admissions:evidence.initialize_exchange_admissions(db,sid)
            for cycle,point in enumerate(points,1):
                offset,eligible=point[:2];error_type=point[2] if len(point)>2 else None
                if len(point)>3:cycle=point[3]
                quote=dict(provider='coinbase_exchange_public',product='BTC-USD',
                    bid='100',ask='100.1',last='100',received_at=START+offset,
                    exchange_time=until(offset),read_only=True,orders_allowed=False)
                marker=(evidence.append_exchange_admission(db,sid,cycle,
                    START+offset,quote,source,policy['policy_sha256'],START+offset)
                    if admissions else None)
                data=dict(session=sid,cycle=cycle,evaluated_at=START+offset,
                    quote=quote,quote_eligible=eligible,source_mode=source,
                    policy_sha256=policy['policy_sha256'],error_type=error_type)
                if marker is not None:data['exchange_admission_sha256']=marker
                payload=evidence.canonical(data)
                digest=evidence.digest(previous,payload);rows.append((sid,cycle,payload,previous,digest));previous=digest
            first=START+points[0][0] if points else START;last=START+points[-1][0] if points else START
            decision='STOP' if state=='STOPPED' else 'PAUSED' if state=='PAUSED' else 'HOLD'
            reason='MANUAL_STOP' if state=='STOPPED' else 'TEST_'+state
            terminal=dict(at=last,decision=decision,reason=reason,session=sid,cycle=rows[-1][1] if rows else 0,
                quote_evidence_sha256=previous if rows else None,policy_id=policy['id'],
                policy_sha256=policy['policy_sha256'],product=policy['product'],
                tier='terrestrial',simulation_only=True,clock_sample_valid=True)
            records=[dict(at=first,decision='START',reason='EXPERIMENTAL_MOMENTUM_PAPER_POLICY',
                session=sid,cycle=0,quote_evidence_sha256=None,policy_id=policy['id'],
                policy_sha256=policy['policy_sha256'],product=policy['product'],tier='terrestrial',
                simulation_only=True,clock_sample_valid=True)]
            for point,(_,cycle,_,_,quote_digest) in zip(points,rows):
                records.append(dict(at=START+point[0],decision='HOLD',reason='TEST_OUTCOME',
                    session=sid,cycle=cycle,quote_evidence_sha256=quote_digest,policy_id=policy['id'],
                    policy_sha256=policy['policy_sha256'],product=policy['product'],tier='terrestrial',
                    simulation_only=True,clock_sample_valid=True))
            records.append(terminal)
            counts={}
            for record in records:counts[record['decision']]=counts.get(record['decision'],0)+1
            db.execute('INSERT INTO sessions VALUES (?,?,?,?,?,?,?)',(sid,first,last,state,evidence.canonical(policy),
                evidence.canonical(counts),evidence.canonical(terminal)))
            db.executemany('INSERT INTO forward_quotes VALUES (?,?,?,?,?)',rows)
            if rows:db.execute('INSERT INTO forward_quote_heads VALUES (?,?,?)',(sid,len(rows),previous))
            for record in records:events.append(db,record)
    return tmp_path/'paper_forward.sqlite3'


def run(path,seconds=60):return trial.review(path,after=AFTER,until=until(seconds))


def rewrite(path, change, *, policy_change=None):
    """Self-consistent local rewriting is not source attestation."""
    with closing(sqlite3.connect(path)) as db,db:
        rows=db.execute('SELECT session,cycle,payload FROM forward_quotes ORDER BY session,cycle').fetchall()
        policy=None
        if policy_change is not None:
            policy=json.loads(db.execute('SELECT policy_json FROM sessions').fetchone()[0])
            policy.update(policy_change);policy.pop('policy_sha256')
            import hashlib
            policy['policy_sha256']=hashlib.sha256(evidence.canonical(policy).encode()).hexdigest()
            db.execute('UPDATE sessions SET policy_json=?',(evidence.canonical(policy),))
        previous={};counts={}
        for sid,cycle,raw in rows:
            point=json.loads(raw)
            if cycle==2:change(point)
            if policy is not None:point['policy_sha256']=policy['policy_sha256']
            payload=evidence.canonical(point);parent=previous.get(sid,evidence.GENESIS)
            digest=evidence.digest(parent,payload)
            db.execute('UPDATE forward_quotes SET payload=?,previous=?,digest=? WHERE session=? AND cycle=?',
                (payload,parent,digest,sid,cycle))
            previous[sid]=digest;counts[sid]=counts.get(sid,0)+1
        for sid,head in previous.items():
            db.execute('UPDATE forward_quote_heads SET observations=?,head=? WHERE session=?',(counts[sid],head,sid))
            last=json.loads(db.execute('SELECT last_json FROM sessions WHERE id=?',(sid,)).fetchone()[0])
            last.update(cycle=counts[sid],quote_evidence_sha256=head)
            if policy is not None:
                last.update(policy_id=policy['id'],policy_sha256=policy['policy_sha256'],product=policy['product'])
            db.execute('UPDATE sessions SET last_json=? WHERE id=?',(evidence.canonical(last),sid))


def rewrite_interior_event_identity(path,field,value):
    """Rewrite one interior record and rebuild its complete event chain."""
    with closing(sqlite3.connect(path)) as db,db:
        rows=db.execute('SELECT session,sequence,payload FROM forward_events '
            'ORDER BY session,sequence').fetchall()
        previous={};counts={};changed=False
        for sid,sequence,raw in rows:
            data=json.loads(raw)
            if not changed and data['record']['decision']=='HOLD':
                data['record'][field]=value;changed=True
            payload=events.canonical(data);parent=previous.get(sid,events.GENESIS)
            digest=events.digest(parent,payload)
            db.execute('UPDATE forward_events SET payload=?,previous=?,digest=? '
                'WHERE session=? AND sequence=?',(payload,parent,digest,sid,sequence))
            previous[sid]=digest;counts[sid]=counts.get(sid,0)+1
        assert changed
        for sid,head in previous.items():
            db.execute('UPDATE forward_event_heads SET events=?,head=? WHERE session=?',
                (counts[sid],head,sid))


def rewrite_interior_event_lifecycle(path,changes):
    """Coherently rewrite one interior outcome and its session counters."""
    with closing(sqlite3.connect(path)) as db,db:
        rows=db.execute('SELECT session,sequence,payload FROM forward_events '
            'ORDER BY session,sequence').fetchall()
        previous={};counts={};event_counts={};changed=False
        for sid,sequence,raw in rows:
            data=json.loads(raw);record=data['record']
            if not changed and record['decision']=='HOLD':
                record.update(changes);changed=True
            kind=events.classify(record);data['kind']=kind
            payload=events.canonical(data);parent=previous.get(sid,events.GENESIS)
            digest=events.digest(parent,payload)
            db.execute('UPDATE forward_events SET kind=?,payload=?,previous=?,digest=? '
                'WHERE session=? AND sequence=?',
                (kind,payload,parent,digest,sid,sequence))
            previous[sid]=digest;counts[sid]=counts.get(sid,0)+1
            decisions=event_counts.setdefault(sid,{})
            decisions[record['decision']]=decisions.get(record['decision'],0)+1
        assert changed
        for sid,head in previous.items():
            db.execute('UPDATE forward_event_heads SET events=?,head=? WHERE session=?',
                (counts[sid],head,sid))
            db.execute('UPDATE sessions SET counts_json=? WHERE id=?',
                (evidence.canonical(event_counts[sid]),sid))
            assert events.review(db,sid)['integrity_ok']


def reprice_sessions(path,prices):
    with closing(sqlite3.connect(path)) as db,db:
        for sid,price in prices.items():
            previous=evidence.GENESIS;count=0
            rows=db.execute('SELECT cycle,payload FROM forward_quotes WHERE session=? ORDER BY cycle',(sid,)).fetchall()
            for cycle,raw in rows:
                point=json.loads(raw)
                if type(price) is tuple:
                    bid,ask,last=price
                else:
                    bid=ask=last=price
                point['quote'].update(bid=str(bid),ask=str(ask),last=str(last))
                payload=evidence.canonical(point);digest=evidence.digest(previous,payload)
                db.execute('UPDATE forward_quotes SET payload=?,previous=?,digest=? WHERE session=? AND cycle=?',
                    (payload,previous,digest,sid,cycle));previous=digest;count+=1
            db.execute('UPDATE forward_quote_heads SET observations=?,head=? WHERE session=?',(count,previous,sid))
            last=json.loads(db.execute('SELECT last_json FROM sessions WHERE id=?',(sid,)).fetchone()[0])
            last.update(cycle=count,quote_evidence_sha256=previous)
            db.execute('UPDATE sessions SET last_json=? WHERE id=?',(evidence.canonical(last),sid))


def repeat_exchange_pairs(path):
    """Keep local samples fresh while repeating every prior exchange tick."""
    with closing(sqlite3.connect(path)) as db,db:
        sessions=[row[0] for row in db.execute(
            'SELECT id FROM sessions ORDER BY id').fetchall()]
        for sid in sessions:
            previous=evidence.GENESIS;count=0;prior_exchange=None
            rows=db.execute('SELECT cycle,payload FROM forward_quotes '
                'WHERE session=? ORDER BY cycle',(sid,)).fetchall()
            for cycle,raw in rows:
                point=json.loads(raw)
                current=point['quote']['exchange_time']
                if cycle%2==0:
                    point['quote']['exchange_time']=prior_exchange
                else:
                    prior_exchange=current
                payload=evidence.canonical(point);digest=evidence.digest(
                    previous,payload)
                db.execute('UPDATE forward_quotes SET payload=?,previous=?,digest=? '
                    'WHERE session=? AND cycle=?',
                    (payload,previous,digest,sid,cycle))
                previous=digest;count+=1
            db.execute('UPDATE forward_quote_heads SET observations=?,head=? '
                'WHERE session=?',(count,previous,sid))
            last=json.loads(db.execute('SELECT last_json FROM sessions '
                'WHERE id=?',(sid,)).fetchone()[0])
            last.update(cycle=count,quote_evidence_sha256=previous)
            db.execute('UPDATE sessions SET last_json=? WHERE id=?',
                (evidence.canonical(last),sid))


def rewrite_first_outcome_decision(path, decision, *, include_fill_digest=True,
                                   outcome_number=1):
    """Rewrite one local outcome coherently; this still is not reconciliation."""
    with closing(sqlite3.connect(path)) as db,db:
        rows=db.execute('SELECT session,sequence,payload FROM forward_events '
            'ORDER BY session,sequence').fetchall()
        previous={};counts={};changed=False;outcomes=0
        for sid,sequence,raw in rows:
            data=json.loads(raw);record=data['record']
            if data['kind']=='OUTCOME':outcomes+=1
            if not changed and outcomes==outcome_number:
                record.update(decision=decision,reason='TEST_MODELED_EXECUTION',
                    order_id='fixture-unreconciled-order',
                    liquidity='ASSUMED_QUANTITY_NO_DEPTH',strategy_validated=False)
                if include_fill_digest:record['modeled_fill_sha256']='a'*64
                else:record.pop('modeled_fill_sha256',None)
                changed=True
            payload=events.canonical(data)
            parent=previous.get(sid,events.GENESIS)
            digest=events.digest(parent,payload)
            db.execute('UPDATE forward_events SET payload=?,previous=?,digest=? '
                'WHERE session=? AND sequence=?',
                (payload,parent,digest,sid,sequence))
            previous[sid]=digest
            session_counts=counts.setdefault(sid,{})
            session_counts[record['decision']]=session_counts.get(record['decision'],0)+1
        assert changed
        for sid,head in previous.items():
            db.execute('UPDATE forward_event_heads SET events=?,head=? WHERE session=?',
                (sum(counts[sid].values()),head,sid))
            db.execute('UPDATE sessions SET counts_json=? WHERE id=?',
                (evidence.canonical(counts[sid]),sid))


def insert_unquoted_modeled_execution(path, decision):
    """Insert a self-consistent pre-terminal chain row with no quote binding."""
    with closing(sqlite3.connect(path)) as db,db:
        sid=db.execute('SELECT id FROM sessions').fetchone()[0]
        raw_rows=db.execute('SELECT payload FROM forward_events WHERE session=? '
            'ORDER BY sequence',(sid,)).fetchall()
        records=[json.loads(raw)['record'] for raw, in raw_rows]
        modeled=dict(records[1],quote_evidence_sha256=None,decision=decision,
            reason='TEST_UNQUOTED_MODELED_EXECUTION',
            order_id='fixture-unquoted-order',liquidity='ASSUMED_QUANTITY_NO_DEPTH',
            strategy_validated=False,modeled_fill_sha256='b'*64)
        records.insert(2,modeled)
        db.execute('DELETE FROM forward_events WHERE session=?',(sid,))
        previous=events.GENESIS;counts={};ordinals={}
        for sequence,record in enumerate(records,1):
            cycle=record['cycle'];ordinals[cycle]=ordinals.get(cycle,0)+1
            kind=events.classify(record)
            payload=events.canonical(dict(kind=kind,record=record))
            digest=events.digest(previous,payload)
            db.execute('INSERT INTO forward_events VALUES (?,?,?,?,?,?,?,?)',
                (sid,sequence,cycle,ordinals[cycle],kind,payload,previous,digest))
            previous=digest
            counts[record['decision']]=counts.get(record['decision'],0)+1
        db.execute('UPDATE forward_event_heads SET events=?,head=? WHERE session=?',
            (len(records),previous,sid))
        db.execute('UPDATE sessions SET counts_json=? WHERE id=?',
            (evidence.canonical(counts),sid))


def insert_scheduler_modeled_execution(path, decision):
    """Insert a valid scheduler-classified BUY/SELL beside an outcome."""
    with closing(sqlite3.connect(path)) as db,db:
        sid=db.execute('SELECT id FROM sessions').fetchone()[0]
        raw_rows=db.execute('SELECT payload FROM forward_events WHERE session=? '
            'ORDER BY sequence',(sid,)).fetchall()
        records=[json.loads(raw)['record'] for raw, in raw_rows]
        source=next(record for record in records
            if record['decision'] in ('BUY','SELL'))
        scheduler=dict(source,decision=decision,reason='SCHEDULER_TEST_RETRY',
            order_id='fixture-scheduler-order',modeled_fill_sha256='c'*64)
        terminal=records.pop();records.append(scheduler);records.append(terminal)
        db.execute('DELETE FROM forward_events WHERE session=?',(sid,))
        previous=events.GENESIS;counts={};ordinals={}
        for sequence,record in enumerate(records,1):
            cycle=record['cycle'];ordinals[cycle]=ordinals.get(cycle,0)+1
            kind=events.classify(record)
            payload=events.canonical(dict(kind=kind,record=record))
            digest=events.digest(previous,payload)
            db.execute('INSERT INTO forward_events VALUES (?,?,?,?,?,?,?,?)',
                (sid,sequence,cycle,ordinals[cycle],kind,payload,previous,digest))
            previous=digest
            counts[record['decision']]=counts.get(record['decision'],0)+1
        db.execute('UPDATE forward_event_heads SET events=?,head=? WHERE session=?',
            (len(records),previous,sid))
        db.execute('UPDATE sessions SET counts_json=? WHERE id=?',
            (evidence.canonical(counts),sid))


def move_second_outcome_before_bound_quote(path):
    with closing(sqlite3.connect(path)) as db,db:
        sid=db.execute('SELECT id FROM sessions').fetchone()[0]
        rows=db.execute('SELECT sequence,payload FROM forward_events WHERE session=? '
            'ORDER BY sequence',(sid,)).fetchall()
        previous=events.GENESIS;outcomes=0
        for sequence,raw in rows:
            data=json.loads(raw)
            if data['kind']=='OUTCOME':
                outcomes+=1
                if outcomes==2:data['record']['at']-=1
            payload=events.canonical(data);digest=events.digest(previous,payload)
            db.execute('UPDATE forward_events SET payload=?,previous=?,digest=? '
                'WHERE session=? AND sequence=?',
                (payload,previous,digest,sid,sequence))
            previous=digest
        assert outcomes>=2
        db.execute('UPDATE forward_event_heads SET events=?,head=? WHERE session=?',
            (len(rows),previous,sid))


def write_reconciliation_bundle(path,destination):
    """Create a privacy-safe local fixture equivalent to a stopped review."""
    with closing(sqlite3.connect(path)) as db:
        sid,started,updated,state,policy_raw,counts_raw,last_raw=db.execute(
            'SELECT id,started_at,updated_at,state,policy_json,counts_json,last_json '
            'FROM sessions').fetchone()
        policy,counts,last=forward_sessions.parse(started,updated,state,
            policy_raw,counts_raw,last_raw)
        quotes=evidence.review(db,sid);event_review=events.review(db,sid)
    points=event_review['points'];kind_counts={}
    for point in points:
        kind_counts[point['kind']]=kind_counts.get(point['kind'],0)+1
    modeled=sum(point['kind']=='OUTCOME' and
        point['record']['decision'] in ('BUY','SELL') for point in points)
    cut=dict(before_status='CLEAR',after_status='CLEAR',requested_before=False,
        requested_after=False,binding_source='NONE',stable=True,
        binding_verified=False,record_sha256=None)
    snapshot=hashlib.sha256(b'fixture-stable-order-snapshot').hexdigest()
    event_summary=dict(read_only=True,events=len(points),
        head_sha256=event_review['head_sha256'],
        lifecycle_events=kind_counts.get('LIFECYCLE',0),
        outcome_events=kind_counts.get('OUTCOME',0),
        scheduler_events=kind_counts.get('SCHEDULER',0),
        quote_outcomes=len(quotes['points']),modeled_order_outcomes=modeled,
        modeled_no_fill_outcomes=0,event_trace_complete=True,
        quote_outcome_bijection=True,durable_order_outcomes_reconciled=True,
        durable_fill_attempts_bound=True,
        modeled_execution_set_sha256=modeled_execution_set_sha256(points),
        durable_no_fill_outcomes_reconciled=True,
        durable_no_fill_attempts_bound=True,cut_evidence_stable=True,
        cut_binding_verified=False,independent_cut_observed=False,
        latest_modeled_outcome_sha256='7'*64,integrity_ok=True)
    event_summary['reconciliation_sha256']=reconciliation_sha256(
        session=sid,state=state,quote_head_sha256=quotes['head_sha256'],
        event_head_sha256=event_review['head_sha256'],
        order_snapshot_sha256=snapshot,final_order_snapshot_sha256=snapshot,
        cut_evidence=cut,reasons=[],summary=event_summary)
    order_snapshot=dict(snapshot_sha256=snapshot,halted=False)
    receipt=review_receipt(session=sid,started_at=started,updated_at=updated,
        state=state,policy=policy,counts=counts,last=last,
        quotes=dict(head_sha256=quotes['head_sha256'],
            observations=quotes['observations']),events=event_summary,
        initial_order_snapshot=order_snapshot,final_order_snapshot=order_snapshot,
        cut_evidence=cut,journal_stable=True,portfolio_stable=True,
        order_snapshot_stable=True,reasons=[])
    report=dict(read_only=True,session=sid,stored_state=state,
        durable_event_evidence=event_summary,review_receipt=receipt,
        order_journal_snapshot=dict(snapshot_sha256=snapshot,halted=False,
            journal_stable_during_review=True,
            portfolio_stable_during_review=True,stable_during_review=True),
        provisional_active_session=False,local_consistency_ok=True,reasons=[],
        live_orders_enabled=False,release_approved=False)
    exported=reconciliation.build([report])
    destination.write_text(evidence.canonical(exported),encoding='utf-8')
    return exported


def test_cross_session_boundary_conflict_is_an_incident(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED'),
        ([(5,True),(10,True)],trial.PUBLIC,'STOPPED')])
    reprice_sessions(path,{'0000000000000001':100,'0000000000000002':1000})
    result=run(path,10)
    assert result['recorded_eligibility_disagreements_in_window']>0
    assert result['declared_public_covered_seconds']=='0'
    assert result['uncovered_seconds']=='10'
    assert result['operational_incidents_present'] is True
    assert result['declared_coverage_target_met'] is False


def test_cross_session_rejection_outside_window_breaks_coverage_without_count_leak(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED'),
        ([(5,True)],trial.PUBLIC,'STOPPED'),
        ([(5,True),(10,True)],trial.PUBLIC,'STOPPED')])
    reprice_sessions(path,{'0000000000000001':100,
        '0000000000000002':1000,'0000000000000003':100})
    result=trial.review(path,after=until(6),until=until(10))
    assert result['recorded_eligibility_disagreements_in_window']==0
    assert result['revalidated_eligible_observations_in_window']==1
    assert result['declared_public_covered_seconds']=='0'
    assert result['uncovered_seconds']=='4'


def test_equal_time_conflict_rejects_every_arbitrary_session_winner(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED'),
        ([(5,True),(10,True)],trial.PUBLIC,'STOPPED'),
        ([(5,True),(10,True)],trial.PUBLIC,'STOPPED')])
    reprice_sessions(path,{'0000000000000001':100,
        '0000000000000002':1000,'0000000000000003':100})
    result=run(path,10)
    assert result['recorded_eligibility_disagreements_in_window']==5
    assert result['revalidated_eligible_observations_in_window']==1
    assert result['declared_public_covered_seconds']=='0'
    assert result['uncovered_seconds']=='10'


def test_rotating_sessions_cannot_reset_price_jump_guard(tmp_path,monkeypatch):
    sessions=[];prices={}
    for index in range(864):
        start=index*300;points=[(offset,True) for offset in range(start,start+301,10)]
        sessions.append((points,trial.PUBLIC,'STOPPED'))
        prices[f'{index+1:016x}']=100 if index%2==0 else 1000
    path=database(tmp_path,monkeypatch,sessions);reprice_sessions(path,prices)
    result=run(path,72*3600)
    # The first boundary conflicts at 300s. No later session supplies a
    # quarantined sample, so elapsed time alone cannot reset the guard.
    assert result['declared_public_covered_seconds']=='290'
    assert result['uncovered_seconds']=='258910'
    assert result['recorded_eligibility_disagreements_in_window']>0
    assert result['operational_incidents_present'] is True
    assert result['incident_free_coverage_target_met'] is False


def test_repeated_exchange_ticks_cannot_form_incident_free_72_hour_trial(
        tmp_path, monkeypatch):
    points=[(offset,True) for offset in range(0,72*3600+1,10)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')])
    repeat_exchange_pairs(path)
    result=run(path,72*3600)
    assert result['recorded_eligibility_disagreements_in_window']==12960
    assert result['revalidated_eligible_observations_in_window']==12961
    assert result['operational_incidents_present'] is True
    assert result['incident_free_coverage_target_met'] is False
    assert 'RECORDED_ELIGIBILITY_FAILS_RETAINED_QUOTE_RECHECK' in result[
        'review_reasons']


def test_cross_session_executable_price_jump_cannot_hide_behind_last(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[
        ([(0,True),(10,True)],trial.PUBLIC,'STOPPED'),
        ([(5,True),(15,True)],trial.PUBLIC,'STOPPED')])
    reprice_sessions(path,{'0000000000000001':('99.9','100.1','100'),
        '0000000000000002':('119.9','120.1','100')})
    result=run(path,15)
    assert result['recorded_eligibility_disagreements_in_window']==2
    assert result['revalidated_eligible_observations_in_window']==2
    assert result['declared_public_covered_seconds']=='10'
    assert result['uncovered_seconds']=='5'
    assert result['operational_incidents_present'] is True


def test_nearby_cross_session_executable_prices_retain_coverage(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[
        ([(0,True),(10,True)],trial.PUBLIC,'STOPPED'),
        ([(5,True),(15,True)],trial.PUBLIC,'STOPPED')])
    reprice_sessions(path,{'0000000000000001':('99.9','100.1','100'),
        '0000000000000002':('109.9','110.1','100')})
    result=run(path,15)
    assert result['recorded_eligibility_disagreements_in_window']==0
    assert result['revalidated_eligible_observations_in_window']==4
    assert result['declared_public_covered_seconds']=='15'
    assert result['uncovered_seconds']=='0'


def test_duplicate_cross_session_boundary_cannot_anchor_new_coverage(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED'),
        ([(5,True),(10,True)],trial.PUBLIC,'STOPPED')])
    result=run(path,10)
    assert result['recorded_eligibility_disagreements_in_window']==1
    assert result['revalidated_eligible_observations_in_window']==3
    assert result['declared_public_covered_seconds']=='5'
    assert result['uncovered_seconds']=='5'
    assert result['operational_incidents_present'] is True


def test_rejected_cross_session_tick_cannot_be_repriced_and_reused(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[
        ([(0,True)],trial.PUBLIC,'STOPPED'),
        ([(5,False)],trial.PUBLIC,'STOPPED'),
        ([(5,True),(10,True)],trial.PUBLIC,'STOPPED')])
    result=run(path,10)
    assert result['recorded_eligibility_disagreements_in_window']==1
    assert result['revalidated_eligible_observations_in_window']==2
    assert result['declared_public_covered_seconds']=='0'
    assert result['uncovered_seconds']=='10'
    assert result['operational_incidents_present'] is True


def test_late_quote_arithmetic_failure_preserves_structurally_valid_exchange_marker():
    policy=admit('btc_momentum_experiment_v1')
    point=dict(evaluated_at=START+5,quote_eligible=True,error_type=None,
        quote=dict(provider='coinbase_exchange_public',product='BTC-USD',
            bid='1e999999999',ask='100.1',last='100',received_at=START+5,
            exchange_time=until(5),read_only=True,orders_allowed=False))

    checked,previous_exchange,exchange_at=trial._quote_recheck(
        point,policy,trial.FeedGuard(),None)

    assert checked is False
    assert previous_exchange==exchange_at==trial.Decimal(str(START+5))


def test_failed_extreme_price_tick_cannot_free_exchange_time_for_later_session(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[
        ([(5,True)],trial.PUBLIC,'STOPPED'),
        ([(5,True),(10,True)],trial.PUBLIC,'STOPPED')])
    reprice_sessions(path,{'0000000000000001':'1e999999999'})

    result=run(path,10)

    assert result['revalidated_eligible_observations_in_window']==1
    assert result['recorded_eligibility_disagreements_in_window']==2
    assert result['declared_public_covered_seconds']=='0'
    assert result['coverage_fraction']=='0.000000'
    assert result['operational_incidents_present'] is True
    assert all(result[key] is False for key in trial.FLAGS)


def test_cross_session_exchange_regression_does_not_advance_reference(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[
        ([(0,True),(5,True)],trial.PUBLIC,'STOPPED'),
        ([(6,True),(10,True)],trial.PUBLIC,'STOPPED')])
    with closing(sqlite3.connect(path)) as db,db:
        sid='0000000000000002';previous=evidence.GENESIS
        rows=db.execute('SELECT cycle,payload FROM forward_quotes WHERE session=? '
            'ORDER BY cycle',(sid,)).fetchall()
        for cycle,raw in rows:
            point=json.loads(raw)
            if cycle==1:point['quote']['exchange_time']=until(4)
            payload=evidence.canonical(point);digest=evidence.digest(previous,payload)
            db.execute('UPDATE forward_quotes SET payload=?,previous=?,digest=? '
                'WHERE session=? AND cycle=?',(payload,previous,digest,sid,cycle))
            previous=digest
        db.execute('UPDATE forward_quote_heads SET head=? WHERE session=?',
            (previous,sid))
        last=json.loads(db.execute('SELECT last_json FROM sessions WHERE id=?',
            (sid,)).fetchone()[0])
        last['quote_evidence_sha256']=previous
        db.execute('UPDATE sessions SET last_json=? WHERE id=?',
            (evidence.canonical(last),sid))
    result=run(path,10)
    assert result['recorded_eligibility_disagreements_in_window']==1
    assert result['revalidated_eligible_observations_in_window']==3
    assert result['declared_public_covered_seconds']=='5'
    assert result['uncovered_seconds']=='5'


def test_rotating_sessions_cannot_reuse_boundary_ticks_for_72_hour_trial(
        tmp_path,monkeypatch):
    sessions=[]
    for index in range(864):
        start=index*300
        sessions.append(([(offset,True) for offset in
            range(start,start+301,10)],trial.PUBLIC,'STOPPED'))
    path=database(tmp_path,monkeypatch,sessions)
    result=run(path,72*3600)
    assert result['recorded_eligibility_disagreements_in_window']==863
    assert result['coverage_fraction']=='0.966705'
    assert result['uncovered_seconds']=='8630'
    assert result['operational_incidents_present'] is True
    assert result['incident_free_coverage_target_met'] is False


def test_equal_cross_session_prices_allow_equivalent_numeric_spelling_but_not_tick_reuse(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED'),
        ([(5,True),(10,True)],trial.PUBLIC,'STOPPED')])
    reprice_sessions(path,{'0000000000000001':'100.0','0000000000000002':'100.00'})
    result=run(path,10)
    assert result['recorded_eligibility_disagreements_in_window']==1
    assert result['declared_public_covered_seconds']=='5'


@pytest.mark.parametrize('changes', [
    {'received_at':START}, {'received_at':START+6}, {'received_at':False},
    {'exchange_time':until(-10)}, {'exchange_time':until(6)},
    {'exchange_time':until(-1)}, {'exchange_time':'invalid'}, {'exchange_time':until(5)[:-1]},
    {'provider':'other'}, {'product':'ETH-USD'}, {'read_only':False}, {'orders_allowed':True},
    {'bid':'NaN'}, {'bid':'200'}, {'ask':'102'}, {'last':None}, {'last':'125'},
    {'bid':'1e999999999'},
], ids=['stale-receipt','future-receipt','bool-receipt','stale-exchange','future-exchange',
    'exchange-regression','bad-time','naive-time','provider','product','read-permission',
    'order-permission','nonfinite','crossed','spread','missing-price','jump','decimal-overflow'])
def test_claimed_eligible_bad_quotes_cannot_inflate_coverage(tmp_path,monkeypatch,changes):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True),(10,True)],trial.PUBLIC,'STOPPED')])
    rewrite(path,lambda p:p['quote'].update(changes));before=path.read_bytes()
    result=run(path,10)
    assert result['eligible_observations_in_window']==3  # Original declared flags remain visible.
    assert result['revalidated_eligible_observations_in_window']==2
    assert result['recorded_eligibility_disagreements_in_window']==1
    assert result['declared_public_covered_seconds']=='0'
    assert 'RECORDED_ELIGIBILITY_FAILS_RETAINED_QUOTE_RECHECK' in result['review_reasons']
    assert all(result[k] is False for k in trial.FLAGS) and path.read_bytes()==before


@pytest.mark.parametrize('kind',['missing-fields','recorded-error'])
def test_minimal_or_failed_quote_does_not_qualify_even_with_valid_chain(tmp_path,monkeypatch,kind):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True),(10,True)],trial.PUBLIC,'STOPPED')])
    def changed(point):
        if kind=='missing-fields':point['quote']={'provider':'coinbase_exchange_public'}
        else:point['error_type']='ValueError'
    rewrite(path,changed)
    result=run(path,10)
    assert result['recorded_eligibility_disagreements_in_window']==1
    assert result['revalidated_rejected_observations_in_window']==1
    assert result['declared_public_covered_seconds']=='0'


def test_rejected_flags_are_never_upgraded_by_a_valid_quote(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,False),(10,True)],trial.PUBLIC,'STOPPED')])
    result=run(path,10)
    assert result['revalidated_eligible_observations_in_window']==2
    assert result['recorded_eligibility_disagreements_in_window']==0
    assert result['declared_public_covered_seconds']=='0'


@pytest.mark.parametrize('change',[{'receive_age_seconds':9999},{'id':'unadmitted_experiment'}])
def test_self_consistent_modified_policy_cannot_relax_quote_replay(tmp_path,monkeypatch,change):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')])
    rewrite(path,lambda p:None,policy_change=change);before=path.read_bytes()
    with pytest.raises(ValueError):run(path,10)
    assert path.read_bytes()==before


def test_high_coverage_target_still_requires_no_eligibility_contradictions(tmp_path,monkeypatch):
    points=[(i,True) for i in range(0,72*3600+1,10)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')])
    rewrite(path,lambda p:p['quote'].update(read_only=False))
    result=run(path,72*3600)
    assert float(result['coverage_fraction'])>0.99 and not result['declared_coverage_target_met']
    assert result['recorded_eligibility_disagreements_in_window']==1


@pytest.mark.parametrize('restart',[False,True])
def test_gap_evidence_replays_only_the_confirming_tick(tmp_path,monkeypatch,restart):
    points=[(91,False,trial.feed_policy.GAP_WAIT),(96,True),(101,True)]
    first=[(0,True)]
    sessions=[(first,trial.PUBLIC,'STOPPED'),(points,trial.PUBLIC,'STOPPED')] if restart else [
        (first+points,trial.PUBLIC,'STOPPED')]
    path=database(tmp_path,monkeypatch,sessions,admissions=True)
    result=run(path,101)
    assert result['revalidated_eligible_observations_in_window']==3
    assert result['recorded_eligibility_disagreements_in_window']==0
    assert result['declared_public_covered_seconds']=='5'
    assert result['operational_incidents_present'] is True


def test_conflicting_gap_sample_cannot_validate_later_coverage(tmp_path,monkeypatch):
    points=[(0,True),(91,False,trial.feed_policy.GAP_WAIT),(96,True),(101,True)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')])
    rewrite(path,lambda p:p['quote'].update(last='200'))
    result=run(path,101)
    assert result['recorded_eligibility_disagreements_in_window']==2
    assert result['declared_public_covered_seconds']=='0'


def test_sparse_endpoints_never_turn_calendar_span_into_covered_uptime(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(72*3600,True)],trial.PUBLIC,'STOPPED')]);before=path.read_bytes()
    result=run(path,72*3600)
    assert result['declared_public_covered_seconds']=='0' and result['coverage_fraction']=='0.000000'
    assert result['uncovered_seconds']=='259200' and not result['declared_coverage_target_met']
    assert path.read_bytes()==before


def test_complete_legacy_declared_public_coverage_cannot_pass_trial_gate(
        tmp_path,monkeypatch):
    points=[(i,True) for i in range(0,72*3600+1,10)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')]);result=run(path,72*3600)
    assert result['coverage_fraction']=='1.000000' and not result['declared_coverage_target_met']
    assert result['status']=='REVIEW_REQUIRED' and all(result[k] is False for k in trial.FLAGS)
    assert result['observations_in_window']==25921
    assert result['exchange_admission_incidents_in_window']==25921
    assert result['incident_free_coverage_target_met'] is False
    assert result['operational_incidents_present'] is True
    assert result['over_limit_coverage_gaps']==0
    assert result['over_limit_coverage_gap_seconds']=='0'
    assert result['event_trace_complete'] is False
    assert result['legacy_unbound_observations_in_window']==0
    assert result['quote_outcome_disagreements_in_window']==0
    assert result['retained_event_records']==result['events_in_window']==25923
    assert 'LEGACY_EXCHANGE_ADMISSIONS_UNBOUND' in result['review_reasons']


def test_legacy_quote_history_is_readable_but_never_event_complete(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True),(10,True)],trial.PUBLIC,'STOPPED')])
    with closing(sqlite3.connect(path)) as db,db:
        db.execute('DROP TABLE forward_events');db.execute('DROP TABLE forward_event_heads')
    before=path.read_bytes();result=run(path,10)
    assert result['declared_public_covered_seconds']=='10'
    assert result['event_trace_complete'] is False
    assert result['legacy_unbound_observations_in_window']==3
    assert result['incident_free_coverage_target_met'] is False
    assert result['operational_incidents_present'] is True
    assert 'DURABLE_EVENT_TRACE_INCOMPLETE' in result['review_reasons']
    assert path.read_bytes()==before


def test_crash_tail_exchange_admission_is_incident_and_zero_coverage(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([],trial.PUBLIC,'RUNNING')])
    policy=admit('btc_momentum_experiment_v1');sid='0000000000000001'
    quote=dict(provider='coinbase_exchange_public',product='BTC-USD',
        bid='100',ask='100.1',last='100',received_at=START,
        exchange_time=until(0),read_only=True,orders_allowed=False)
    with closing(sqlite3.connect(path)) as db,db:
        evidence.initialize_exchange_admissions(db,sid)
        evidence.append_exchange_admission(db,sid,1,START,quote,
            trial.PUBLIC,policy['policy_sha256'],START)
    result=run(path,60)
    assert result['retained_exchange_admissions']==1
    assert result['exchange_admissions_in_window']==1
    assert result['exchange_admission_incidents_in_window']==1
    assert result['declared_public_covered_seconds']=='0'
    assert result['operational_incidents_present'] is True
    assert result['incident_free_coverage_target_met'] is False
    assert 'EXCHANGE_ADMISSION_OUTCOME_MISSING' in result['review_reasons']


def test_retained_exchange_admission_without_head_fails_read_only_reviews(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([],trial.PUBLIC,'RUNNING')])
    policy=admit('btc_momentum_experiment_v1');sid='0000000000000001'
    quote=dict(provider='coinbase_exchange_public',product='BTC-USD',
        bid='100',ask='100.1',last='100',received_at=START,
        exchange_time=until(0),read_only=True,orders_allowed=False)
    with closing(sqlite3.connect(path)) as db,db:
        evidence.initialize_exchange_admissions(db,sid)
        evidence.append_exchange_admission(db,sid,1,START,quote,
            trial.PUBLIC,policy['policy_sha256'],START)
        db.execute('DELETE FROM forward_exchange_admission_heads WHERE session=?',
            (sid,))
    before=path.read_bytes()
    with pytest.raises(ValueError,match='^FORWARD_TRIAL_REVIEW_FAILED$'):
        run(path,60)
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        with pytest.raises(ValueError,
                match='^FORWARD_RETAINED_FEED_BASELINE_INVALID$'):
            PaperForwardRunner._retained_feed_baseline(db,policy)
    assert path.read_bytes()==before


def test_missing_quote_outcome_is_reported_without_repair(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True),(10,True)],trial.PUBLIC,'STOPPED')])
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("DELETE FROM forward_events WHERE sequence=3")
    before=path.read_bytes();result=run(path,10)
    assert result['event_trace_complete'] is False
    assert result['quote_outcome_disagreements_in_window']>=1
    assert result['incident_free_coverage_target_met'] is False
    assert 'DURABLE_EVENT_TRACE_INCOMPLETE' in result['review_reasons']
    assert path.read_bytes()==before


def test_evidence_snapshot_digest_binds_retained_database_bytes(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,
        [([(0,True),(5,True),(10,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    initial=run(path,10)
    assert initial['event_trace_complete'] is True
    with closing(sqlite3.connect(path)) as db,db:
        db.execute('UPDATE forward_events SET ordinal=ordinal+10 WHERE sequence=2')
    changed=path.read_bytes()
    reviewed=run(path,10)
    repeated=run(path,10)
    assert reviewed['event_trace_complete'] is False
    assert reviewed['operational_incidents_present'] is True
    assert 'DURABLE_EVENT_TRACE_INCOMPLETE' in reviewed['review_reasons']
    assert reviewed['evidence_snapshot_sha256']!=initial['evidence_snapshot_sha256']
    assert repeated['evidence_snapshot_sha256']==reviewed['evidence_snapshot_sha256']
    assert path.read_bytes()==changed


@pytest.mark.parametrize(('source,reason'),[
    (trial.INJECTED,'INJECTED_OBSERVATIONS_IN_WINDOW'),
    ('UNKNOWN','UNKNOWN_SOURCE_LABELS_IN_WINDOW'),
])
def test_nonpublic_observation_is_classified_as_operational_incident(
        tmp_path,monkeypatch,source,reason):
    points=[(i,True) for i in range(0,72*3600+1,10)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED'),
        ([(100,True)],source,'STOPPED')])
    result=run(path,72*3600)
    assert result['coverage_fraction']=='1.000000'
    assert result['operational_incidents_present'] is True
    assert result['declared_coverage_target_met'] is False
    assert result['incident_free_coverage_target_met'] is False
    assert reason in result['review_reasons']


def test_empty_running_session_overlapping_window_blocks_incident_free_target(tmp_path,monkeypatch):
    points=[(i,True) for i in range(0,72*3600+1,10)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED'),([],trial.PUBLIC,'RUNNING')])
    result=run(path,72*3600)
    assert result['coverage_fraction']=='1.000000'
    assert result['sessions_in_window']==2 and result['running_sessions']==1
    assert result['nonstopped_or_cleanup_review_sessions']==1
    assert result['operational_incidents_present'] is True
    assert result['declared_coverage_target_met'] is False
    assert result['incident_free_coverage_target_met'] is False
    assert 'NONSTOPPED_OR_CLEANUP_REVIEW_SESSIONS' in result['review_reasons']


def test_running_session_started_before_window_remains_open_and_blocks_target(tmp_path,monkeypatch):
    points=[(i,True) for i in range(0,72*3600+1,10)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED'),([],trial.PUBLIC,'RUNNING')])
    with closing(sqlite3.connect(path)) as db,db:
        sid='0000000000000002';at=START-20
        last=json.loads(db.execute('SELECT last_json FROM sessions WHERE id=?',(sid,)).fetchone()[0])
        last['at']=at
        db.execute('UPDATE sessions SET started_at=?,updated_at=?,last_json=? WHERE id=?',
            (at,at,evidence.canonical(last),sid))
    result=run(path,72*3600)
    assert result['coverage_fraction']=='1.000000'
    assert result['sessions_in_window']==2 and result['running_sessions']==1
    assert result['nonstopped_or_cleanup_review_sessions']==1
    assert result['operational_incidents_present'] is True
    assert result['declared_coverage_target_met'] is False
    assert result['incident_free_coverage_target_met'] is False
    assert 'NONSTOPPED_OR_CLEANUP_REVIEW_SESSIONS' in result['review_reasons']


def test_high_aggregate_coverage_does_not_hide_over_limit_feed_gap(tmp_path,monkeypatch):
    monkeypatch.setattr(trial,'MINIMUM_SECONDS',600)
    points=[(i,True) for i in range(0,601,5) if i not in (105,110)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')],
        admissions=True)
    result=run(path,600)
    assert result['declared_coverage_target_met'] is True
    assert result['exchange_admission_incidents_in_window']==0
    assert 'LEGACY_EXCHANGE_ADMISSIONS_UNBOUND' not in result['review_reasons']
    assert result['coverage_fraction']=='0.975000'
    assert result['over_limit_coverage_gaps']==1
    assert result['over_limit_coverage_gap_seconds']=='15'
    assert result['operational_incidents_present'] is True
    assert result['incident_free_coverage_target_met'] is False
    assert 'COVERAGE_GAP_EXCEEDS_MAXIMUM' in result['review_reasons']


@pytest.mark.parametrize('decision',['BUY','SELL'])
def test_modeled_execution_without_durable_reconciliation_blocks_incident_free_coverage(
        tmp_path,monkeypatch,decision):
    monkeypatch.setattr(trial,'MINIMUM_SECONDS',600)
    points=[(i,True) for i in range(0,601,5)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,decision)
    result=run(path,600)
    assert result['declared_coverage_target_met'] is True
    assert result['modeled_execution_events_in_window']==1
    assert result['bundle_bound_modeled_execution_events_in_window']==0
    assert result['unreconciled_modeled_execution_events_in_window']==1
    assert result['operational_incidents_present'] is True
    assert result['incident_free_coverage_target_met'] is False
    assert 'MODELED_EXECUTION_LOCAL_BUNDLE_NOT_BOUND' in result['review_reasons']
    assert all(result[key] is False for key in trial.FLAGS)


def test_clipped_coverage_counts_modeled_execution_at_boundary_support_point(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[
        ([(-5,True),(5,True),(10,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY')

    result=trial.review(path,after=until(0),until=until(10))

    assert result['declared_public_covered_seconds']=='10'
    assert result['modeled_execution_events_in_window']==1
    assert result['bundle_bound_modeled_execution_events_in_window']==0
    assert result['unreconciled_modeled_execution_events_in_window']==1
    assert result['operational_incidents_present'] is True
    assert result['incident_free_coverage_target_met'] is False
    assert 'MODELED_EXECUTION_LOCAL_BUNDLE_NOT_BOUND' in result['review_reasons']
    assert all(result[key] is False for key in trial.FLAGS)


def test_exact_bundle_binds_modeled_execution_at_boundary_support_point(
        tmp_path,monkeypatch):
    monkeypatch.setattr(trial,'MINIMUM_SECONDS',10)
    path=database(tmp_path,monkeypatch,[
        ([(-5,True),(5,True),(10,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY')
    bundle_path=tmp_path/'trial-reconciliation.json'
    write_reconciliation_bundle(path,bundle_path)

    result=trial.review(path,after=until(0),until=until(10),
        reconciliation_bundle=bundle_path)

    assert result['declared_coverage_target_met'] is True
    assert result['modeled_execution_events_in_window']==1
    assert result['bundle_bound_modeled_execution_events_in_window']==1
    assert result['unreconciled_modeled_execution_events_in_window']==0
    assert result['operational_incidents_present'] is False
    assert result['incident_free_coverage_target_met'] is True


@pytest.mark.parametrize('decision',['BUY','SELL'])
def test_exact_detached_bundle_binds_local_modeled_execution_without_authority(
        tmp_path,monkeypatch,decision):
    monkeypatch.setattr(trial,'MINIMUM_SECONDS',600)
    points=[(i,True) for i in range(0,601,5)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,decision)
    bundle_path=tmp_path/'trial-reconciliation.json'
    write_reconciliation_bundle(path,bundle_path)
    result=trial.review(path,after=AFTER,until=until(600),
        reconciliation_bundle=bundle_path)
    assert result['modeled_execution_events_in_window']==1
    assert result['bundle_bound_modeled_execution_events_in_window']==1
    assert result['unreconciled_modeled_execution_events_in_window']==0
    assert result['operational_incidents_present'] is False
    assert result['incident_free_coverage_target_met'] is True
    assert 'MODELED_EXECUTION_LOCAL_BUNDLE_NOT_BOUND' not in result['review_reasons']
    assert len(result['reconciliation_bundle_sha256'])==64
    assert all(result[key] is False for key in trial.FLAGS)


@pytest.mark.parametrize('kind',['forged_receipt','missing','extra'])
def test_supplied_incomplete_forged_or_extra_bundle_fails_closed(
        tmp_path,monkeypatch,kind):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY')
    bundle_path=tmp_path/'trial-reconciliation.json'
    exported=write_reconciliation_bundle(path,bundle_path)
    if kind=='forged_receipt':
        exported['sessions'][0]['review_receipt']['receipt_sha256']='0'*64
    elif kind=='missing':exported['sessions']=[]
    else:
        extra=json.loads(json.dumps(exported['sessions'][0]))
        extra['session']='0000000000000002';exported['sessions'].append(extra)
    bundle_path.write_text(evidence.canonical(exported),encoding='utf-8')
    with pytest.raises(ValueError,match=r'^FORWARD_TRIAL_REVIEW_FAILED$'):
        trial.review(path,after=AFTER,until=until(5),
            reconciliation_bundle=bundle_path)


def test_bundle_path_alias_and_mutation_during_review_fail_closed(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY')
    with pytest.raises(ValueError,match=r'^FORWARD_TRIAL_REVIEW_FAILED$'):
        trial.review(path,after=AFTER,until=until(5),reconciliation_bundle=path)
    bundle_path=tmp_path/'trial-reconciliation.json'
    write_reconciliation_bundle(path,bundle_path);raw=bundle_path.read_bytes()
    original_snapshot=trial._snapshot
    @contextmanager
    def mutate_after_snapshot(bound,stable_source):
        with original_snapshot(bound,stable_source) as db:yield db
        bundle_path.write_bytes(raw)
    monkeypatch.setattr(trial,'_snapshot',mutate_after_snapshot)
    with pytest.raises(ValueError,match=r'^FORWARD_TRIAL_REVIEW_FAILED$'):
        trial.review(path,after=AFTER,until=until(5),
            reconciliation_bundle=bundle_path)


@pytest.mark.parametrize('modeled',[False,True])
def test_explicit_null_reconciliation_bundle_is_never_omission(
        tmp_path,monkeypatch,modeled):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    if modeled:rewrite_first_outcome_decision(path,'BUY')
    bundle_path=tmp_path/'null-reconciliation.json';bundle_path.write_bytes(b'null')
    with pytest.raises(ValueError,match=r'^FORWARD_TRIAL_REVIEW_FAILED$'):
        trial.review(path,after=AFTER,until=until(5),
            reconciliation_bundle=bundle_path)


def test_reconciliation_bundle_leaf_symlink_is_rejected(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY')
    bundle_path=tmp_path/'trial-reconciliation.json'
    write_reconciliation_bundle(path,bundle_path)
    link=tmp_path/'trial-reconciliation-link.json'
    try:link.symlink_to(bundle_path)
    except OSError:pytest.skip('symlink creation unavailable')
    with pytest.raises(ValueError,match=r'^FORWARD_TRIAL_REVIEW_FAILED$'):
        trial.review(path,after=AFTER,until=until(5),reconciliation_bundle=link)


def test_parsed_bundle_bytes_must_match_initial_fingerprint(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    bundle_path=tmp_path/'trial-reconciliation.json';bundle_path.write_bytes(b'{"x":0}')
    replacement=b'{"x":1}'
    monkeypatch.setattr(trial,'_bundle_bytes',lambda _path:replacement)
    monkeypatch.setattr(trial.forward_trial_reconciliation,'loads',lambda _raw:{})
    monkeypatch.setattr(trial,'_review_bound',lambda *args,**kwargs:{'accepted':True})
    with pytest.raises(ValueError,match=r'^FORWARD_TRIAL_REVIEW_FAILED$'):
        trial.review(path,after=AFTER,until=until(5),
            reconciliation_bundle=bundle_path)


def test_legacy_modeled_event_without_fill_digest_stays_unbound_when_bundle_omitted(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY',include_fill_digest=False)
    result=trial.review(path,after=AFTER,until=until(5))
    assert result['modeled_execution_events_in_window']==1
    assert result['bundle_bound_modeled_execution_events_in_window']==0
    assert result['unreconciled_modeled_execution_events_in_window']==1
    assert 'MODELED_EXECUTION_LOCAL_BUNDLE_NOT_BOUND' in result['review_reasons']
    assert all(result[key] is False for key in trial.FLAGS)


def test_supplied_bundle_cannot_clear_legacy_missing_fill_digest(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY')
    bundle_path=tmp_path/'trial-reconciliation.json'
    write_reconciliation_bundle(path,bundle_path)
    rewrite_first_outcome_decision(path,'BUY',include_fill_digest=False)
    with pytest.raises(ValueError,match=r'^FORWARD_TRIAL_REVIEW_FAILED$'):
        trial.review(path,after=AFTER,until=until(5),
            reconciliation_bundle=bundle_path)


def test_supplied_bundle_checks_missing_fill_outside_contributing_window(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY')
    rewrite_first_outcome_decision(path,'SELL',outcome_number=2)
    bundle_path=tmp_path/'trial-reconciliation.json'
    write_reconciliation_bundle(path,bundle_path)
    rewrite_first_outcome_decision(path,'BUY',include_fill_digest=False)
    with pytest.raises(ValueError,match=r'^FORWARD_TRIAL_REVIEW_FAILED$'):
        trial.review(path,after=until(1),until=until(5),
            reconciliation_bundle=bundle_path)


def test_scheduler_buy_is_never_credited_by_outcome_execution_set(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY')
    insert_scheduler_modeled_execution(path,'SELL')
    bundle_path=tmp_path/'trial-reconciliation.json'
    write_reconciliation_bundle(path,bundle_path)
    result=trial.review(path,after=AFTER,until=until(5),
        reconciliation_bundle=bundle_path)
    assert result['modeled_execution_events_in_window']==2
    assert result['bundle_bound_modeled_execution_events_in_window']==1
    assert result['unreconciled_modeled_execution_events_in_window']==1
    assert result['event_incident_records_in_window']>=1
    assert 'MODELED_EXECUTION_LOCAL_BUNDLE_NOT_BOUND' in result['review_reasons']
    assert all(result[key] is False for key in trial.FLAGS)


def test_hold_only_coverage_has_no_modeled_execution_reconciliation_blocker(
        tmp_path,monkeypatch):
    monkeypatch.setattr(trial,'MINIMUM_SECONDS',600)
    points=[(i,True) for i in range(0,601,5)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')],
        admissions=True)
    result=run(path,600)
    assert result['declared_coverage_target_met'] is True
    assert result['modeled_execution_events_in_window']==0
    assert result['operational_incidents_present'] is False
    assert result['incident_free_coverage_target_met'] is True
    assert 'MODELED_EXECUTION_LOCAL_BUNDLE_NOT_BOUND' not in result['review_reasons']


@pytest.mark.parametrize('decision',['BUY','SELL'])
def test_unquoted_modeled_execution_cannot_bypass_reconciliation_fence(
        tmp_path,monkeypatch,decision):
    monkeypatch.setattr(trial,'MINIMUM_SECONDS',600)
    points=[(i,True) for i in range(0,601,5)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')],
        admissions=True)
    insert_unquoted_modeled_execution(path,decision)
    result=run(path,600)
    assert result['declared_coverage_target_met'] is True
    assert result['event_trace_complete'] is False
    assert result['operational_incidents_present'] is True
    assert result['incident_free_coverage_target_met'] is False
    assert 'DURABLE_EVENT_TRACE_INCOMPLETE' in result['review_reasons']


def test_outcome_before_bound_quote_is_trace_incomplete(tmp_path,monkeypatch):
    monkeypatch.setattr(trial,'MINIMUM_SECONDS',600)
    points=[(i,True) for i in range(0,601,5)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')],
        admissions=True)
    move_second_outcome_before_bound_quote(path)
    result=run(path,600)
    assert result['declared_coverage_target_met'] is True
    assert result['quote_outcome_disagreements_in_window']==1
    assert result['event_trace_complete'] is False
    assert result['operational_incidents_present'] is True
    assert result['incident_free_coverage_target_met'] is False
    assert 'DURABLE_EVENT_TRACE_INCOMPLETE' in result['review_reasons']


@pytest.mark.parametrize(('field','value'),[
    ('product','ETH-USD'),
    ('policy_id','alternate_policy'),
    ('policy_sha256','f'*64),
])
def test_interior_event_policy_disagreement_denies_retained_window_without_mutation(
        tmp_path,monkeypatch,field,value):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    assert run(path,5)['event_trace_complete'] is True
    rewrite_interior_event_identity(path,field,value);before=path.read_bytes()
    with pytest.raises(ValueError,match=r'^FORWARD_TRIAL_REVIEW_FAILED$'):
        run(path,5)
    assert path.read_bytes()==before


@pytest.mark.parametrize('changes',[
    {'decision':'STOP','reason':'EMERGENCY_STOP'},
    {'decision':'START','reason':'TEST_DUPLICATE_START'},
    {'clock_sample_valid':False},
])
def test_interior_lifecycle_disagreement_blocks_incident_free_coverage(
        tmp_path,monkeypatch,changes):
    path=database(tmp_path,monkeypatch,
        [([(0,True),(5,True),(10,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_interior_event_lifecycle(path,changes);before=path.read_bytes()
    result=run(path,10)
    assert result['declared_public_covered_seconds']=='10'
    assert result['event_trace_complete'] is False
    assert result['event_incident_records_in_window']>=1
    assert result['operational_incidents_present'] is True
    assert result['incident_free_coverage_target_met'] is False
    assert 'DURABLE_EVENT_TRACE_INCOMPLETE' in result['review_reasons']
    assert path.read_bytes()==before


def test_high_aggregate_coverage_does_not_hide_retained_rejection(tmp_path,monkeypatch):
    monkeypatch.setattr(trial,'MINIMUM_SECONDS',600)
    points=[(i,i!=100) for i in range(0,601,5)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')],
        admissions=True)
    result=run(path,600)
    assert result['declared_coverage_target_met'] is True
    assert result['coverage_fraction']=='0.983333'
    assert result['rejected_observations_in_window']==1
    assert result['quote_error_observations']==0
    assert result['over_limit_coverage_gaps']==0
    assert result['operational_incidents_present'] is True
    assert result['incident_free_coverage_target_met'] is False
    assert 'REJECTED_OBSERVATIONS_RETAINED_IN_WINDOW' in result['review_reasons']


def test_coverage_target_does_not_hide_retained_quote_incidents(tmp_path,monkeypatch):
    monkeypatch.setattr(trial,'MINIMUM_SECONDS',600)
    points=[(i,i!=5,'TimeoutError' if i==5 else None)
        for i in range(0,601,5)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')],
        admissions=True)
    result=run(path,600)
    assert result['declared_coverage_target_met'] is True
    assert result['incident_free_coverage_target_met'] is False
    assert result['operational_incidents_present'] is True
    assert result['sessions_with_quote_errors']==1
    assert result['quote_error_observations']==1
    assert 'QUOTE_ERRORS_RETAINED_IN_WINDOW' in result['review_reasons']


def test_coverage_target_does_not_hide_nonmanual_termination(tmp_path,monkeypatch):
    monkeypatch.setattr(trial,'MINIMUM_SECONDS',600)
    points=[(i,True) for i in range(0,601,5)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')],
        admissions=True)
    with closing(sqlite3.connect(path)) as db,db:
        last=json.loads(db.execute('SELECT last_json FROM sessions').fetchone()[0])
        last['reason']='EMERGENCY_STOP';db.execute('UPDATE sessions SET last_json=?',(evidence.canonical(last),))
    result=run(path,600)
    assert result['declared_coverage_target_met'] is True
    assert result['incident_free_coverage_target_met'] is False
    assert result['other_stopped_sessions']==1 and result['clean_manual_stop_sessions']==0
    assert 'SESSION_TERMINATION_REQUIRES_REVIEW' in result['review_reasons']


def test_missing_cycle_breaks_only_its_own_interval_with_exact_heads(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[
        ([(0,True),(5,True),(15,True,None,4),(20,True,None,5)],trial.PUBLIC,'STOPPED'),
        ([(2,True),(7,True),(12,True)],trial.PUBLIC,'STOPPED'),
        ([(11,True),(14,True),(16,True)],trial.INJECTED,'STOPPED')],admissions=True)
    before=path.read_bytes()
    result=run(path,20)
    # The second session extends [0,5] through 12. Only [15,20] remains
    # after the missing third cycle. Injected ticks cannot fill [12,15].
    assert result['declared_public_covered_seconds']=='17'
    assert result['uncovered_seconds']=='3' and result['uncovered_intervals']==1
    assert result['injected_observations']==3
    assert result['exchange_admission_incidents_in_window']==0
    assert result['event_trace_complete'] is False
    assert 'DURABLE_EVENT_TRACE_INCOMPLETE' in result['review_reasons']
    assert not result['incident_free_coverage_target_met']
    assert path.read_bytes()==before


@pytest.mark.parametrize('table',['forward_quote_heads','forward_exchange_admission_heads'])
def test_matching_counts_cannot_substitute_another_sessions_head(tmp_path,monkeypatch,table):
    path=database(tmp_path,monkeypatch,[
        ([(0,True),(5,True)],trial.PUBLIC,'STOPPED'),
        ([(2,True),(7,True)],trial.PUBLIC,'STOPPED')],admissions=True)
    assert run(path,7)['declared_public_covered_seconds']=='7'
    with closing(sqlite3.connect(path)) as db,db:
        db.execute(f'UPDATE {table} SET head=(SELECT head FROM {table} WHERE session=?) WHERE session=?',
            ('0000000000000002','0000000000000001'))
    before=path.read_bytes()
    with pytest.raises(ValueError):run(path,7)
    assert path.read_bytes()==before


def test_overlap_is_unioned_once_and_session_boundaries_never_bridged(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True),(10,True)],trial.PUBLIC,'STOPPED'),
        ([(5,True),(10,True),(15,True)],trial.PUBLIC,'STOPPED'), ([(20,True),(25,True)],trial.PUBLIC,'STOPPED')])
    result=run(path,30)
    assert result['declared_public_covered_seconds']=='15' and result['uncovered_seconds']=='15'
    assert result['uncovered_intervals']==2 and result['longest_uncovered_seconds']=='10'
    assert result['over_limit_coverage_gaps']==0 and result['over_limit_coverage_gap_seconds']=='0'


def test_intervals_clip_to_window_without_rounding_or_double_counting(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(-5,True),(5,True),(15,True)],trial.PUBLIC,'STOPPED')])
    result=run(path,10)
    assert result['declared_public_covered_seconds']=='10' and result['observations_in_window']==1
    with localcontext() as context:
        context.prec=4
        assert run(path,10)==result


@pytest.mark.parametrize('source',[trial.INJECTED,'UNKNOWN_DECLARED_SOURCE'])
def test_nonpublic_labels_never_count_as_public_coverage(tmp_path,monkeypatch,source):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True),(10,True)],source,'STOPPED')])
    result=run(path,10)
    assert result['declared_public_covered_seconds']=='0' and not result['declared_coverage_target_met']
    assert not result['source_attested']


def test_rejected_points_break_coverage_instead_of_bridging_outage(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,False),(10,True),(15,True)],trial.PUBLIC,'PAUSED')])
    result=run(path,15)
    assert result['declared_public_covered_seconds']=='5' and result['rejected_observations_in_window']==1
    assert result['nonstopped_or_cleanup_review_sessions']==1


@pytest.mark.parametrize('kind',['chain','policy','orphan','duplicate_json','regression','terminal_time',
    'terminal_state','terminal_count','terminal_session','terminal_policy','terminal_scope','terminal_clock',
    'terminal_quote_head','point_before_session','point_after_session','metadata_budget'])
def test_corrupt_or_incompatible_evidence_is_not_certified_or_repaired(tmp_path,monkeypatch,kind):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')])
    with closing(sqlite3.connect(path)) as db,db:
        if kind=='chain':db.execute("UPDATE forward_quotes SET digest='bad' WHERE cycle=1")
        elif kind=='policy':db.execute("UPDATE sessions SET policy_json='{}'")
        elif kind=='orphan':db.execute('DELETE FROM sessions')
        elif kind=='duplicate_json':
            payload=db.execute('SELECT payload FROM forward_quotes WHERE cycle=1').fetchone()[0]
            db.execute('UPDATE forward_quotes SET payload=? WHERE cycle=1',('{"cycle":999,'+payload[1:],))
        elif kind=='regression':
            db.execute('UPDATE sessions SET updated_at=started_at-1')
        elif kind=='terminal_time':
            last=json.loads(db.execute('SELECT last_json FROM sessions').fetchone()[0])
            last['at']+=1;db.execute('UPDATE sessions SET last_json=?',(evidence.canonical(last),))
        elif kind=='terminal_state':
            last=json.loads(db.execute('SELECT last_json FROM sessions').fetchone()[0])
            last['decision']='PAUSED';db.execute('UPDATE sessions SET counts_json=?,last_json=?',
                (evidence.canonical({'PAUSED':1}),evidence.canonical(last)))
        elif kind=='terminal_count':
            db.execute('UPDATE sessions SET counts_json=?',(evidence.canonical({}),))
        elif kind.startswith('terminal_'):
            last=json.loads(db.execute('SELECT last_json FROM sessions').fetchone()[0])
            field={'terminal_session':'session','terminal_policy':'policy_sha256',
                'terminal_scope':'simulation_only','terminal_clock':'clock_sample_valid',
                'terminal_quote_head':'quote_evidence_sha256'}[kind]
            last[field]=False if kind in ('terminal_scope','terminal_clock') else 'bad'
            db.execute('UPDATE sessions SET last_json=?',(evidence.canonical(last),))
        elif kind=='point_before_session':
            db.execute('UPDATE sessions SET started_at=started_at+1')
        elif kind=='point_after_session':
            last=json.loads(db.execute('SELECT last_json FROM sessions').fetchone()[0])
            last['at']-=1
            db.execute('UPDATE sessions SET updated_at=updated_at-1,last_json=?',(evidence.canonical(last),))
        else:db.execute('UPDATE sessions SET counts_json=?',(' '*65537,))
    before=path.read_bytes()
    with pytest.raises((ValueError,KeyError)):run(path)
    assert path.read_bytes()==before


def test_missing_history_and_invalid_window_never_initialize_paths(tmp_path):
    path=tmp_path/'missing'/'history.db'
    with pytest.raises(OSError):run(path)
    with pytest.raises(ValueError):trial.review(path,after=AFTER,until=AFTER)
    with pytest.raises(ValueError):trial.review(path,after=AFTER,until=until(8*86400))
    assert not path.parent.exists()


def test_explicit_cli_emits_private_diagnostics_and_fixed_failure(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.INJECTED,'STOPPED')])
    env={**os.environ,'NEXUS_PORTABLE_DATA':str(tmp_path/'unused')}
    command=[sys.executable,'-m','nexus.forward_trial_review','--history',str(path),'--after',AFTER,'--until',until(60)]
    result=subprocess.run(command,env=env,capture_output=True,text=True,timeout=10)
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout)['injected_observations']==2 and not (tmp_path/'unused').exists()
    path.write_bytes(b'private corrupt fixture')
    result=subprocess.run(command,env=env,capture_output=True,text=True,timeout=10)
    assert result.returncode==2 and result.stdout.strip()=='FORWARD_TRIAL_REVIEW_FAILED' and not result.stderr


def test_read_contention_is_bounded_redacted_and_recovers(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')])
    expected=run(path);before=path.read_bytes()
    monkeypatch.setattr(trial,'DB_BUSY_TIMEOUT_MS',50)
    with sqlite3.connect(path) as blocker:
        blocker.execute('BEGIN EXCLUSIVE')
        with pytest.raises(ValueError,match=r'^FORWARD_TRIAL_REVIEW_FAILED$'):run(path)
    assert path.read_bytes()==before and run(path)==expected


def test_path_replacement_before_snapshot_open_is_rejected(tmp_path,monkeypatch):
    path=database(tmp_path/'first',monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')])
    replacement=database(tmp_path/'second',monkeypatch,[([(0,True),(6,True)],trial.PUBLIC,'STOPPED')])
    original_connect=trial.sqlite3.connect;retired=tmp_path/'retired.sqlite3';changed=False
    def replace_then_connect(*args,**kwargs):
        nonlocal changed
        if not changed:
            changed=True;os.replace(path,retired);os.replace(replacement,path)
        return original_connect(*args,**kwargs)
    monkeypatch.setattr(trial.sqlite3,'connect',replace_then_connect)
    with pytest.raises(ValueError,match=r'^FORWARD_TRIAL_REVIEW_FAILED$'):run(path)
    assert changed and path.exists() and retired.exists()


def test_path_replacement_after_snapshot_close_is_rejected(tmp_path,monkeypatch):
    path=database(tmp_path/'first',monkeypatch,[([(0,True),(5,True)],trial.PUBLIC,'STOPPED')])
    replacement=database(tmp_path/'second',monkeypatch,[([(0,True),(6,True)],trial.PUBLIC,'STOPPED')])
    original_snapshot=trial._snapshot;retired=tmp_path/'retired.sqlite3'
    @contextmanager
    def replace_after_close(bound,stable_source):
        with original_snapshot(bound,stable_source) as db:yield db
        os.replace(path,retired);os.replace(replacement,path)
    monkeypatch.setattr(trial,'_snapshot',replace_after_close)
    with pytest.raises(ValueError,match=r'^FORWARD_TRIAL_REVIEW_FAILED$'):run(path)
    assert path.exists() and retired.exists()

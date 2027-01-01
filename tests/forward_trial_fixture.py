"""Synthetic SQLite chains shared by portable and pytest trial checks."""
from contextlib import closing
import hashlib
import json
import sqlite3

from nexus import (forward_evidence as evidence, forward_event_evidence as events,
    forward_trial_reconciliation as reconciliation)
from nexus.paper_forward import PaperForwardRunner
from nexus.paper_policy import admit
from nexus.forward_reconciliation_review import (modeled_execution_set_sha256,
    reconciliation_sha256,review_receipt)
from nexus import forward_sessions

START=1767225600  # 2026-01-01 UTC


def until(seconds):
    from datetime import datetime,timezone
    return datetime.fromtimestamp(START+seconds,timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def write_history(tmp_path,sessions,*,admissions=False):
    runner=PaperForwardRunner();policy=admit('btc_momentum_experiment_v1')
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
            counts: dict[str, int] = {}
            for record in records:counts[record['decision']]=counts.get(record['decision'],0)+1
            db.execute('INSERT INTO sessions VALUES (?,?,?,?,?,?,?)',(sid,first,last,state,evidence.canonical(policy),
                evidence.canonical(counts),evidence.canonical(terminal)))
            db.executemany('INSERT INTO forward_quotes VALUES (?,?,?,?,?)',rows)
            if rows:db.execute('INSERT INTO forward_quote_heads VALUES (?,?,?)',(sid,len(rows),previous))
            for record in records:events.append(db,record)
    return tmp_path/'paper_forward.sqlite3'


def rewrite_first_outcome_decision(path, decision, *, include_fill_digest=True,
                                   outcome_number=1):
    """Rewrite one local outcome coherently; this still is not reconciliation."""
    with closing(sqlite3.connect(path)) as db,db:
        rows=db.execute('SELECT session,sequence,payload FROM forward_events '
            'ORDER BY session,sequence').fetchall()
        previous: dict[str, str] = {}
        counts: dict[str, dict[str, int]] = {}
        changed=False;outcomes=0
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


def write_reconciliation_bundle(path,destination):
    """Create a privacy-safe local fixture equivalent to a stopped review."""
    with closing(sqlite3.connect(path)) as db:
        sid,started,updated,state,policy_raw,counts_raw,last_raw=db.execute(
            'SELECT id,started_at,updated_at,state,policy_json,counts_json,last_json '
            'FROM sessions').fetchone()
        policy,counts,last=forward_sessions.parse(started,updated,state,
            policy_raw,counts_raw,last_raw)
        quotes=evidence.review(db,sid);event_review=events.review(db,sid)
    points=event_review['points'];kind_counts: dict[str, int] = {}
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

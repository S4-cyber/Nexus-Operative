"""Pure per-session composition of forward, event, and order evidence.

The inputs are already replayed local records.  This module grants no source,
broker, account, market, or release authority; it only refuses inconsistent
local projections with fixed public reason codes.
"""
from collections import Counter
import hashlib
import json
import math
import re
from nexus import forward_sessions
from nexus.order_accounting import modeled_fill_sha256,no_fill_attempt_sha256


REASONS=frozenset((
    'DURABLE_EVENT_CHAIN_DISAGREEMENT',
    'DURABLE_EVENT_START_DISAGREEMENT',
    'DURABLE_EVENT_TAIL_DISAGREEMENT',
    'DURABLE_EVENT_COUNTER_DISAGREEMENT',
    'DURABLE_EVENT_TIME_OR_CYCLE_DISAGREEMENT',
    'DURABLE_EVENT_POLICY_DISAGREEMENT',
    'DURABLE_EVENT_LIFECYCLE_DISAGREEMENT',
    'DURABLE_EVENT_CLOCK_UNTRUSTED',
    'QUOTE_OUTCOME_BIJECTION_DISAGREEMENT',
    'DURABLE_ORDER_OUTCOME_DISAGREEMENT',
    'DURABLE_FILL_ATTEMPT_DIGEST_DISAGREEMENT',
    'DURABLE_NO_FILL_OUTCOME_DISAGREEMENT',
    'DURABLE_NO_FILL_ATTEMPT_DIGEST_DISAGREEMENT',
    'DURABLE_HALT_WITHOUT_INDEPENDENT_CUT_EVIDENCE',
    'INDEPENDENT_CUT_WITHOUT_DURABLE_HALT',
    'INDEPENDENT_CUT_EVIDENCE_UNSTABLE',
    'INDEPENDENT_CUT_REQUIRES_SESSION_REVIEW'))
RECEIPT_PROFILE='nexus.forward-session-review-receipt.v1'
MODELED_OUTCOME_PROFILE='nexus.forward-modeled-outcome.v1'
MODELED_EXECUTION_SET_PROFILE='nexus.forward-modeled-execution-set.v1'


def _sha(value):
    payload=json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def _clock(value):
    return type(value) in (int,float) and math.isfinite(value)


def is_modeled_outcome(point):
    """Select exactly the event identities committed by an execution set."""
    return (type(point) is dict and point.get('kind')=='OUTCOME' and
        type(point.get('record')) is dict and
        point['record'].get('decision') in ('BUY','SELL'))


def modeled_execution_set_sha256(event_points):
    """Commit to every modeled event without exporting private order terms."""
    if type(event_points) is not list:raise ValueError('FORWARD_MODELED_EXECUTION_SET_INVALID')
    executions=[];seen=set()
    for point in event_points:
        if type(point) is not dict or type(point.get('record')) is not dict:
            raise ValueError('FORWARD_MODELED_EXECUTION_SET_INVALID')
        record=point['record']
        if not is_modeled_outcome(point):
            continue
        sequence=point.get('sequence');cycle=record.get('cycle')
        side=record.get('decision');order_id=record.get('order_id')
        quote=record.get('quote_evidence_sha256');fill=record.get('modeled_fill_sha256')
        if (type(sequence) is not int or sequence<1 or sequence in seen or
                type(cycle) is not int or cycle<1 or type(side) is not str or
                type(order_id) is not str or not order_id or len(order_id)>256 or
                type(quote) is not str or re.fullmatch(r'[a-f0-9]{64}',quote) is None or
                type(fill) is not str or re.fullmatch(r'[a-f0-9]{64}',fill) is None):
            raise ValueError('FORWARD_MODELED_EXECUTION_SET_INVALID')
        seen.add(sequence)
        executions.append(dict(event_sequence=sequence,cycle=cycle,side=side,
            order_id=order_id,quote_evidence_sha256=quote,
            modeled_fill_sha256=fill))
    executions.sort(key=lambda item:(item['event_sequence'],item['cycle'],
        item['side'],item['order_id'],item['quote_evidence_sha256'],
        item['modeled_fill_sha256']))
    return _sha(dict(profile=MODELED_EXECUTION_SET_PROFILE,executions=executions))


def reconciliation_sha256(*,session,state,quote_head_sha256,event_head_sha256,
                          order_snapshot_sha256,final_order_snapshot_sha256,
                          cut_evidence,reasons,summary):
    """Rebuild the public reconciliation seal from its exact bounded fields."""
    fields=('events','lifecycle_events','outcome_events','scheduler_events',
        'quote_outcomes','modeled_order_outcomes','modeled_no_fill_outcomes',
        'event_trace_complete','quote_outcome_bijection',
        'durable_order_outcomes_reconciled','durable_fill_attempts_bound',
        'modeled_execution_set_sha256',
        'durable_no_fill_outcomes_reconciled','durable_no_fill_attempts_bound',
        'cut_evidence_stable','cut_binding_verified','independent_cut_observed',
        'latest_modeled_outcome_sha256')
    if (type(summary) is not dict or type(cut_evidence) is not dict or
            type(reasons) is not list or reasons!=sorted(set(reasons)) or
            any(field not in summary for field in fields)):
        raise ValueError('FORWARD_RECONCILIATION_SEAL_INPUT_INVALID')
    return _sha(dict(session=session,state=state,
        quote_head_sha256=quote_head_sha256,event_head_sha256=event_head_sha256,
        order_snapshot_sha256=order_snapshot_sha256,
        final_order_snapshot_sha256=final_order_snapshot_sha256,
        cut_evidence=cut_evidence,reasons=reasons,
        **{key:summary[key] for key in fields}))


def review_receipt(*,session,started_at,updated_at,state,policy,counts,last,
                   quotes,events,initial_order_snapshot,final_order_snapshot,
                   cut_evidence,journal_stable,portfolio_stable,
                   order_snapshot_stable,reasons):
    """Seal the complete cross-database review result without private rows."""
    if (type(session) is not str or re.fullmatch(r'[a-f0-9]{16}',session) is None or
            not _clock(started_at) or not _clock(updated_at) or updated_at<started_at or
            state not in ('RUNNING','PAUSED','STOPPED') or type(policy) is not dict or
            type(counts) is not dict or type(last) is not dict or type(quotes) is not dict or
            type(events) is not dict or type(initial_order_snapshot) is not dict or
            type(final_order_snapshot) is not dict or type(cut_evidence) is not dict or
            any(type(value) is not bool for value in
                (journal_stable,portfolio_stable,order_snapshot_stable)) or
            type(reasons) is not list or reasons!=sorted(set(reasons)) or len(reasons)>64 or
            any(type(reason) is not str or re.fullmatch(r'[A-Z0-9_]{1,128}',reason) is None
                for reason in reasons)):
        raise ValueError('FORWARD_REVIEW_RECEIPT_INPUT_INVALID')
    def digest(value,optional=False):
        if optional and value is None:return None
        if type(value) is not str or re.fullmatch(r'[a-f0-9]{64}',value) is None:
            raise ValueError('FORWARD_REVIEW_RECEIPT_INPUT_INVALID')
        return value
    initial=digest(initial_order_snapshot.get('snapshot_sha256'))
    final=digest(final_order_snapshot.get('snapshot_sha256'))
    reason_codes_sha256=_sha(reasons)
    session_summary_sha256=_sha(dict(session=session,started_at=started_at,
        updated_at=updated_at,state=state,policy=policy,counts=counts,last=last))
    receipt=dict(profile=RECEIPT_PROFILE,read_only=True,session=session,
        session_summary_sha256=session_summary_sha256,
        quote_head_sha256=digest(quotes.get('head_sha256'),optional=True),
        quote_observations=quotes.get('observations'),
        event_head_sha256=digest(events.get('head_sha256'),optional=True),
        event_records=events.get('events'),
        event_reconciliation_sha256=digest(events.get('reconciliation_sha256')),
        cut_state_before=cut_evidence.get('before_status'),
        cut_state_after=cut_evidence.get('after_status'),
        cut_requested_before=cut_evidence.get('requested_before'),
        cut_requested_after=cut_evidence.get('requested_after'),
        cut_binding_source=cut_evidence.get('binding_source'),
        cut_evidence_stable=cut_evidence.get('stable'),
        independent_cut_binding_verified=cut_evidence.get('binding_verified'),
        cut_record_sha256=digest(cut_evidence.get('record_sha256'),optional=True),
        initial_order_snapshot_sha256=initial,final_order_snapshot_sha256=final,
        journal_stable_during_review=journal_stable,
        portfolio_stable_during_review=portfolio_stable,
        order_snapshot_stable_during_review=order_snapshot_stable,
        halted_before=initial_order_snapshot.get('halted'),
        halted_after=final_order_snapshot.get('halted'),
        reason_codes_sha256=reason_codes_sha256,reason_count=len(reasons),
        local_consistency_ok=not reasons,live_orders_enabled=False,release_approved=False)
    if (type(receipt['quote_observations']) is not int or receipt['quote_observations']<0 or
            type(receipt['event_records']) is not int or receipt['event_records']<0 or
            receipt['cut_state_before'] not in ('CLEAR','CANONICAL_REQUESTED','PRESENT_UNVERIFIED') or
            receipt['cut_state_after'] not in ('CLEAR','CANONICAL_REQUESTED','PRESENT_UNVERIFIED') or
            type(receipt['cut_requested_before']) is not bool or
            type(receipt['cut_requested_after']) is not bool or
            receipt['cut_binding_source'] not in ('NONE','PROCESS_SIGNAL','CANONICAL_LATCH') or
            type(receipt['cut_evidence_stable']) is not bool or
            type(receipt['independent_cut_binding_verified']) is not bool or
            type(receipt['halted_before']) is not bool or
            type(receipt['halted_after']) is not bool):
        raise ValueError('FORWARD_REVIEW_RECEIPT_INPUT_INVALID')
    if ((receipt['cut_binding_source']=='NONE') !=
            (receipt['independent_cut_binding_verified'] is False) or
            receipt['independent_cut_binding_verified'] and not
                receipt['cut_evidence_stable'] or
            receipt['cut_binding_source']!='NONE' and not
                (receipt['cut_requested_before'] and receipt['cut_requested_after']) or
            receipt['cut_binding_source']=='CANONICAL_LATCH' and (
                receipt['cut_state_before']!='CANONICAL_REQUESTED' or
                receipt['cut_state_after']!='CANONICAL_REQUESTED' or
                receipt['cut_record_sha256'] is None) or
            receipt['cut_binding_source']!='CANONICAL_LATCH' and
                receipt['cut_record_sha256'] is not None):
        raise ValueError('FORWARD_REVIEW_RECEIPT_INPUT_INVALID')
    receipt['receipt_sha256']=_sha(receipt)
    return receipt


def reconcile(*,session,started_at,updated_at,state,policy,counts,last,quotes,events,
              order_snapshot,final_order_snapshot,cut_evidence):
    """Return a bounded public summary and fixed local-consistency reasons."""
    reasons=[]
    try:
        event_points=events['points'];quote_points=quotes['points']
        if (type(event_points) is not list or type(quote_points) is not list or
                type(policy) is not dict or type(counts) is not dict or
                type(last) is not dict or
                type(order_snapshot) is not dict or type(final_order_snapshot) is not dict or
                type(cut_evidence) is not dict):
            raise ValueError()
        if events.get('integrity_ok') is not True:
            reasons.append('DURABLE_EVENT_CHAIN_DISAGREEMENT')
        event_counts=Counter();kind_counts=Counter();outcomes={}
        previous_at=None;previous_cycle=-1
        for point in event_points:
            if type(point) is not dict or type(point.get('record')) is not dict:
                raise ValueError()
            record=point['record'];kind=point.get('kind')
            at=record.get('at');cycle=record.get('cycle')
            if (not _clock(at) or type(cycle) is not int or cycle<0 or
                    not started_at<=at<=updated_at or
                    previous_at is not None and at<previous_at or
                    cycle<previous_cycle):
                reasons.append('DURABLE_EVENT_TIME_OR_CYCLE_DISAGREEMENT')
            decision=record.get('decision')
            if type(decision) is not str or kind not in ('LIFECYCLE','OUTCOME','SCHEDULER'):
                raise ValueError()
            reasons.extend(forward_sessions.event_policy_binding_reasons(record,policy))
            event_counts[decision]+=1;kind_counts[kind]+=1
            if kind=='OUTCOME':outcomes.setdefault(cycle,[]).append(record)
            previous_at=at;previous_cycle=cycle
        if (not event_points or event_points[0]['record'].get('decision')!='START' or
                event_points[0]['record'].get('cycle')!=0):
            reasons.append('DURABLE_EVENT_START_DISAGREEMENT')
        if not event_points or event_points[-1]['record']!=last:
            reasons.append('DURABLE_EVENT_TAIL_DISAGREEMENT')
        if dict(event_counts)!=counts:
            reasons.append('DURABLE_EVENT_COUNTER_DISAGREEMENT')
        lifecycle=forward_sessions.event_lifecycle_review(
            event_points,started_at,state)
        reasons.extend(lifecycle['reasons'])

        quote_outcomes=0
        for point in quote_points:
            cycle=point.get('cycle') if type(point) is dict else None
            digest=point.get('_digest') if type(point) is dict else None
            # Normal quote review exposes no digest on the parsed point.  The
            # caller supplies the retained row digest in this private field on
            # a detached review copy; it is removed from the public response.
            matched=outcomes.pop(cycle,[]) if type(cycle) is int else []
            if (len(matched)!=1 or type(digest) is not str or
                    matched[0].get('quote_evidence_sha256')!=digest):
                reasons.append('QUOTE_OUTCOME_BIJECTION_DISAGREEMENT')
            else:quote_outcomes+=1
        if any(outcomes.values()):
            reasons.append('QUOTE_OUTCOME_BIJECTION_DISAGREEMENT')

        durable=[];durable_sources={};durable_no_fills=[]
        for item in order_snapshot.get('orders',[]):
            if type(item) is not dict or type(item.get('order')) is not dict or type(item.get('quote_events')) is not list:
                raise ValueError()
            order=item['order'];oid=order.get('id');side=order.get('side')
            if type(oid) is not str or side not in ('BUY','SELL'):raise ValueError()
            for execution in item['quote_events']:
                if type(execution) is not dict:raise ValueError()
                cycle=execution.get('evidence_cycle')
                if (type(cycle) is not int or cycle<1 or
                        execution.get('evidence_session')!=session or
                        type(execution.get('evidence_quote_sha256')) is not str or
                        re.fullmatch(r'[a-f0-9]{64}',
                            execution['evidence_quote_sha256']) is None):
                    raise ValueError()
                fill=dict(order_id=oid,side=side,**execution)
                fill_digest=modeled_fill_sha256(fill)
                key=(cycle,side,oid,fill_digest)
                durable.append(key);durable_sources.setdefault(key,[]).append(fill)
            no_fills=item.get('no_fill_events',[])
            if type(no_fills) is not list:raise ValueError()
            for attempt in no_fills:
                if type(attempt) is not dict:raise ValueError()
                cycle=attempt.get('evidence_cycle');attempt_oid=attempt.get('order_id')
                reason=attempt.get('reason');quote_sha256=attempt.get('evidence_quote_sha256')
                if (type(cycle) is not int or cycle<1 or attempt_oid!=oid or
                        attempt.get('side')!=side or reason!='ORDER_EXPIRED_WITHOUT_FILL' or
                        type(attempt.get('event_id')) is not str or
                        type(attempt.get('sequence')) is not int or attempt['sequence']<1 or
                        type(quote_sha256) is not str or
                        re.fullmatch(r'[a-f0-9]{64}',quote_sha256) is None):
                    raise ValueError()
                durable_no_fills.append((cycle,attempt_oid,reason,quote_sha256,
                    no_fill_attempt_sha256(attempt)))
        recorded=[]
        for point in event_points:
            record=point['record']
            if is_modeled_outcome(point):
                recorded.append((record.get('cycle'),record.get('decision'),
                    record.get('order_id'),record.get('modeled_fill_sha256'),
                    point.get('sequence'),record))
        recorded_keys=[item[:4] for item in recorded]
        order_outcomes_ok=(Counter(item[:3] for item in recorded_keys)==
            Counter(item[:3] for item in durable))
        if not order_outcomes_ok:reasons.append('DURABLE_ORDER_OUTCOME_DISAGREEMENT')
        fill_attempts_bound=Counter(recorded_keys)==Counter(durable)
        if not fill_attempts_bound:
            reasons.append('DURABLE_FILL_ATTEMPT_DIGEST_DISAGREEMENT')
        modeled_sources=[]
        if fill_attempts_bound:
            for cycle,side,order_id,fill_digest,event_sequence,record in recorded:
                candidates=durable_sources.get((cycle,side,order_id,fill_digest),[])
                if len(candidates)!=1 or type(event_sequence) is not int:
                    reasons.append('DURABLE_FILL_ATTEMPT_DIGEST_DISAGREEMENT')
                    modeled_sources=[];break
                fill=candidates[0]
                modeled_sources.append(dict(profile=MODELED_OUTCOME_PROFILE,
                    session=session,cycle=cycle,product=record.get('product'),side=side,
                    order_id=order_id,event_id=fill.get('event_id'),
                    sequence=fill.get('sequence'),event_sequence=event_sequence,
                    quote_evidence_sha256=record.get('quote_evidence_sha256'),
                    modeled_fill=fill,modeled_fill_sha256=fill_digest))
        latest_modeled_outcome=(max(modeled_sources,key=lambda item:(
            item['cycle'],item['event_sequence'],item['order_id'],item['event_id']))
            if modeled_sources else None)
        latest_modeled_outcome_sha256=(
            _sha(latest_modeled_outcome) if latest_modeled_outcome is not None else None)
        modeled_set_sha256=modeled_execution_set_sha256(event_points)
        recorded_no_fills=[]
        for point in event_points:
            record=point['record']
            if (point.get('kind')=='OUTCOME' and record.get('decision')=='VETO' and
                    record.get('reason')=='ORDER_EXPIRED_WITHOUT_FILL'):
                recorded_no_fills.append((record.get('cycle'),record.get('order_id'),
                    record.get('reason'),record.get('quote_evidence_sha256'),
                    record.get('no_fill_attempt_sha256')))
        no_fill_outcomes_ok=(Counter(item[:4] for item in recorded_no_fills)==
            Counter(item[:4] for item in durable_no_fills))
        if not no_fill_outcomes_ok:
            reasons.append('DURABLE_NO_FILL_OUTCOME_DISAGREEMENT')
        no_fill_attempts_bound=Counter(recorded_no_fills)==Counter(durable_no_fills)
        if not no_fill_attempts_bound:
            reasons.append('DURABLE_NO_FILL_ATTEMPT_DIGEST_DISAGREEMENT')

        before=cut_evidence.get('before_status');after=cut_evidence.get('after_status')
        cut_stable=cut_evidence.get('stable');cut_binding=cut_evidence.get('binding_verified')
        requested_before=cut_evidence.get('requested_before')
        requested_after=cut_evidence.get('requested_after')
        binding_source=cut_evidence.get('binding_source')
        if (before not in ('CLEAR','CANONICAL_REQUESTED','PRESENT_UNVERIFIED') or
                after not in ('CLEAR','CANONICAL_REQUESTED','PRESENT_UNVERIFIED') or
                type(cut_stable) is not bool or type(cut_binding) is not bool or
                type(requested_before) is not bool or type(requested_after) is not bool or
                binding_source not in ('NONE','PROCESS_SIGNAL','CANONICAL_LATCH')):
            raise ValueError()
        halted=order_snapshot.get('halted') is True
        final_halted=final_order_snapshot.get('halted') is True
        cut_present=requested_before or requested_after
        if cut_present and not cut_stable:
            reasons.append('INDEPENDENT_CUT_EVIDENCE_UNSTABLE')
        if cut_binding and not (halted and final_halted):
            reasons.append('INDEPENDENT_CUT_WITHOUT_DURABLE_HALT')
        if state=='RUNNING' and (halted or final_halted) and not cut_binding:
            reasons.append('DURABLE_HALT_WITHOUT_INDEPENDENT_CUT_EVIDENCE')
        independent_cut=(state=='RUNNING' and halted and final_halted and cut_binding)
        if independent_cut:reasons.append('INDEPENDENT_CUT_REQUIRES_SESSION_REVIEW')
        trace_ok=not any(reason in reasons for reason in (
            'DURABLE_EVENT_CHAIN_DISAGREEMENT','DURABLE_EVENT_START_DISAGREEMENT',
            'DURABLE_EVENT_TAIL_DISAGREEMENT','DURABLE_EVENT_COUNTER_DISAGREEMENT',
            'DURABLE_EVENT_TIME_OR_CYCLE_DISAGREEMENT',
            'DURABLE_EVENT_POLICY_DISAGREEMENT',
            'DURABLE_EVENT_LIFECYCLE_DISAGREEMENT',
            'DURABLE_EVENT_CLOCK_UNTRUSTED',
            'QUOTE_OUTCOME_BIJECTION_DISAGREEMENT'))
        summary=dict(read_only=True,events=len(event_points),
            head_sha256=events.get('head_sha256'),
            lifecycle_events=kind_counts['LIFECYCLE'],
            outcome_events=kind_counts['OUTCOME'],
            scheduler_events=kind_counts['SCHEDULER'],
            quote_outcomes=quote_outcomes,
            modeled_order_outcomes=len(recorded),
            modeled_no_fill_outcomes=len(recorded_no_fills),
            event_trace_complete=trace_ok,
            quote_outcome_bijection='QUOTE_OUTCOME_BIJECTION_DISAGREEMENT' not in reasons,
            durable_order_outcomes_reconciled=order_outcomes_ok,
            durable_fill_attempts_bound=fill_attempts_bound,
            modeled_execution_set_sha256=modeled_set_sha256,
            durable_no_fill_outcomes_reconciled=no_fill_outcomes_ok,
            durable_no_fill_attempts_bound=no_fill_attempts_bound,
            cut_state_before=before,cut_state_after=after,
            cut_requested_before=requested_before,cut_requested_after=requested_after,
            cut_binding_source=binding_source,
            cut_evidence_stable=cut_stable,cut_binding_verified=cut_binding,
            independent_cut_observed=independent_cut,
            latest_modeled_outcome=latest_modeled_outcome,
            latest_modeled_outcome_sha256=latest_modeled_outcome_sha256)
        summary['reconciliation_sha256']=reconciliation_sha256(
            session=session,state=state,quote_head_sha256=quotes.get('head_sha256'),
            event_head_sha256=events.get('head_sha256'),
            order_snapshot_sha256=order_snapshot.get('snapshot_sha256'),
            final_order_snapshot_sha256=final_order_snapshot.get('snapshot_sha256'),
            cut_evidence=cut_evidence,reasons=sorted(set(reasons)),summary=summary)
        summary['integrity_ok']=not reasons
        return summary,sorted(set(reasons))
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        summary=dict(read_only=True,events=0,head_sha256=None,lifecycle_events=0,
            outcome_events=0,scheduler_events=0,quote_outcomes=0,
            modeled_order_outcomes=0,modeled_no_fill_outcomes=0,event_trace_complete=False,
            quote_outcome_bijection=False,durable_order_outcomes_reconciled=False,
            durable_fill_attempts_bound=False,
            modeled_execution_set_sha256=_sha(dict(
                profile=MODELED_EXECUTION_SET_PROFILE,executions=[])),
            durable_no_fill_outcomes_reconciled=False,
            durable_no_fill_attempts_bound=False,
            cut_state_before='PRESENT_UNVERIFIED',cut_state_after='PRESENT_UNVERIFIED',
            cut_requested_before=True,cut_requested_after=True,cut_binding_source='NONE',
            cut_evidence_stable=False,cut_binding_verified=False,
            independent_cut_observed=False,latest_modeled_outcome=None,
            latest_modeled_outcome_sha256=None,reconciliation_sha256=_sha(dict(
                session=session,state=state,invalid=True)),integrity_ok=False)
        return summary,['DURABLE_EVENT_CHAIN_DISAGREEMENT']

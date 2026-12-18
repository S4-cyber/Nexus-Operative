"""Validation for diagnostic session records; never repairs retained evidence."""
import json
import math
import re


def event(raw):
    value=json.loads(raw)
    if not isinstance(value,dict) or not isinstance(value.get('decision'),str) or not isinstance(value.get('reason'),str):
        raise ValueError('INVALID_FORWARD_SESSION_METADATA')
    stamp=value.get('at')
    if type(stamp) not in (int,float) or not math.isfinite(stamp):
        raise ValueError('INVALID_FORWARD_SESSION_METADATA')
    return value


def parse(started,updated,state,policy_raw,counts_raw,last_raw):
    policy=json.loads(policy_raw);counts=json.loads(counts_raw)
    times=(started,updated)
    valid_times=all(type(v) in (int,float) and math.isfinite(v) for v in times)
    if not valid_times or updated<started or state not in ('RUNNING','PAUSED','STOPPED'):
        raise ValueError('INVALID_FORWARD_SESSION_METADATA')
    if not isinstance(counts,dict) or any(not isinstance(k,str) or type(v) is not int or v<0 for k,v in counts.items()):
        raise ValueError('INVALID_FORWARD_SESSION_METADATA')
    if not isinstance(policy,dict) or not isinstance(policy.get('policy_sha256'),str):
        raise ValueError('INVALID_FORWARD_SESSION_METADATA')
    last=event(last_raw)
    decision=last['decision']
    if (last['at']!=updated or counts.get(decision,0)<1 or
            (state=='STOPPED' and decision!='STOP') or
            (state=='PAUSED' and decision!='PAUSED') or
            (state=='RUNNING' and decision in ('STOP','PAUSED'))):
        raise ValueError('INVALID_FORWARD_SESSION_METADATA')
    return policy,counts,last


def event_policy_binding_reasons(record,policy):
    """Bind one retained event to the admitted session policy exactly."""
    record_fields=(record.get('product'),record.get('policy_id'),
        record.get('policy_sha256')) if type(record) is dict else ()
    policy_fields=(policy.get('product'),policy.get('id'),
        policy.get('policy_sha256')) if type(policy) is dict else ()
    if (len(record_fields)!=3 or len(policy_fields)!=3 or
            any(type(value) is not str or not value for value in
                (*record_fields,*policy_fields)) or
            re.fullmatch(r'[a-f0-9]{64}',record_fields[2]) is None or
            re.fullmatch(r'[a-f0-9]{64}',policy_fields[2]) is None or
            record.get('policy_id')!=policy.get('id') or
            record.get('policy_sha256')!=policy.get('policy_sha256') or
            record.get('product')!=policy.get('product')):
        return ['DURABLE_EVENT_POLICY_DISAGREEMENT']
    return []


def event_lifecycle_review(points,started_at,state):
    """Replay retained lifecycle invariants without granting action authority.

    The runner admits one cycle-zero START and, after a terminal PAUSED or
    STOP, only identical terminal acknowledgements.  Readers must replay the
    same progression so a coherently rehashed impossible history cannot earn
    reconciliation or incident-free coverage credit.
    """
    reasons=[];invalid=[];terminal=None
    if (type(points) is not list or not points or
            type(started_at) not in (int,float) or not math.isfinite(started_at) or
            state not in ('RUNNING','PAUSED','STOPPED')):
        return dict(reasons=['DURABLE_EVENT_LIFECYCLE_DISAGREEMENT'],
            invalid_sequences=[])
    for index,point in enumerate(points,1):
        sequence=point.get('sequence') if type(point) is dict else None
        record=point.get('record') if type(point) is dict else None
        if type(sequence) is not int or sequence<1 or type(record) is not dict:
            reasons.append('DURABLE_EVENT_LIFECYCLE_DISAGREEMENT')
            if type(sequence) is int and sequence>=1:invalid.append(sequence)
            continue
        decision=record.get('decision')
        if record.get('clock_sample_valid') is not True:
            reasons.append('DURABLE_EVENT_CLOCK_UNTRUSTED');invalid.append(sequence)
        lifecycle_ok=True
        if index==1:
            lifecycle_ok=(decision=='START' and record.get('cycle')==0 and
                record.get('quote_evidence_sha256') is None and
                record.get('at')==started_at)
        elif decision=='START':
            lifecycle_ok=False
        elif terminal is not None and decision!=terminal:
            lifecycle_ok=False
        if not lifecycle_ok:
            reasons.append('DURABLE_EVENT_LIFECYCLE_DISAGREEMENT')
            invalid.append(sequence)
        if terminal is None and decision in ('PAUSED','STOP'):
            terminal=decision
    expected={'RUNNING':None,'PAUSED':'PAUSED','STOPPED':'STOP'}[state]
    if terminal!=expected:
        reasons.append('DURABLE_EVENT_LIFECYCLE_DISAGREEMENT')
        sequence=points[-1].get('sequence') if type(points[-1]) is dict else None
        if type(sequence) is int and sequence>=1:invalid.append(sequence)
    return dict(reasons=sorted(set(reasons)),
        invalid_sequences=sorted(set(invalid)))


def binding_reasons(last,state,session,policy,quote_head,observations,last_quote_cycle,parent_quote_head=None):
    """Return fixed local-consistency reasons; never repairs retained metadata."""
    reasons=[]
    if last.get('session')!=session:
        reasons.append('TERMINAL_EVENT_SESSION_DISAGREEMENT')
    if event_policy_binding_reasons(last,policy):
        reasons.append('TERMINAL_EVENT_POLICY_DISAGREEMENT')
    if last.get('simulation_only') is not True:
        reasons.append('TERMINAL_EVENT_SCOPE_DISAGREEMENT')
    if last.get('clock_sample_valid') is not True:
        reasons.append('TERMINAL_EVENT_CLOCK_UNTRUSTED')
    cycle=last.get('cycle')
    if type(cycle) is not int or cycle<0:
        reasons.append('TERMINAL_EVENT_CYCLE_DISAGREEMENT')
    elif observations:
        if (state=='STOPPED' and cycle!=last_quote_cycle) or (state=='RUNNING' and cycle not in (last_quote_cycle,last_quote_cycle-1)) or (state=='PAUSED' and cycle<last_quote_cycle):
            reasons.append('TERMINAL_EVENT_CYCLE_DISAGREEMENT')
    elif state!='PAUSED' and cycle!=0:
        reasons.append('TERMINAL_EVENT_CYCLE_DISAGREEMENT')
    observed=last.get('quote_evidence_sha256')
    if observations:
        if state=='PAUSED':valid=observed in (None,quote_head)
        elif state=='RUNNING':
            expected=quote_head if cycle==last_quote_cycle else parent_quote_head if cycle==last_quote_cycle-1 else None
            valid=observed==expected
        else:valid=observed==quote_head
        if not valid:
            reasons.append('TERMINAL_EVENT_QUOTE_HEAD_DISAGREEMENT')
    elif observed is not None:
        reasons.append('TERMINAL_EVENT_QUOTE_HEAD_DISAGREEMENT')
    return sorted(set(reasons))

"""Exact paired account/activity response review; private and offline."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from nexus import paper_response_bundle_review as subject
from nexus.paper_read_pacing import PaperReadPacing
from nexus.broker_activity_store import BrokerActivityStore


def snapshot(root):
    return sorted((str(path.relative_to(root)),path.read_bytes())
        for path in Path(root).rglob('*') if path.is_file())


def command(options):
    args=[]
    mapping=(('pacing','pacing_path'),('activity-store','activity_store_path'),
        ('expected-account','expected_account_id'),
        ('expected-pacing-head','expected_pacing_head'),
        ('expected-activity-head','expected_activity_head'),
        ('account-session-head','account_session_head'),
        ('account-before','account_before_path'),('positions','positions_path'),
        ('orders','orders_path'),('account-after','account_after_path'),
        ('account-observation','account_observation_path'),
        ('activity-session-head','activity_session_head'),
        ('activity-account-before','activity_account_before_path'),
        ('activity-account-after','activity_account_after_path'))
    for flag,key in mapping:args.extend(('--'+flag,str(options[key])))
    for path in options['activity_page_paths']:args.extend(('--activity-page',str(path)))
    return args


@pytest.mark.parametrize('two_pages',[False,True])
def test_exact_adjacent_response_bundle_replays_without_writes(tmp_path,two_pages):
    options=subject._fixture(tmp_path,two_pages=two_pages);before=snapshot(tmp_path)
    result=subject.review(**options)
    assert result['mode']==subject.MODE and result['status']=='REVIEW_REQUIRED'
    assert result['response_bodies']==7+int(two_pages) and result['activity_pages']==1+int(two_pages)
    assert result['exact_response_bytes_match'] and result['account_normalization_replayed']
    assert result['account_observation_replayed'] and result['activity_normalization_replayed']
    assert result['activity_observation_replayed'] and result['activity_receipt_replayed']
    assert result['sessions_adjacent'] and result['activity_session_is_current_tail']
    assert result['bounded_adjacent_session_start_gap']
    assert result['adjacent_session_start_gap_seconds']==60
    assert result['adjacent_session_start_gap_limit_seconds']==300
    assert result['component_session_timing_envelopes_match']
    assert result['adjacent_account_fields_match']
    assert result['overlapping_order_identities_match']
    assert result['overlapping_order_identities']==1
    assert result['overlapping_order_progress_monotonic']
    assert result['overlapping_order_progressions']==1
    assert len(result['overlapping_order_progress_sha256'])==64
    assert result['overlapping_order_fill_deltas_bound']
    assert result['retained_fill_limit_prices_checked']
    assert result['activity_only_order_average_limit_prices_checked']
    assert result['complete_activity_only_fill_averages_checked']
    assert result['unobserved_activity_fill_average_limits_checked']
    assert result['activity_only_fill_order_update_bounds_checked']
    assert result['retained_fill_type_remainders_checked']
    assert result['retained_activity_fill_deltas_checked']
    assert result['retained_activity_order_fill_semantics_bound']
    assert result['activity_only_orders_fill_semantics_bound']==0
    assert result['activity_only_fills_semantics_bound']==0
    assert len(result['retained_activity_order_fill_semantics_sha256'])==64
    assert result['overlapping_order_fill_deltas']==1
    assert result['overlapping_order_fill_delta_activities']==1
    assert len(result['overlapping_order_fill_delta_sha256'])==64
    assert result['overlapping_order_fill_activities_partitioned']
    assert result['overlapping_order_historical_fill_activities']==0
    assert result['overlapping_order_retained_fill_activities']==1
    assert len(result['overlapping_order_fill_partition_sha256'])==64
    assert result['reported_fee_references_consistent']
    assert result['reported_fee_reference_links']==int(two_pages)
    assert result['reported_fee_exact_timestamp_chronology_checked']
    assert result['reported_fee_exact_timestamp_capture_upper_bound_checked']
    assert result['retained_fee_exact_timestamp_capture_upper_bound_checked']
    assert result['retained_order_update_capture_upper_bound_checked']
    assert result['reported_account_order_update_capture_upper_bound_checked']
    assert result['retained_order_update_collection_start_upper_bound_checked']
    assert result['retained_fill_timestamp_capture_upper_bound_checked']
    assert result['retained_exact_activity_capture_upper_bound_checked']
    assert result['retained_fill_timestamp_page_receipt_upper_bound_checked']
    assert result['retained_fee_exact_timestamp_page_receipt_upper_bound_checked']
    assert result['retained_exact_activity_page_receipt_upper_bound_checked']
    assert result['retained_activity_order_snapshots']==1
    assert result['reported_account_order_snapshots']==1
    assert result['retained_fill_records']==1
    assert result['page_receipt_bounded_fill_records']==1
    assert result['page_receipt_bounded_fee_exact_timestamp_records']==0
    assert result['page_receipt_temporally_unverified_fee_date_records']==100*int(two_pages)
    assert result['reported_fee_timestamped_links']==0
    assert result['reported_fee_date_only_links']==int(two_pages)
    assert result['retained_fee_records']==100*int(two_pages)
    assert result['retained_fee_timestamped_records']==0
    assert result['retained_fee_date_only_records']==100*int(two_pages)
    assert result['unreferenced_fee_records']==99*int(two_pages)
    assert result['unreferenced_fee_timestamped_records']==0
    assert result['unreferenced_fee_date_only_records']==99*int(two_pages)
    assert len(result['reported_fee_reference_sha256'])==64
    assert len(result['reported_open_order_identity_sha256'])==64
    assert len(result['activity_order_identity_sha256'])==64
    assert len(result['adjacent_account_fields_sha256'])==64
    assert result['journals_rechecked_unchanged'] and result['admission_reserved'] is False
    assert result['private_file_set_rechecked_unchanged']
    assert result['semantic_reader_failures_rechecked']
    assert all(result[flag] is False for flag in subject.FLAGS)
    assert result==subject.review(**options) and snapshot(tmp_path)==before


def test_changed_component_bytes_stale_heads_and_cross_component_alias_fail_closed(tmp_path):
    options=subject._fixture(tmp_path);page=options['activity_page_paths'][0]
    page.write_bytes(page.read_bytes()+b' ')
    with pytest.raises(ValueError,match='RESPONSE_DIGEST_DISAGREEMENT'):
        subject.review(**options)
    options=subject._fixture(tmp_path/'second')
    with pytest.raises(ValueError,match='PACING_HEAD_CHANGED'):
        subject.review(**dict(options,expected_pacing_head='f'*64))
    with pytest.raises(ValueError,match='ACTIVITY_HEAD_CHANGED'):
        subject.review(**dict(options,expected_activity_head='f'*64))
    with pytest.raises(ValueError,match='DISTINCT_PATHS_REQUIRED'):
        subject.review(**dict(options,
            activity_account_before_path=options['account_before_path']))


def test_bundle_requires_immediate_current_tail_pair(tmp_path):
    options=subject._fixture(tmp_path)
    gate=PaperReadPacing(options['pacing_path'],options['expected_account_id'])
    with gate.ownership() as owner:
        token=gate.begin(admission=lambda:1792454401,ownership=owner,operation='ACCOUNT_INVENTORY')
        gate.finish(token,admission=lambda:1792454402,status_code=401,ownership=owner,
            receipt=dict(operation='ACCOUNT_INVENTORY',request_kinds=['ACCOUNT'],
                request_sha256=['a'*64],response_sha256=[]))
    with pytest.raises(ValueError,match='SESSION_SEQUENCE_INVALID'):
        subject.review(**dict(options,expected_pacing_head=gate.inspect()['head_sha256']))


def test_bundle_rejects_adjacent_normalized_account_field_discontinuity(tmp_path):
    options=subject._fixture(tmp_path,activity_account_cash='999')
    with pytest.raises(ValueError,match='ADJACENT_ACCOUNT_FIELDS_CHANGED'):
        subject.review(**options)


def test_bundle_rejects_cross_response_order_identity_conflict(tmp_path):
    options=subject._fixture(tmp_path,account_order_client_id='different_client')
    with pytest.raises(ValueError,match='CROSS_RESPONSE_ORDER_IDENTITY_CHANGED'):
        subject.review(**options)


def test_bundle_rejects_date_only_fee_before_referenced_fill_calendar_day():
    fill = dict(kind='FILL', activity_id='fill-1',
        broker_order_id='order-1', occurred_at='2026-10-18T12:00:00+00:00')
    fee = dict(kind='FEE', activity_id='fee-1', asset='USD', amount='1',
        reported_date='2026-10-17', order_reference='order-1',
        unverified_execution_reference='fill-1')
    with pytest.raises(ValueError,
            match='CROSS_RESPONSE_FEE_DATE_PRECEDES_FILL'):
        subject._reported_fee_reference_links(
            [fill, fee], [fill], 1792400400)


@pytest.mark.parametrize('account_changes,activity_changes,fill_changes,include_fill,code',[
    ({},{'updated_at':'2026-10-17T17:59:58+00:00'},{},True,'ORDER_UPDATE_TIME_REGRESSION'),
    ({'updated_at':'2026-10-17T18:00:01Z'},{},{},True,'ORDER_UPDATE_TIME_CONFLICT'),
    ({'filled_qty':'0.5','filled_avg_price':'99','status':'partially_filled'},
        {'filled_quantity':'0.4','average_fill_price':'100','status':'partially_filled'},
        {'qty':'0.4','cum_qty':'0.4','leaves_qty':'0.6'},True,'ORDER_FILL_REGRESSION'),
    ({'filled_qty':'0.5','filled_avg_price':'99','status':'partially_filled'},
        {'filled_quantity':'0.5','average_fill_price':'100','status':'partially_filled'},
        {'qty':'0.5','cum_qty':'0.5','leaves_qty':'0.5'},True,'ORDER_FILL_CORRECTION'),
    ({'status':'pending_cancel'},{'status':'new','filled_quantity':'0','average_fill_price':None},
        {},False,'ORDER_STATUS_REGRESSION'),
])
def test_bundle_rejects_cross_response_order_progress_regressions(
        tmp_path,account_changes,activity_changes,fill_changes,include_fill,code):
    options=subject._fixture(tmp_path,account_order_changes=account_changes,
        activity_order_changes=activity_changes,activity_fill_changes=fill_changes,
        activity_include_fill=include_fill)
    with pytest.raises(ValueError,match=code):subject.review(**options)


def test_bundle_binds_partial_fill_delta_and_weighted_average(tmp_path):
    options=subject._fixture(tmp_path,
        account_order_changes={'filled_qty':'0.5','filled_avg_price':'99',
            'status':'partially_filled'},
        activity_order_changes={'filled_quantity':'1','average_fill_price':'100',
            'status':'filled'},
        activity_fill_changes={'qty':'0.5','cum_qty':'1','leaves_qty':'0',
            'price':'101'})
    result=subject.review(**options)
    assert result['overlapping_order_fill_deltas_bound']
    assert result['overlapping_order_fill_deltas']==1
    assert result['overlapping_order_fill_delta_activities']==1


def test_bundle_rejects_filled_status_below_exact_requested_quantity(tmp_path):
    options=subject._fixture(tmp_path,
        account_order_changes={'filled_qty':'0.5','filled_avg_price':'99',
            'status':'partially_filled'},
        activity_order_changes={'status':'filled','filled_quantity':'0.5',
            'average_fill_price':'99'},activity_include_fill=False)
    with pytest.raises(ValueError,match='FILLED_QUANTITY_DISAGREEMENT'):
        subject.review(**options)


def test_bundle_rejects_complete_quantity_without_filled_status(tmp_path):
    options=subject._fixture(tmp_path,
        account_order_changes={'filled_qty':'0.5','filled_avg_price':'99',
            'status':'partially_filled'},
        activity_order_changes={'status':'partially_filled','filled_quantity':'1',
            'average_fill_price':'100'},
        activity_fill_changes={'qty':'0.5','cum_qty':'1','leaves_qty':'0',
            'price':'101'})
    with pytest.raises(ValueError,match='COMPLETION_STATUS_DISAGREEMENT'):
        subject.review(**options)


def test_bundle_rejects_changed_activity_requested_quantity(tmp_path):
    options=subject._fixture(tmp_path,
        activity_order_changes={'requested_quantity':'2'})
    with pytest.raises(ValueError,match='REQUESTED_QUANTITY_CHANGED'):
        subject.review(**options)


def test_bundle_rejects_changed_activity_limit_price(tmp_path):
    options=subject._fixture(tmp_path,
        activity_order_changes={'limit_price':'102'})
    with pytest.raises(ValueError,match='LIMIT_PRICE_CHANGED'):
        subject.review(**options)


def test_bundle_rejects_individual_fill_worse_than_limit_with_compliant_average(tmp_path):
    options=subject._fixture(tmp_path,
        activity_order_changes={'status':'filled','filled_quantity':'1',
            'average_fill_price':'101'},
        activity_fill_changes={'type':'partial_fill','qty':'0.5','cum_qty':'0.5',
            'leaves_qty':'0.5','price':'100',
            'transaction_time':'2026-10-17T18:00:00Z'},
        activity_extra_fill_changes={'type':'fill','qty':'0.5','cum_qty':'1',
            'leaves_qty':'0','price':'102',
            'transaction_time':'2026-10-17T18:00:01Z'})
    with pytest.raises(ValueError,match='FILL_LIMIT_PRICE_DISAGREEMENT'):
        subject.review(**options)


def test_bundle_rejects_individual_sell_fill_below_limit_with_compliant_average(tmp_path):
    options=subject._fixture(tmp_path,account_order_changes={'side':'sell'},
        activity_order_changes={'side':'sell','status':'filled','filled_quantity':'1',
            'average_fill_price':'101'},
        activity_fill_changes={'side':'sell','type':'partial_fill','qty':'0.5',
            'cum_qty':'0.5','leaves_qty':'0.5','price':'102',
            'transaction_time':'2026-10-17T18:00:00Z'},
        activity_extra_fill_changes={'side':'sell','type':'fill','qty':'0.5',
            'cum_qty':'1','leaves_qty':'0','price':'100',
            'transaction_time':'2026-10-17T18:00:01Z'})
    with pytest.raises(ValueError,match='FILL_LIMIT_PRICE_DISAGREEMENT'):
        subject.review(**options)


@pytest.mark.parametrize('fill_changes',[
    {'type':'partial_fill','qty':'1','cum_qty':'1','leaves_qty':'0','price':'100'},
    {'type':'fill','qty':'0.25','cum_qty':'0.5','leaves_qty':'0.5','price':'100'},
])
def test_bundle_rejects_fill_type_remainder_disagreement(tmp_path,fill_changes):
    if fill_changes['type']=='partial_fill':
        order_changes={}
        activity_changes={}
    else:
        order_changes={'filled_qty':'0.25','filled_avg_price':'100',
            'status':'partially_filled'}
        activity_changes={'status':'partially_filled','filled_quantity':'0.5',
            'average_fill_price':'100'}
    options=subject._fixture(tmp_path,account_order_changes=order_changes,
        activity_order_changes=activity_changes,activity_fill_changes=fill_changes)
    with pytest.raises(ValueError,match='FILL_TYPE_REMAINDER_DISAGREEMENT'):
        subject.review(**options)


@pytest.mark.parametrize('activity_changes,fill_changes,code',[
    ({'status':'filled','filled_quantity':'0.5','average_fill_price':'100'},
        {'type':'partial_fill','qty':'0.5','cum_qty':'0.5','leaves_qty':'0.5'},
        'RETAINED_ACTIVITY_ORDER_FILLED_QUANTITY_DISAGREEMENT'),
    ({'status':'partially_filled','filled_quantity':'0.5','average_fill_price':'100'},
        {'type':'fill','qty':'0.5','cum_qty':'0.5','leaves_qty':'0.5'},
        'RETAINED_ACTIVITY_ORDER_FILL_TYPE_REMAINDER_DISAGREEMENT'),
    ({'status':'filled','filled_quantity':'1','average_fill_price':'102'},
        {'type':'fill','qty':'1','cum_qty':'1','leaves_qty':'0','price':'102'},
        'RETAINED_ACTIVITY_ORDER_FILL_LIMIT_PRICE_DISAGREEMENT'),
])
def test_bundle_rejects_activity_only_order_fill_semantic_disagreement(
        tmp_path,activity_changes,fill_changes,code):
    options=subject._fixture(tmp_path,account_order_client_id='other_client',
        account_order_changes={'id':'01234567-89ab-cdef-0123-456789abcde9'},
        activity_order_changes=activity_changes,activity_fill_changes=fill_changes)
    with pytest.raises(ValueError,match=code):
        subject.review(**options)


def test_bundle_rejects_activity_only_adjacent_fill_chain_gap(tmp_path):
    options=subject._fixture(tmp_path,account_order_client_id='other_client',
        account_order_changes={'id':'01234567-89ab-cdef-0123-456789abcde9'},
        activity_order_changes={'status':'filled','filled_quantity':'1',
            'average_fill_price':'100'},
        activity_fill_changes={'type':'partial_fill','qty':'0.5','cum_qty':'0.5',
            'leaves_qty':'0.5','price':'100',
            'transaction_time':'2026-10-17T18:00:00Z'},
        activity_extra_fill_changes={'type':'fill','qty':'0.25','cum_qty':'1',
            'leaves_qty':'0','price':'100',
            'transaction_time':'2026-10-17T18:00:01Z'})
    with pytest.raises(ValueError,match='RETAINED_ACTIVITY_ORDER_FILL_CHAIN_GAP'):
        subject.review(**options)


def test_bundle_rejects_activity_only_fill_after_order_update(tmp_path):
    options=subject._fixture(tmp_path,account_order_client_id='other_client',
        account_order_changes={'id':'01234567-89ab-cdef-0123-456789abcde9'},
        activity_fill_changes={'transaction_time':'2026-10-17T18:00:02Z'})
    with pytest.raises(ValueError,
            match='RETAINED_ACTIVITY_ORDER_FILL_AFTER_ORDER_UPDATE'):
        subject.review(**options)


def test_bundle_allows_unobserved_activity_only_history_before_first_fill(tmp_path):
    options=subject._fixture(tmp_path,account_order_client_id='other_client',
        account_order_changes={'id':'01234567-89ab-cdef-0123-456789abcde9'},
        activity_order_changes={'status':'filled','filled_quantity':'1',
            'average_fill_price':'100'},
        activity_fill_changes={'type':'partial_fill','qty':'0.25','cum_qty':'0.5',
            'leaves_qty':'0.5','price':'100',
            'transaction_time':'2026-10-17T18:00:00Z'},
        activity_extra_fill_changes={'type':'fill','qty':'0.5','cum_qty':'1',
            'leaves_qty':'0','price':'100',
            'transaction_time':'2026-10-17T18:00:01Z'})
    result=subject.review(**options)
    assert result['retained_activity_fill_deltas_checked']
    assert result['activity_only_orders_fill_semantics_bound']==1
    assert result['activity_only_fills_semantics_bound']==2


def test_bundle_rejects_activity_only_average_outside_buy_limit_with_unknown_prefix(
        tmp_path):
    options=subject._fixture(tmp_path,account_order_client_id='other_client',
        account_order_changes={'id':'01234567-89ab-cdef-0123-456789abcde9'},
        activity_order_changes={'status':'partially_filled','filled_quantity':'0.5',
            'average_fill_price':'102'},
        activity_fill_changes={'type':'partial_fill','qty':'0.25','cum_qty':'0.5',
            'leaves_qty':'0.5','price':'100'})
    with pytest.raises(ValueError,
            match='RETAINED_ACTIVITY_ORDER_AVERAGE_LIMIT_PRICE_DISAGREEMENT'):
        subject.review(**options)


def test_bundle_rejects_complete_activity_only_fill_average_disagreement(tmp_path):
    options=subject._fixture(tmp_path,account_order_client_id='other_client',
        account_order_changes={'id':'01234567-89ab-cdef-0123-456789abcde9'},
        activity_order_changes={'status':'filled','filled_quantity':'1',
            'average_fill_price':'99'},
        activity_fill_changes={'type':'fill','qty':'1','cum_qty':'1',
            'leaves_qty':'0','price':'100'})
    with pytest.raises(ValueError,
            match='RETAINED_ACTIVITY_ORDER_FILL_AVERAGE_DISAGREEMENT'):
        subject.review(**options)


@pytest.mark.parametrize('side,average,retained_price',[
    ('buy','90','78'),
    ('sell','112','124'),
])
def test_bundle_rejects_activity_only_unobserved_average_outside_limit(
        tmp_path,side,average,retained_price):
    options=subject._fixture(tmp_path,account_order_client_id='other_client',
        account_order_changes={'id':'01234567-89ab-cdef-0123-456789abcde9',
            'side':side},
        activity_order_changes={'side':side,'status':'filled','filled_quantity':'1',
            'average_fill_price':average},
        activity_fill_changes={'side':side,'type':'fill','qty':'0.5','cum_qty':'1',
            'leaves_qty':'0','price':retained_price})
    with pytest.raises(ValueError,
            match='RETAINED_ACTIVITY_ORDER_UNOBSERVED_FILL_AVERAGE_LIMIT_PRICE_DISAGREEMENT'):
        subject.review(**options)


def test_bundle_rejects_nonpositive_activity_only_unobserved_notional(tmp_path):
    options=subject._fixture(tmp_path,account_order_client_id='other_client',
        account_order_changes={'id':'01234567-89ab-cdef-0123-456789abcde9'},
        activity_order_changes={'status':'filled','filled_quantity':'1',
            'average_fill_price':'50'},
        activity_fill_changes={'type':'fill','qty':'0.5','cum_qty':'1',
            'leaves_qty':'0','price':'100'})
    with pytest.raises(ValueError,
            match='RETAINED_ACTIVITY_ORDER_UNOBSERVED_FILL_AVERAGE_INVALID'):
        subject.review(**options)


def test_bundle_partitions_retained_historical_fill_at_earlier_update(tmp_path):
    options=subject._fixture(tmp_path,
        account_order_changes={'filled_qty':'0.5','filled_avg_price':'99',
            'status':'partially_filled'},
        activity_order_changes={'filled_quantity':'0.5','average_fill_price':'99',
            'status':'partially_filled'},
        activity_fill_changes={'type':'partial_fill','qty':'0.5','cum_qty':'0.5','leaves_qty':'0.5',
            'price':'99','transaction_time':'2026-10-17T17:59:59Z'})
    result=subject.review(**options)
    assert result['overlapping_order_fill_activities_partitioned']
    assert result['overlapping_order_historical_fill_activities']==1
    assert result['overlapping_order_fill_delta_activities']==0
    assert result['overlapping_order_retained_fill_activities']==1


@pytest.mark.parametrize('transaction_time',[
    '2026-10-17T18:00:00Z','2026-10-17T18:00:02Z'])
def test_bundle_rejects_late_historical_fill_activity(tmp_path,transaction_time):
    options=subject._fixture(tmp_path,
        account_order_changes={'filled_qty':'0.5','filled_avg_price':'99',
            'status':'partially_filled'},
        activity_order_changes={'filled_quantity':'0.5','average_fill_price':'99',
            'status':'partially_filled'},
        activity_fill_changes={'qty':'0.5','cum_qty':'0.5','leaves_qty':'0.5',
            'price':'99','transaction_time':transaction_time})
    with pytest.raises(ValueError,match='FILL_ACTIVITY_LATE_HISTORICAL'):
        subject.review(**options)


def test_bundle_rejects_repeated_cumulative_fill_state(tmp_path):
    options=subject._fixture(tmp_path,
        activity_fill_changes={'qty':'0.5','cum_qty':'0.5','leaves_qty':'0.5',
            'transaction_time':'2026-10-17T18:00:00Z'},
        activity_extra_fill_changes={'qty':'0.5','cum_qty':'0.5','leaves_qty':'0.5',
            'transaction_time':'2026-10-17T18:00:01Z'})
    with pytest.raises(ValueError,match='FILL_ACTIVITY_CUMULATIVE_CONFLICT'):
        subject.review(**options)


def test_bundle_rejects_cumulative_fill_time_regression(tmp_path):
    options=subject._fixture(tmp_path,
        activity_fill_changes={'qty':'0.5','cum_qty':'0.5','leaves_qty':'0.5',
            'transaction_time':'2026-10-17T18:00:01Z'},
        activity_extra_fill_changes={'qty':'0.5','cum_qty':'1','leaves_qty':'0',
            'transaction_time':'2026-10-17T18:00:00Z'})
    with pytest.raises(ValueError,match='FILL_ACTIVITY_TIME_REGRESSION'):
        subject.review(**options)


def test_bundle_rejects_cumulative_fill_remaining_quantity_conflict(tmp_path):
    options=subject._fixture(tmp_path,
        activity_fill_changes={'qty':'0.5','cum_qty':'0.5','leaves_qty':'0.5',
            'transaction_time':'2026-10-17T18:00:00Z'},
        activity_extra_fill_changes={'qty':'0.5','cum_qty':'1','leaves_qty':'0.5',
            'transaction_time':'2026-10-17T18:00:01Z'})
    with pytest.raises(ValueError,match='FILL_ACTIVITY_REMAINING_CONFLICT'):
        subject.review(**options)


def test_bundle_rejects_fill_requested_quantity_disagreement(tmp_path):
    options=subject._fixture(tmp_path,activity_fill_changes={'leaves_qty':'1'})
    with pytest.raises(ValueError,match='FILL_ACTIVITY_REQUESTED_QUANTITY_DISAGREEMENT'):
        subject.review(**options)


@pytest.mark.parametrize('fill_changes,include_fill,code',[
    ({},False,'FILL_ACTIVITY_MISSING'),
    ({'qty':'0.5','cum_qty':'1','leaves_qty':'0.5'},True,'FILL_ACTIVITY_GAP'),
    ({'qty':'0.5','cum_qty':'0.5','leaves_qty':'0.5'},True,'FILL_ACTIVITY_INCOMPLETE'),
    ({'transaction_time':'2026-10-17T17:59:58Z'},True,'FILL_ACTIVITY_TIME'),
    ({'price':'99'},True,'FILL_AVERAGE_DISAGREEMENT'),
])
def test_bundle_rejects_unbound_order_fill_delta(tmp_path,fill_changes,include_fill,code):
    options=subject._fixture(tmp_path,activity_fill_changes=fill_changes,
        activity_include_fill=include_fill)
    with pytest.raises(ValueError,match=code):subject.review(**options)


@pytest.mark.parametrize('changes,code',[
    ({'execution_id':'20261017180000000::11234567-89ab-cdef-0123-999999999999'},
        'FEE_EXECUTION_REFERENCE_UNKNOWN'),
    ({'order_id':'01234567-89ab-cdef-0123-456789abcde2'},
        'FEE_ORDER_REFERENCE_UNKNOWN'),
    ({'execution_id':None},'FEE_REFERENCE_PARTIAL'),
])
def test_bundle_rejects_inconsistent_reported_fee_reference_pair(tmp_path,changes,code):
    options=subject._fixture(tmp_path,two_pages=True,activity_fee_changes=changes)
    with pytest.raises(ValueError,match=code):subject.review(**options)


@pytest.mark.parametrize('reported_at',[
    '2026-10-17T18:00:00Z','2026-10-17T18:00:00.999999999Z'])
def test_bundle_rejects_exact_fee_timestamp_before_referenced_fill(tmp_path,reported_at):
    options=subject._fixture(tmp_path,two_pages=True,
        activity_fee_changes={'date':reported_at})
    with pytest.raises(ValueError,match='FEE_TIMESTAMP_PRECEDES_FILL'):
        subject.review(**options)


@pytest.mark.parametrize('reported_at',[
    '2026-10-17T18:00:01Z','2026-10-19T00:00:00Z'])
def test_bundle_accepts_exact_fee_timestamp_inside_capture_bounds(tmp_path,reported_at):
    options=subject._fixture(tmp_path,two_pages=True,
        activity_fee_changes={'date':reported_at})
    result=subject.review(**options)
    assert result['reported_fee_timestamped_links']==1
    assert result['reported_fee_date_only_links']==0
    assert result['reported_fee_exact_timestamp_chronology_checked']
    assert result['reported_fee_exact_timestamp_capture_upper_bound_checked']


@pytest.mark.parametrize('reported_at',[
    '2026-10-19T00:00:00.000000001Z','2026-10-20T00:00:00Z'])
def test_bundle_rejects_exact_fee_timestamp_after_retained_capture(tmp_path,reported_at):
    options=subject._fixture(tmp_path,two_pages=True,
        activity_fee_changes={'date':reported_at})
    with pytest.raises(ValueError,match='FEE_TIMESTAMP_AFTER_CAPTURE'):
        subject.review(**options)


@pytest.mark.parametrize('reported_at,timestamped,date_only',[
    ('2026-10-19T00:00:00Z',1,0),('2026-10-18',0,1)])
def test_bundle_bounds_unreferenced_fee_capture_without_inventing_link(
        tmp_path,reported_at,timestamped,date_only):
    options=subject._fixture(tmp_path,two_pages=True,
        activity_fee_changes={'order_id':None,'execution_id':None,'date':reported_at})
    result=subject.review(**options)
    assert result['retained_fee_exact_timestamp_capture_upper_bound_checked']
    assert result['reported_fee_reference_links']==0
    assert result['reported_fee_timestamped_links']==0
    assert result['reported_fee_date_only_links']==0
    assert result['retained_fee_records']==100
    assert result['retained_fee_timestamped_records']==timestamped
    assert result['retained_fee_date_only_records']==99+date_only
    assert result['unreferenced_fee_records']==100
    assert result['unreferenced_fee_timestamped_records']==timestamped
    assert result['unreferenced_fee_date_only_records']==99+date_only
    assert not result['fee_execution_links_verified']


def test_bundle_rejects_unreferenced_exact_fee_timestamp_after_capture(tmp_path):
    options=subject._fixture(tmp_path,two_pages=True,activity_fee_changes={
        'order_id':None,'execution_id':None,
        'date':'2026-10-19T00:00:00.000000001Z'})
    with pytest.raises(ValueError,match='FEE_TIMESTAMP_AFTER_CAPTURE'):
        subject.review(**options)


def test_bundle_rejects_retained_order_update_after_capture(tmp_path):
    options=subject._fixture(tmp_path,activity_order_changes={
        'updated_at':'2026-10-19T00:00:00.000000001Z'})
    with pytest.raises(ValueError,match='ORDER_UPDATE_AFTER_CAPTURE'):
        subject.review(**options)


def test_bundle_rejects_account_order_update_after_its_read_capture(tmp_path):
    options=subject._fixture(tmp_path,
        account_order_changes={'updated_at':'2026-10-18T23:59:00.000000001Z'},
        activity_order_changes={'updated_at':'2026-10-19T00:00:00Z'},
        activity_fill_changes={'transaction_time':'2026-10-19T00:00:00Z'})
    with pytest.raises(ValueError,match='ACCOUNT_ORDER_UPDATE_AFTER_CAPTURE'):
        subject.review(**options)


def test_bundle_accepts_account_order_update_at_read_capture_boundary(tmp_path):
    options=subject._fixture(tmp_path,
        account_order_changes={'updated_at':'2026-10-18T23:59:00Z'},
        activity_order_changes={'updated_at':'2026-10-19T00:00:00Z'},
        activity_fill_changes={'transaction_time':'2026-10-19T00:00:00Z'})
    result=subject.review(**options)
    assert result['reported_account_order_snapshots']==1
    assert result['reported_account_order_update_capture_upper_bound_checked']


def test_bundle_rejects_observation_changed_after_component_review(tmp_path,monkeypatch):
    options=subject._fixture(tmp_path)
    original=subject.account_review.review
    def changed_after_review(**review_options):
        result=original(**review_options)
        path=review_options['observation_path']
        path.write_bytes(path.read_bytes()+b'\n')
        return result
    monkeypatch.setattr(subject.account_review,'review',changed_after_review)
    with pytest.raises(ValueError,match='PAPER_RESPONSE_BUNDLE_REVIEW_FILE_SET_CHANGED'):
        subject.review(**options)


@pytest.mark.parametrize('target',[
    'pacing_path','activity_store_path','account_before_path','positions_path',
    'orders_path','account_after_path','account_observation_path',
    'activity_account_before_path','activity_page_0','activity_page_1',
    'activity_account_after_path'])
def test_bundle_rechecks_maximum_private_set_when_component_reader_mutates_then_fails(
        tmp_path,monkeypatch,target):
    options=subject._fixture(tmp_path,two_pages=True)
    if target.startswith('activity_page_'):
        path=options['activity_page_paths'][int(target[-1])]
    else:path=options[target]
    def mutate_then_fail(**kwargs):
        path.write_bytes(path.read_bytes()+b'\n')
        raise ValueError('INNER_FAILURE')
    monkeypatch.setattr(subject.account_review,'review',mutate_then_fail)
    with pytest.raises(ValueError,match='PAPER_RESPONSE_BUNDLE_REVIEW_FILE_SET_CHANGED'):
        subject.review(**options)


def test_bundle_rechecks_private_set_when_late_semantic_reader_mutates_then_fails(
        tmp_path,monkeypatch):
    options=subject._fixture(tmp_path,two_pages=True)
    path=options['activity_account_after_path']
    def mutate_then_fail(*args,**kwargs):
        path.write_bytes(path.read_bytes()+b'\n')
        raise ValueError('INNER_FAILURE')
    monkeypatch.setattr(subject,'_retained_activity_page_capture_scope',mutate_then_fail)
    with pytest.raises(ValueError,match='PAPER_RESPONSE_BUNDLE_REVIEW_FILE_SET_CHANGED'):
        subject.review(**options)


@pytest.mark.parametrize('target',['pacing','activity'])
def test_bundle_store_retarget_is_refused_at_outer_boundary(tmp_path,monkeypatch,target):
    options=subject._fixture(tmp_path)
    if target=='pacing':
        original=PaperReadPacing.inspect
        def retarget(self):
            result=original(self);self.path=options['account_before_path'];return result
        monkeypatch.setattr(PaperReadPacing,'inspect',retarget)
    else:
        original=BrokerActivityStore.inspect
        def retarget(self):
            result=original(self);self.path=options['account_before_path'];return result
        monkeypatch.setattr(BrokerActivityStore,'inspect',retarget)
    with pytest.raises(ValueError,match='PAPER_RESPONSE_BUNDLE_REVIEW_STORE_BINDING_CHANGED'):
        subject.review(**options)


def test_bundle_rejects_frozen_order_update_after_collection_start(tmp_path):
    options=subject._fixture(tmp_path,
        activity_response_time_offsets=(0,0,2,3),
        activity_order_changes={'updated_at':'2026-10-19T00:00:01Z'},
        activity_fill_changes={'transaction_time':'2026-10-19T00:00:00Z'})
    with pytest.raises(ValueError,match='ORDER_UPDATE_AFTER_COLLECTION_START'):
        subject.review(**options)


def test_bundle_rejects_retained_fill_timestamp_after_capture(tmp_path):
    options=subject._fixture(tmp_path,
        activity_order_changes={'updated_at':'2026-10-19T00:00:00Z'},
        activity_fill_changes={'transaction_time':'2026-10-19T00:00:00.000000001Z'})
    with pytest.raises(ValueError,match='FILL_TIMESTAMP_AFTER_CAPTURE'):
        subject.review(**options)


def test_bundle_accepts_retained_order_and_fill_at_capture_boundary(tmp_path):
    options=subject._fixture(tmp_path,
        activity_order_changes={'updated_at':'2026-10-19T00:00:00Z'},
        activity_fill_changes={'transaction_time':'2026-10-19T00:00:00Z'})
    result=subject.review(**options)
    assert result['retained_activity_order_snapshots']==1
    assert result['retained_fill_records']==1
    assert result['retained_exact_activity_capture_upper_bound_checked']
    assert result['retained_order_update_collection_start_upper_bound_checked']


def test_page_scope_rejects_fill_timestamp_after_its_first_page_receipt():
    records=[dict(activity_id='fill-1',kind='FILL',
        occurred_at='2026-10-19T00:00:02Z')]
    pages=[dict(received_at='1792368001',activity_ids=['fill-1'])]
    with pytest.raises(ValueError,match='FILL_TIMESTAMP_AFTER_PAGE_RECEIPT'):
        subject._retained_activity_page_capture_scope(records,pages)


def test_bundle_rejects_fee_timestamp_after_its_first_page_receipt(tmp_path):
    options=subject._fixture(tmp_path,two_pages=True,
        activity_response_time_offsets=(0,0,1,3,4),
        activity_fee_changes={'date':'2026-10-19T00:00:02Z'})
    with pytest.raises(ValueError,match='FEE_TIMESTAMP_AFTER_PAGE_RECEIPT'):
        subject.review(**options)


def test_bundle_accepts_exact_activity_at_first_page_receipt_boundary(tmp_path):
    options=subject._fixture(tmp_path,two_pages=True,
        activity_response_time_offsets=(0,0,0,3,4),
        activity_order_changes={'updated_at':'2026-10-19T00:00:00Z'},
        activity_fill_changes={'transaction_time':'2026-10-19T00:00:00Z'},
        activity_fee_changes={'date':'2026-10-19T00:00:00Z'})
    result=subject.review(**options)
    assert result['page_receipt_bounded_fill_records']==1
    assert result['page_receipt_bounded_fee_exact_timestamp_records']==1
    assert result['page_receipt_temporally_unverified_fee_date_records']==99
    assert result['retained_exact_activity_page_receipt_upper_bound_checked']


def test_page_receipt_scope_keeps_earliest_duplicate_activity_bound():
    records=[dict(activity_id='fill-1',kind='FILL',
        occurred_at='2026-10-19T00:00:02Z')]
    pages=[dict(received_at='1792368001',activity_ids=['fill-1']),
        dict(received_at='1792368003',activity_ids=['fill-1'])]
    with pytest.raises(ValueError,match='FILL_TIMESTAMP_AFTER_PAGE_RECEIPT'):
        subject._retained_activity_page_capture_scope(records,pages)


def test_bundle_rejects_adjacent_sessions_outside_bounded_start_gap(tmp_path):
    options=subject._fixture(tmp_path,activity_wall_clock=1792368241)
    with pytest.raises(ValueError,match='ADJACENT_SESSION_GAP_EXCEEDED'):
        subject.review(**options)


@pytest.mark.parametrize('component,times',[
    ('account',(1792367939,1792367939)),
    ('activity',(1792368001,1792368001)),
])
def test_bundle_rejects_observation_outside_paced_session_envelope(tmp_path,component,times):
    options=subject._fixture(tmp_path)
    subject._retime_fixture_pacing(options,**{component+'_times':times})
    with pytest.raises(ValueError,match='SESSION_TIMING_DISAGREEMENT'):
        subject.review(**options)


def test_timing_negative_control_closes_rewrite_connection(tmp_path,monkeypatch):
    options=subject._fixture(tmp_path);connections=[]
    original=subject.sqlite3.connect
    class TrackedConnection(subject.sqlite3.Connection):
        closed=False
        def close(self):
            self.closed=True
            return super().close()
    def tracked(*args,**kwargs):
        connection=original(*args,**dict(kwargs,factory=TrackedConnection))
        connections.append(connection)
        return connection
    monkeypatch.setattr(subject.sqlite3,'connect',tracked)
    subject._retime_fixture_pacing(options,account_times=(1792367939,1792367939))
    assert len(connections)==1 and connections[0].closed is True


def test_component_authority_promotion_is_refused(tmp_path,monkeypatch):
    options=subject._fixture(tmp_path);original=subject.activity_review.review
    def promoted(**kwargs):
        result=original(**kwargs);result['ready_for_routing']=True;return result
    monkeypatch.setattr(subject.activity_review,'review',promoted)
    with pytest.raises(ValueError,match='COMPONENT_DISAGREEMENT'):
        subject.review(**options)


def test_fixture_report_makes_outer_file_set_guarantee_release_visible():
    result=subject.fixture_report()
    assert set(result)==subject.PUBLIC_FIXTURE_KEYS
    assert result['passed']
    assert result['full_private_file_set_rechecked']
    assert result['semantic_reader_failures_rechecked']
    assert result['semantic_reader_mutation_rejected']
    assert all(result[flag] is False for flag in subject.FLAGS)


def test_cli_is_network_vault_silent_and_failure_output_is_fixed(tmp_path):
    options=subject._fixture(tmp_path);before=snapshot(tmp_path)
    script='''
import sys
from nexus import paper_credentials
from nexus.paper_response_bundle_review import main
def denied():raise RuntimeError("VAULT_DENIED")
def audit(event,args):
 if event in ("socket.connect","socket.bind"):raise RuntimeError("NETWORK_DENIED")
paper_credentials._vault=denied;sys.addaudithook(audit)
raise SystemExit(main())
'''
    child=subprocess.run([sys.executable,'-c',script,*command(options)],cwd=Path(__file__).parents[1],
        env=dict(os.environ),capture_output=True,text=True,timeout=30)
    assert child.returncode==0 and not child.stderr
    result=json.loads(child.stdout);assert result['mode']==subject.MODE
    assert snapshot(tmp_path)==before
    options['positions_path'].write_text('[]',encoding='utf-8')
    child=subprocess.run([sys.executable,'-m','nexus.paper_response_bundle_review',*command(options)],
        cwd=Path(__file__).parents[1],env=dict(os.environ),capture_output=True,text=True,timeout=30)
    assert child.returncode==2 and child.stdout=='PAPER_RESPONSE_BUNDLE_REVIEW_FAILED\n'
    assert not child.stderr and str(tmp_path) not in child.stdout

"""Original IOC terms versus explicit retained REST fills; all inputs injected."""
import json
import subprocess
import sys
from decimal import Decimal
import pytest
from nexus import broker_request_activity_review as module
from nexus.broker_request_journal import BrokerRequestJournal, ZERO
from nexus.broker_activity_store import BrokerActivityStore
from test_broker_request_journal import ACCOUNT
from test_alpaca_paper_contract import plan,response

START='2026-10-17T00:00:00Z';END='2026-10-18T00:00:00Z'


def stores(tmp_path,side='BUY',prices=('98','100'),leaves=('1','0'),*,
        submission_admission=None,pre_submission_observation=None,
        request_intermediate_average=None,
        request_intermediate_updated_at=None):
    j=BrokerRequestJournal(tmp_path/'requests.sqlite3',ACCOUNT);s=BrokerActivityStore(tmp_path/'activities.sqlite3',ACCOUNT)
    p=plan(side,limit_price='100' if side=='BUY' else '98');j.prepare(p)
    if submission_admission is None:
        j.mark_submission_uncertain('nx_fixture')
    else:
        j.begin_submission_checked('nx_fixture',expected_head=j.recovery()['head_sha256'],
            expected_payload_sha256=p['payload_sha256'],admission=lambda:submission_admission)
    if pre_submission_observation is not None:
        j.observe('nx_fixture',response(1,side=side.lower(),
            limit_price=p['payload']['limit_price'],status='new',filled_qty='0',
            filled_avg_price=None,updated_at=pre_submission_observation))
    if request_intermediate_average is not None:
        j.observe('nx_fixture',response(1,side=side.lower(),
            limit_price=p['payload']['limit_price'],status='partially_filled',
            filled_qty='1',filled_avg_price=request_intermediate_average,
            **({} if request_intermediate_updated_at is None else
                {'updated_at':request_intermediate_updated_at})))
    avg=str((Decimal(prices[0])+Decimal(prices[1]))/2)
    raw=response(2,side=side.lower(),limit_price=p['payload']['limit_price'],status='filled',filled_qty='2',filled_avg_price=avg)
    j.observe('nx_fixture',raw);order=j.recovery()['requests'][0]['snapshot']
    rows=[dict(id='20261017180000000::'+f'01234567-89ab-cdef-0123-{i:012d}',activity_type='FILL',order_id=raw['id'],symbol='BTCUSD',
        side=side.lower(),type='partial_fill' if i==1 else 'fill',qty='1',price=prices[i-1],cum_qty=str(i),leaves_qty=leaves[i-1],
        transaction_time=f'2026-10-17T18:00:0{i}Z',description='PRIVATE_DESCRIPTION') for i in (1,2)]
    s.retain(rows,[order],after=START,until=END);return j,s,rows,order


def review(j,s,**overrides):
    r=module.review(j,s,expected_request_head=overrides.get('request',j.recovery()['head_sha256']),expected_activity_head=overrides.get('activity',s.inspect()['head_sha256']))
    assert r['read_only'] and r['status']=='REVIEW_REQUIRED'
    assert all(r[k] is False for k in module.FLAGS)
    return r


@pytest.mark.parametrize('side',['BUY','SELL'])
def test_explicit_fills_agree_without_writes_or_coverage_authority(tmp_path,side):
    j,s,_,_=stores(tmp_path,side);before={p.name:p.read_bytes() for p in tmp_path.iterdir()}
    r=review(j,s);assert r['local_request_activity_agreement'] and r['agreement_blockers']==[]
    assert r['request_reviews'][0]['explicit_fill_count']==2 and r['request_reviews'][0]['explicit_fill_quantity']=='2'
    assert 'FEE_LINK_AND_TIMING_UNVERIFIED' in r['review_reasons'] and 'PRIVATE' not in json.dumps(r)
    assert before=={p.name:p.read_bytes() for p in tmp_path.iterdir()}


@pytest.mark.parametrize('side',['BUY','SELL'])
def test_acceptable_average_cannot_hide_an_individual_limit_violation(tmp_path,side):
    j,s,_,_=stores(tmp_path,side,prices=('85','113'))
    assert s.review()['review_reasons']==['ACTIVITY_COVERAGE_UNVERIFIED','FEE_LINK_AND_TIMING_UNVERIFIED']
    r=review(j,s);assert not r['local_request_activity_agreement']
    assert r['agreement_blockers']==['INDIVIDUAL_FILL_LIMIT_DISAGREEMENT']


def test_intermediate_snapshot_notional_conflict_blocks_request_agreement(tmp_path):
    j, s, _, order = stores(tmp_path)
    intermediate = dict(
        order, status='partially_filled', filled_quantity='1',
        average_fill_price='97', updated_at='2026-10-17T18:00:01+00:00')
    s.retain([], [intermediate], after=START, until=END)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    result = review(j, s)
    assert not result['local_request_activity_agreement']
    assert result['agreement_blockers'] == [
        'MERGED_ACTIVITY_NORMALIZATION_UNAVAILABLE',
        'SNAPSHOT_CUMULATIVE_FILL_AVERAGE_DISAGREEMENT']
    assert result['broker_account_reconciled'] is False
    assert before == {path.name: path.read_bytes() for path in tmp_path.iterdir()}


@pytest.mark.parametrize(('average','blockers'),[
    ('97',['REQUEST_SNAPSHOT_CUMULATIVE_FILL_AVERAGE_DISAGREEMENT']),
    ('98',[]),
])
def test_intermediate_request_snapshot_average_is_bound_to_explicit_fill_prefix(
        tmp_path, average, blockers):
    journal, activity, _, _ = stores(
        tmp_path, request_intermediate_average=average)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}

    result = review(journal, activity)

    assert result['agreement_blockers'] == blockers
    assert result['local_request_activity_agreement'] is (not blockers)
    assert before == {path.name: path.read_bytes() for path in tmp_path.iterdir()}


def test_intermediate_request_snapshot_cannot_precede_explicit_fill_prefix(
        tmp_path):
    journal, activity, _, _ = stores(
        tmp_path, request_intermediate_average='98',
        request_intermediate_updated_at='2026-10-17T18:00:00.999999999Z')
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}

    result = review(journal, activity)

    assert result['agreement_blockers'] == [
        'REQUEST_SNAPSHOT_CUMULATIVE_FILL_TIME_DISAGREEMENT']
    assert result['local_request_activity_agreement'] is False
    assert before == {path.name: path.read_bytes() for path in tmp_path.iterdir()}


def test_found_lookup_snapshot_average_is_bound_after_cold_replay(tmp_path):
    journal = BrokerRequestJournal(tmp_path/'requests.sqlite3', ACCOUNT)
    prepared = plan(limit_price='100')
    journal.prepare(prepared)
    journal.mark_submission_uncertain('nx_fixture')
    lookup = journal.begin_lookup('nx_fixture', evaluated_at=1000)
    journal.finish_lookup('nx_fixture', lookup['lookup_token'],
        evaluated_at=1001, status_code=200,
        response=response(1, status='partially_filled', filled_qty='1',
            filled_avg_price='97'))
    terminal = response(2, status='filled', filled_qty='2',
        filled_avg_price='99')
    journal.observe('nx_fixture', terminal)

    activity = BrokerActivityStore(tmp_path/'activities.sqlite3', ACCOUNT)
    rows = [dict(
        id=f'20261017180000000::01234567-89ab-cdef-0123-{index:012d}',
        activity_type='FILL', order_id=terminal['id'], symbol='BTCUSD',
        side='buy', type='partial_fill' if index == 1 else 'fill',
        qty='1', price=price, cum_qty=str(index),
        leaves_qty='1' if index == 1 else '0',
        transaction_time=f'2026-10-17T18:00:0{index}Z',
        description='PRIVATE_DESCRIPTION')
        for index, price in ((1, '98'), (2, '100'))]
    order = journal.recovery()['requests'][0]['snapshot']
    activity.retain(rows, [order], after=START, until=END)
    cold = BrokerRequestJournal(journal.path, ACCOUNT)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}

    result = review(cold, activity)

    assert result['agreement_blockers'] == [
        'REQUEST_SNAPSHOT_CUMULATIVE_FILL_AVERAGE_DISAGREEMENT']
    assert result['local_request_activity_agreement'] is False
    assert before == {path.name: path.read_bytes() for path in tmp_path.iterdir()}


def test_intermediate_snapshot_fill_time_conflict_blocks_request_agreement(
        tmp_path):
    j, _, rows, order = stores(tmp_path/'source')
    rows[0]['transaction_time'] = '2026-10-17T18:00:01.000000001Z'
    rows[1]['transaction_time'] = '2026-10-17T18:00:01.000000002Z'
    intermediate = dict(
        order, status='partially_filled', filled_quantity='1',
        average_fill_price='98',
        updated_at='2026-10-17T18:00:01.000000003Z')
    activity = BrokerActivityStore(tmp_path/'activities.sqlite3', ACCOUNT)
    activity.retain([rows[0]], [intermediate], after=START, until=END)
    activity.retain([rows[1]], [order], after=START, until=END)
    paths = tuple(sorted(tmp_path.rglob('*.sqlite3')))
    before = {
        path.relative_to(tmp_path): path.read_bytes() for path in paths}
    assert len(before) == 3

    result = review(j, activity)

    assert not result['local_request_activity_agreement']
    assert result['agreement_blockers'] == [
        'MERGED_ACTIVITY_NORMALIZATION_UNAVAILABLE',
        'SNAPSHOT_CUMULATIVE_FILL_TIME_DISAGREEMENT']
    assert result['broker_account_reconciled'] is False
    assert before == {
        path.relative_to(tmp_path): path.read_bytes() for path in paths}


def test_late_zero_fill_snapshot_blocks_request_agreement(tmp_path):
    journal, _, rows, order = stores(tmp_path/'source')
    rows[0]['transaction_time'] = '2026-10-17T18:00:01.000000001Z'
    rows[1]['transaction_time'] = '2026-10-17T18:00:01.000000003Z'
    zero = dict(
        order, status='new', filled_quantity='0', average_fill_price=None,
        updated_at='2026-10-17T18:00:01.000000002Z')
    activity = BrokerActivityStore(tmp_path/'activities.sqlite3', ACCOUNT)
    activity.retain([], [zero], after=START, until=END)
    activity.retain(rows, [order], after=START, until=END)
    paths = tuple(sorted(tmp_path.rglob('*.sqlite3')))
    before = {
        path.relative_to(tmp_path): path.read_bytes() for path in paths}

    result = review(journal, activity)

    assert not result['local_request_activity_agreement']
    assert result['agreement_blockers'] == [
        'MERGED_ACTIVITY_NORMALIZATION_UNAVAILABLE',
        'SNAPSHOT_CUMULATIVE_FILL_TIME_DISAGREEMENT']
    assert result['broker_account_reconciled'] is False
    assert before == {
        path.relative_to(tmp_path): path.read_bytes() for path in paths}


def test_consistent_activity_leaves_must_still_match_original_quantity(tmp_path):
    j,s,_,_=stores(tmp_path,leaves=('2','1'))
    assert 'REMAINING_QUANTITY_DISAGREEMENT' not in s.review()['review_reasons']
    assert 'FILL_REQUEST_QUANTITY_DISAGREEMENT' in review(j,s)['agreement_blockers']


def test_missing_histories_do_not_create_directories_or_imply_agreement(tmp_path):
    root=tmp_path/'absent';j=BrokerRequestJournal(root/'r.sqlite3',ACCOUNT);s=BrokerActivityStore(root/'a.sqlite3',ACCOUNT)
    r=review(j,s);assert not root.exists() and not r['local_request_activity_agreement']
    assert 'NO_RETAINED_REQUESTS' in r['agreement_blockers'] and 'NO_RETAINED_ACTIVITY_BATCHES' in r['agreement_blockers']


@pytest.mark.parametrize('which',['request','activity'])
def test_stale_head_refuses_before_result_and_preserves_history(tmp_path,which):
    j,s,_,_=stores(tmp_path);before={p.name:p.read_bytes() for p in tmp_path.iterdir()}
    with pytest.raises(ValueError,match='HEAD_DISAGREEMENT'):review(j,s,**{which:ZERO})
    assert before=={p.name:p.read_bytes() for p in tmp_path.iterdir()}


def test_foreign_account_refuses_without_initializing_paths(tmp_path):
    j=BrokerRequestJournal(tmp_path/'r.sqlite3',ACCOUNT);s=BrokerActivityStore(tmp_path/'a.sqlite3','bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb')
    with pytest.raises(ValueError,match='ACCOUNT_DISAGREEMENT'):module.review(j,s,expected_request_head=ZERO,expected_activity_head=ZERO)
    assert list(tmp_path.iterdir())==[]


def test_missing_request_observation_does_not_link_only_by_client_id(tmp_path):
    j,s,_,_=stores(tmp_path);other=BrokerRequestJournal(tmp_path/'unobserved.sqlite3',ACCOUNT)
    other.prepare(plan());other.mark_submission_uncertain('nx_fixture')
    r=review(other,s);assert 'REQUEST_OBSERVATION_MISSING' in r['agreement_blockers']
    assert 'UNTRACKED_ACTIVITY_ORDERS_REQUIRE_REVIEW' in r['agreement_blockers']


def test_changed_snapshot_status_is_not_accepted_as_matching_fill_history(tmp_path):
    j,s,rows,order=stores(tmp_path);other=BrokerActivityStore(tmp_path/'other.sqlite3',ACCOUNT)
    other.retain(rows,[dict(order,status='canceled')],after=START,until=END)
    assert 'REQUEST_ACTIVITY_SNAPSHOT_DISAGREEMENT' in review(j,other)['agreement_blockers']


@pytest.mark.parametrize(('field','value','reason'),[
    ('requested_quantity','3','ACTIVITY_REQUESTED_QUANTITY_DISAGREEMENT'),
    ('limit_price','101','ACTIVITY_LIMIT_PRICE_DISAGREEMENT'),
])
def test_earlier_activity_request_term_conflict_cannot_be_hidden_by_latest_snapshot(
        tmp_path,field,value,reason):
    j,_,rows,order=stores(tmp_path/'source')
    other=BrokerActivityStore(tmp_path/'other.sqlite3',ACCOUNT)
    earlier=dict(order,status='new',filled_quantity='0',average_fill_price=None,
        updated_at='2026-10-17T18:00:00+00:00',**{field:value})
    other.retain([],[earlier],after=START,until=END)
    other.retain(rows,[order],after=START,until=END)
    result=review(j,other)
    assert result['agreement_blockers']==[reason]
    assert not result['request_reviews'][0]['local_terms_agree']


def test_legacy_activity_snapshot_without_request_terms_remains_readable_but_not_exact_agreement(
        tmp_path):
    j,_,rows,order=stores(tmp_path/'source')
    other=BrokerActivityStore(tmp_path/'other.sqlite3',ACCOUNT)
    legacy={key:value for key,value in order.items()
        if key not in ('requested_quantity','limit_price')}
    other.retain(rows,[legacy],after=START,until=END)
    result=review(j,other)
    assert result['agreement_blockers']==[
        'ACTIVITY_LIMIT_PRICE_UNBOUND',
        'ACTIVITY_REQUESTED_QUANTITY_UNBOUND',
    ]
    assert not result['request_reviews'][0]['local_terms_agree']


def test_canonically_equivalent_terms_agree_across_all_activity_snapshots(tmp_path):
    j,_,rows,order=stores(tmp_path/'source')
    other=BrokerActivityStore(tmp_path/'other.sqlite3',ACCOUNT)
    earlier=dict(order,status='new',filled_quantity='0',average_fill_price=None,
        requested_quantity='2.00',limit_price='100.0',
        updated_at='2026-10-17T18:00:00+00:00')
    other.retain([],[earlier],after=START,until=END)
    other.retain(rows,[order],after=START,until=END)
    result=review(j,other)
    assert result['local_request_activity_agreement']
    assert result['agreement_blockers']==[]


def test_request_activity_policy_identifies_all_snapshot_term_review(tmp_path):
    j,s,_,_=stores(tmp_path)
    result=review(j,s)
    assert result['policy']=='nexus.request-activity-review.v6'


def test_fill_and_snapshot_before_submission_admission_are_rejected(tmp_path):
    j,s,_,_=stores(tmp_path,submission_admission=1792263600)
    result=review(j,s)
    assert not result['local_request_activity_agreement']
    assert result['agreement_blockers']==[
        'FILL_BEFORE_SUBMISSION_ADMISSION',
        'ORDER_SNAPSHOT_BEFORE_SUBMISSION_ADMISSION',
        'REQUEST_OBSERVATION_BEFORE_SUBMISSION_ADMISSION',
    ]
    assert result['request_reviews'][0]['submission_admission_bound'] is True


def test_earlier_request_observation_cannot_be_hidden_by_later_activity(tmp_path):
    j,s,_,_=stores(tmp_path,submission_admission=1792260001,
        pre_submission_observation='2026-10-17T18:00:00.999999999Z')
    result=review(j,s)
    assert result['agreement_blockers']==[
        'REQUEST_OBSERVATION_BEFORE_SUBMISSION_ADMISSION']
    assert result['request_reviews'][0][
        'pre_submission_observation_detected'] is True


def test_submission_admission_boundary_is_inclusive(tmp_path):
    j,s,_,_=stores(tmp_path,submission_admission=1792260001)
    result=review(j,s)
    assert result['local_request_activity_agreement']
    assert result['agreement_blockers']==[]
    assert result['request_reviews'][0]['submission_admission_bound'] is True


@pytest.mark.parametrize(('instant','admission','before'),[
    ('2026-10-17T18:00:01+00:00',1792260001,False),
    ('2026-10-17T18:00:01.000000001+00:00',1792260001,False),
    ('2026-10-17T18:00:01.499999999+00:00',1792260001.5,True),
    ('2026-10-17T18:00:01.500000001+00:00',1792260001.5,False),
])
def test_submission_admission_comparison_preserves_fractional_order(
        instant,admission,before):
    assert module._before_submission(instant,admission) is before


def test_incomplete_explicit_fills_are_not_inferred_from_request_average(tmp_path):
    j,s,rows,order=stores(tmp_path);other=BrokerActivityStore(tmp_path/'other.sqlite3',ACCOUNT)
    other.retain(rows[:1],[order],after=START,until=END)
    r=review(j,other);assert 'REQUEST_FILLED_QUANTITY_DISAGREEMENT' in r['agreement_blockers']
    assert r['request_reviews'][0]['explicit_fill_quantity']=='1'


def test_changed_head_during_review_is_detected_without_undoing_external_append(tmp_path,monkeypatch):
    j,s,_,_=stores(tmp_path);inspect=s.inspect;calls=0;head=inspect()['head_sha256']
    def race():
        nonlocal calls
        calls+=1
        if calls==2:s.retain([],[],after='2026-10-18T00:00:00Z',until='2026-10-19T00:00:00Z')
        return inspect()
    monkeypatch.setattr(s,'inspect',race)
    with pytest.raises(ValueError,match='JOURNALS_CHANGED'):module.review(j,s,expected_request_head=j.recovery()['head_sha256'],expected_activity_head=head)
    assert inspect()['retained_batches']==2


def test_fresh_process_review_matches_without_mutation(tmp_path):
    j,s,_,_=stores(tmp_path);before={p.name:p.read_bytes() for p in tmp_path.iterdir()};expected=review(j,s)
    code='import json,sys;from nexus.broker_request_journal import BrokerRequestJournal;from nexus.broker_activity_store import BrokerActivityStore;from nexus.broker_request_activity_review import review;j=BrokerRequestJournal(sys.argv[1],sys.argv[3]);s=BrokerActivityStore(sys.argv[2],sys.argv[3]);print(json.dumps(review(j,s,expected_request_head=j.recovery()["head_sha256"],expected_activity_head=s.inspect()["head_sha256"])))'
    actual=json.loads(subprocess.check_output([sys.executable,'-c',code,str(j.path),str(s.path),ACCOUNT],text=True))
    assert actual==expected and before=={p.name:p.read_bytes() for p in tmp_path.iterdir()}


def test_distinct_replay_matches_complete_primary_review(tmp_path):
    j,s,_,_=stores(tmp_path)
    request_head=j.recovery()['head_sha256']
    activity_head=s.inspect()['head_sha256']
    expected=module.review(j,s,expected_request_head=request_head,
        expected_activity_head=activity_head)
    assert module.replay(j,s,expected_request_head=request_head,
        expected_activity_head=activity_head)==expected


def test_disposable_release_fixture():
    r=module.fixture_report();assert r['passed'] and r['offsetting_bad_price_detected']
    assert r['intermediate_snapshot_notional_rejected'] and r['pre_submission_activity_rejected']
    assert r['intermediate_request_snapshot_notional_rejected']
    assert r['intermediate_request_snapshot_fill_time_rejected']
    assert r['intermediate_snapshot_fill_time_rejected']
    assert r['intermediate_snapshot_prefix_after_time_rejected']
    assert r['intermediate_snapshot_successor_before_time_rejected']
    assert r['chronology_journals_unchanged']
    assert r['journals_unchanged']
    assert all(r[k] is False for k in module.FLAGS)


def test_untracked_activity_order_requires_review_instead_of_silent_omission(tmp_path):
    j,s,_,order=stores(tmp_path)
    other=dict(order,broker_order_id='11234567-89ab-cdef-0123-456789abcdef',client_order_id='manual',status='new',filled_quantity='0',average_fill_price=None)
    s.retain([],[other],after=START,until=END)
    r=review(j,s);assert r['untracked_activity_order_ids']==[other['broker_order_id']]
    assert 'UNTRACKED_ACTIVITY_ORDERS_REQUIRE_REVIEW' in r['agreement_blockers']


def test_equal_time_activity_conflict_never_becomes_overall_agreement(tmp_path):
    j,s,_,order=stores(tmp_path)
    s.retain([],[dict(order,status='canceled')],after=START,until=END)
    r=review(j,s)
    assert not r['local_request_activity_agreement'] and 'EQUAL_TIME_ORDER_SNAPSHOT_CONFLICT' in r['agreement_blockers']
    assert 'MERGED_ACTIVITY_NORMALIZATION_UNAVAILABLE' in r['agreement_blockers']


def test_request_append_during_review_is_detected_and_preserved(tmp_path,monkeypatch):
    j,s,_,_=stores(tmp_path);read=module._requests;calls=0
    def race(journal):
        nonlocal calls
        calls+=1
        if calls==2:journal.prepare(plan(client_order_id='newer'))
        return read(journal)
    monkeypatch.setattr(module,'_requests',race)
    with pytest.raises(ValueError,match='JOURNALS_CHANGED'):review(j,s)
    assert len(j.recovery()['requests'])==2

import pytest
from fastapi.testclient import TestClient
from nexus.app import app
from nexus.feed_guard import FeedGuard, GAP_WAIT

class EqualText(str):
    __hash__=str.__hash__
    def __eq__(self,other):return True

class HostileQuote(dict):
    def get(self,*args,**kwargs):raise AssertionError('must not inspect polymorphic mapping')

def q(last=100,bid=99.9,ask=100.1,received=1000,product="BTC-USD"):
    return {"provider":"coinbase_exchange_public","product":product,"read_only":True,
            "orders_allowed":False,"bid":bid,"ask":ask,"last":last,"received_at":received}

def test_good_readonly_quote_not_executable():
    d=FeedGuard().evaluate(q(),now=1001)
    assert d["decision"]=="READ_ONLY_OBSERVATION"
    assert d["live_orders_enabled"] is False
    assert d["independent_price_verification"] is False


def test_gap_boundary_quarantines_only_the_affected_product():
    g=FeedGuard()
    assert g.evaluate(q(),1000)['reasons']==[]
    assert g.evaluate(q(received=1090),1090)['reasons']==[]
    sample=q(200,199.9,200.1,1180.001)
    first=g.evaluate(sample,1180.001)
    assert first['decision']=='VETO' and first['reasons']==[GAP_WAIT]
    assert not first['live_orders_enabled']
    assert g.evaluate(q(received=1181,product='ETH-USD'),1181)['reasons']==[]
    second=g.evaluate(q(201,200.9,201.1,1185),1185)
    assert second['decision']=='READ_ONLY_OBSERVATION' and not second['live_orders_enabled']
    assert g.evaluate(q(received=1186),1186)['reasons']==['UNCONFIRMED_PRICE_JUMP']


@pytest.mark.parametrize('bad',[
    None,q(received=1080),q(received=1091),q(116,received=1096),
    q(100,119.9,120.1,1096),q(100,90,110,1096),dict(q(received=1096),orders_allowed=True)])
def test_interrupted_gap_requires_two_new_samples(bad):
    g=FeedGuard()
    g.evaluate(q(),1000)
    assert g.evaluate(q(received=1091),1091)['reasons']==[GAP_WAIT]
    assert g.evaluate(bad,1096)['decision']=='VETO'
    assert g.evaluate(q(received=1101),1101)['reasons']==[GAP_WAIT]
    assert g.evaluate(q(received=1106),1106)['reasons']==[]


def test_expired_sample_starts_new_pair_and_exact_limits_are_inclusive():
    g=FeedGuard()
    g.evaluate(q(),1000)
    for t in (1091,1182):
        assert g.evaluate(q(received=t),t)['reasons']==[GAP_WAIT]
    assert g.evaluate(q(115,received=1272),1272)['reasons']==[]

def test_stale_spread_crossed_and_source_veto():
    g=FeedGuard()
    assert "QUOTE_TOO_OLD" in g.evaluate(q(),now=1040)["reasons"]
    assert "EXCESSIVE_SPREAD" in g.evaluate(q(bid=95,ask=105),now=1001)["reasons"]
    assert "CROSSED_MARKET" in g.evaluate(q(bid=101,ask=100),now=1001)["reasons"]
    altered=q();altered["read_only"]=False
    assert "UNVERIFIED_READ_ONLY_PROVENANCE" in g.evaluate(altered,now=1001)["reasons"]

def test_large_jump_veto_but_does_not_poison_baseline():
    g=FeedGuard()
    assert g.evaluate(q(),now=1001)["decision"]=="READ_ONLY_OBSERVATION"
    d=g.evaluate(q(last=150,bid=149.9,ask=150.1,received=1002),now=1002)
    assert "UNCONFIRMED_PRICE_JUMP" in d["reasons"]
    assert g.evaluate(q(last=101,bid=100.9,ask=101.1,received=1003),now=1003)["decision"]=="READ_ONLY_OBSERVATION"


def test_executable_price_jump_cannot_hide_behind_unchanged_last():
    g=FeedGuard()
    assert g.evaluate(q(),now=1001)['decision']=='READ_ONLY_OBSERVATION'
    shifted=q(last=100,bid=119.9,ask=120.1,received=1002)
    assert g.evaluate(shifted,now=1002)['reasons']==['UNCONFIRMED_PRICE_JUMP']
    nearby=q(last=100,bid=109.9,ask=110.1,received=1003)
    assert g.evaluate(nearby,now=1003)['decision']=='READ_ONLY_OBSERVATION'

@pytest.mark.parametrize('quote,reason',[
    (None,'MISSING_QUOTE'),
    (HostileQuote(product='BTC-USD'),'INVALID_QUOTE_FIELDS'),
    ({EqualText('product'):'BTC-USD'},'INVALID_QUOTE_FIELDS'),
])
def test_missing_or_polymorphic_quote_fails_closed_without_dispatch(quote,reason):
    report=FeedGuard().evaluate(quote,now=1000)
    assert report['decision']=='VETO' and report['reasons']==[reason]
    assert report['live_orders_enabled'] is False

@pytest.mark.parametrize('now',[True,'1000',float('nan'),float('inf')])
def test_invalid_runtime_clock_is_orderless_and_does_not_poison_baseline(now):
    guard=FeedGuard()
    assert guard.evaluate(q(),now=now)['reasons']==['INVALID_RUNTIME_CLOCK']
    assert guard.evaluate(q(),now=1001)['decision']=='READ_ONLY_OBSERVATION'

@pytest.mark.parametrize(('field','value'),[
    ('received_at','1000'),('bid',EqualText('99.9')),('provider',EqualText('coinbase_exchange_public')),
    ('product',EqualText('BTC-USD')),
])
def test_noncanonical_quote_scalars_are_vetoed(field,value):
    quote=q();quote[field]=value
    report=FeedGuard().evaluate(quote,now=1001)
    assert report['decision']=='VETO' and report['live_orders_enabled'] is False

def test_feed_guard_endpoint_is_present_without_broker():
    c=TestClient(app)
    assert c.get("/api/public-quote/NONEXISTENT/quality").status_code==404
    assert c.get("/api/status").json()["live_orders_enabled"] is False

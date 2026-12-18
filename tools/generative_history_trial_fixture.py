import os,sys,tempfile,json,time
from datetime import datetime,timezone
from pathlib import Path
# This fixture deliberately forbids all network access, uses a fresh temporary
# data directory and an injected quote reader. No live services are called.
def guard(event,args):
    if event in ('socket.connect','socket.getaddrinfo','socket.gethostbyname','socket.gethostbyname_ex'):raise RuntimeError('NETWORK_DENIED_IN_OFFLINE_TRIAL')
sys.addaudithook(guard)
with tempfile.TemporaryDirectory(prefix='nexus-generative-trial-') as td:
    os.environ['NEXUS_PORTABLE_DATA']=td
    from nexus.durable_orders import DurableOrderGateway
    from nexus.paper_forward import PaperForwardRunner
    from nexus.tier_permissions import configure
    from nexus.state import load_settings
    from nexus import matrix_account
    root=Path(td)
    load_settings();configure('terrestrial',True)
    clock={'now':1000.0,'price':100.0};calls=[]
    def quote(product):
        calls.append(product)
        return dict(product=product,provider='coinbase_exchange_public',read_only=True,orders_allowed=False,bid=clock['price'],ask=clock['price']+.01,last=clock['price'],received_at=clock['now'],exchange_time=datetime.fromtimestamp(clock['now'],timezone.utc).isoformat())
    gateway=DurableOrderGateway(root/'orders.sqlite3');runner=PaperForwardRunner(gateway,quote,lambda:clock['now'])
    assert runner.status()['enabled'] is False and not calls
    runner.prepare('terrestrial')
    sid=runner.status()['session'];assert runner.history()[0]['decision']=='START' and not calls
    outcomes=[]
    for i in range(7):
        clock.update(now=1000+i*5,price=100+i*.1);outcomes.append(runner.single_cycle()['decision'])
    assert outcomes[-1]=='BUY',outcomes
    clock.update(now=1035,price=102.0);outcomes.append(runner.single_cycle()['decision'])
    assert outcomes[-1]=='SELL',outcomes
    runner.stop()
    before=runner.history();assert before[0]['decision']=='STOP';assert all(e['simulation_only'] is True for e in before)
    generative=runner.diagnostics()['generative_history']
    assert generative['records_seen']==len(before)
    assert generative['records_usable']==len(before)
    assert generative['records_review_required']==0
    assert generative['decision_counts']=={'BUY':1,'HOLD':6,'SELL':1,'START':1,'STOP':1}
    assert generative['modeled_fill_evidence_records']==2
    assert generative['decisions_without_modeled_fill']==0
    assert generative['policy_learning_ready'] is False
    assert generative['policy_promotion_allowed'] is False
    state=matrix_account.account(); assert state and not state['positions']
    observation=matrix_account.observation(state,{},clock['now'])
    assert observation['complete'] is True and observation['source']=='LOCAL_PAPER_ACCOUNT_PUBLIC_BID_ESTIMATE'
    cold=PaperForwardRunner(DurableOrderGateway(root/'orders.sqlite3'),quote,lambda:clock['now']);assert cold.status()['enabled'] is False and cold.history()==before
    report=cold.evidence_report(sid)
    print(json.dumps({'scope':'INJECTED_OFFLINE_ONLY','start_recorded_before_fetch':True,'outcomes':outcomes,'retained_decisions':len(before),'generative_history':generative,'cold_history_matches':True,'cold_runner_enabled':cold.status()['enabled'],'virtual_account_point':observation,'local_consistency_ok':report['local_consistency_ok'],'review_reasons':report['reasons'],'broker_connected':False,'live_orders_enabled':False,'injected_quote_calls':len(calls),'actual_provider_requests':0},indent=2))

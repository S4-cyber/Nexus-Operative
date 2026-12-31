// Actual read-only diagnostic controller; intercepted response, no exchange requests.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(require('node:path').join(__dirname,'../dashboard/portal_preview.html'),'utf8');
const source=html.split('// BEGIN FEED EFFICIENCY CONTROLS')[1].split('// END FEED EFFICIENCY CONTROLS')[0];
const nodes={},calls=[];let resolveRequest,rejectRequest;
function byId(id){return nodes[id]||(nodes[id]={disabled:false,textContent:''})}
const context={byId,show:(id,v)=>byId(id).textContent=v,Error,
 api:async(path,options)=>{calls.push({path,options});return new Promise((yes,no)=>{resolveRequest=yes;rejectRequest=no})}};
const roadmapSource=html.split('// BEGIN RELEASE ROADMAP CONTROLS')[1].split('// END RELEASE ROADMAP CONTROLS')[0];
vm.createContext(context);vm.runInContext(source+roadmapSource,context);
(async()=>{
 assert.equal(calls.length,0);const first=context.refreshFeedEfficiency();assert.equal(byId('feed-efficiency').disabled,true);
 await context.refreshFeedEfficiency();assert.equal(calls.length,1);
 assert.equal(calls[0].path,'/api/public-data/efficiency');assert.equal(calls[0].options,undefined);
 resolveRequest({read_only:true,requests:12,transport_attempts:4,cache_hits:6,shared_returns:2,transport_failures:0,wait_timeouts:0,active_requests:0,active_request_limit:3,mean_successful_transport_ms:120});await first;
 assert.match(byId('feed-efficiency-result').textContent,/12 reader calls \/ 4 transport attempts/);
 assert.match(byId('feed-efficiency-result').textContent,/no trade or profitability evidence/);assert.equal(byId('feed-efficiency').disabled,false);
 const failed=context.refreshFeedEfficiency();rejectRequest(Error('PRIVATE'));await failed;
 assert.match(byId('feed-efficiency-result').textContent,/could not be confirmed/);assert.doesNotMatch(byId('feed-efficiency-result').textContent,/PRIVATE|12 reader/);
 const empty=context.refreshFeedEfficiency();resolveRequest({read_only:true,mean_successful_transport_ms:null});await empty;
 assert.match(byId('feed-efficiency-result').textContent,/not measured/);
 const roadmap=byId('release-roadmap-load').onclick();assert.equal(calls.at(-1).path,'/api/roadmap');assert.equal(calls.at(-1).options,undefined);
 resolveRequest({read_only:true,revision:'0.86.0',branch:'development/windows-portal-foundation',delivery_stages:[{id:'D5',title:'Secure deposits',status:'NOT_IMPLEMENTED',progress:'Preview only.',remaining:'Reconcile spendable funds.'},{id:'D9',title:'1.0 production release',status:'BLOCKED',progress:'Prerelease.',remaining:'Independent acceptance.'}],production_scope:'Separate live authorization required.',milestones:[],strategic_goals:[],next_steps:[],supporting_track:'Cloud planned.',speed_target:'No broker speed validation.',resume:'Read source roadmap.'});await roadmap;
 assert.match(byId('release-roadmap-content').textContent,/D5 \/ Secure deposits \/ NOT_IMPLEMENTED/);assert.match(byId('release-roadmap-content').textContent,/D9 \/ 1.0 production release \/ BLOCKED/);
 console.log('Feed efficiency controls: read-only GET, no auto-fetch, duplicate guard, aggregate timing scope and failed-read privacy passed.');
})().catch(e=>{console.error(e);process.exitCode=1});

// The Research buttons share one output. An older async reply must never replace a newer selection.
async function checkMarketSelection(){
 const start=html.indexOf("byId('universe-next').onclick");
 const end=html.indexOf("async function loadMarkets()",start);
 const requests=[],events={},nodes={};
 const byId=id=>nodes[id]??={addEventListener:(type,handler)=>events[type]=handler};
 const result=()=>byId('publicresult').textContent;
 const api=path=>new Promise((resolve,reject)=>requests.push({path,resolve,reject}));
 vm.runInNewContext(html.slice(start,end),{api,byId,show:(id,value)=>byId(id).textContent=value});
 const pair=byId('publicpair');
 pair.value='BTC-USD';
 const tick=()=>byId('tickhistory').onclick();
 const report={product:'BTC-USD',live_orders_enabled:false,suitable_for_backtesting:false,
   window:{recency:'RECENT',age_seconds:1,latest_exchange_at:1000,valid_count:3,
     gap_count:0,gap_seconds:60,largest_interval_seconds:5},sample_count:3,issues:[],
   provenance:{default_reader:1,supplied:2,unknown:0,missing_receipts:0,
     max_receipt_to_capture_seconds:2,clock_reversals:0,independently_witnessed:false}};
 const first=tick(),second=tick();
 requests[1].resolve(report);await second;
 assert.match(result(),/2 supplied/);
 assert.match(result(),/No independent witness/);
 const saved=result();
 requests[0].reject(Error('private'));await first;
 assert.equal(result(),saved);
 const late=tick();
 pair.value='ETH-USD';events.change();pair.value='BTC-USD';events.change();
 requests[2].resolve(report);await late;
 assert.doesNotMatch(result(),/Recent quote/);
 const stale=tick(),other=byId('publicrefresh').onclick();
 requests[4].resolve({bid:2,ask:3,last:2,spread_bps:1});await other;
 requests[3].resolve(report);await stale;
 assert.match(result(),/Bid 2/);
 for(const edit of [{supplied:3},{unknown:-1},{independently_witnessed:true},{clock_reversals:1}]){
   const pending=tick();
   requests.at(-1).resolve({...report,provenance:{...report.provenance,...edit}});await pending;
   assert.match(result(),/Tick history unavailable/);
 }
 console.log('Research history provenance and selection checks passed.');
}
checkMarketSelection().catch(error=>{console.error(error);process.exitCode=1});

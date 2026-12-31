// Run the shipping controls and resolve their HTTP requests in deliberate reverse order.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(require('node:path').join(__dirname,'../dashboard/portal_preview.html'),'utf8');
const block = name => html.split('// BEGIN '+name)[1].split('// END '+name)[0];
const nodes = new Map(), requests = [];
function element(){
  return {type:'number', value:'2000', children:[], disabled:false,
    handlers:{}, addEventListener(key,fn){this.handlers[key]=fn},
    append(child){this.children.push(child)}, replaceChildren(...rows){this.children=rows}};
}
function byId(id){
  if(!nodes.has(id))nodes.set(id,element());
  return nodes.get(id);
}
byId('review-reconciled').type='checkbox';
let budget='2000';
const context = vm.createContext({
  window:element(), document:{createElement:element}, byId,
  AbortController, jsonHeaders:{}, halted:false, value:id=>Number(byId(id).value),
  show:(id,text)=>byId(id).textContent=text,
  api:async (path,options)=>{
    if(path==='/api/paper/settings'){
      if(!budget)throw Error('read failed');
      return {paper_budget:budget};
    }
    assert.equal(path,'/api/paper/council');
    // Simulate a server that completes even after AbortController fires.
    return new Promise(resolve=>requests.push({resolve,options}));
  },
});
vm.runInContext(['PAPER SETTINGS','COUNCIL DIAGNOSTIC','LOCAL SECOND OPINION'].map(block).join('\n'),context);
const result = (model,changes={})=>({
  live_orders_enabled:false,automatic_paper_orders_enabled:false,governor_decision:'NO_ORDER_AUTHORITY',
  research_queue:[{task:'CHECK_COSTS',instruction:'Check costs'}],
  local_review:{model,execution_authorized:false,status:'agrees',highlight:'CHECK_COSTS',...changes},
});
const click = name=>byId('local-'+name).onclick();
const list = byId('local-tasks'), status = byId('local-status');
(async()=>{
  const first=click('deepseek');
  assert.equal(requests.at(-1).options.headers['X-Nexus-Local-Review'],'deepseek');
  const old=requests.at(-1);
  budget='3000';
  await context.loadPaper();
  assert.ok(old.options.signal.aborted);
  assert.equal(byId('local-gemma').disabled,false);
  const fresh=click('gemma');
  assert.equal(JSON.parse(requests.at(-1).options.body).equity,3000);
  requests.at(-1).resolve(result('gemma'));
  await fresh;
  old.resolve(result('deepseek'));
  await first;
  assert.match(status.textContent,/Gemma 4 agrees/);
  assert.equal(list.children.length,1);
  await context.loadPaper();
  assert.equal(list.children.length,1);
  budget=null;
  await context.loadPaper();
  assert.equal(list.children.length,0);
  budget='4000';
  await context.loadPaper();

  for(const invalid of [{execution_authorized:true},{model:'deepseek'},{status:'disagrees'},
                        {status:'constructor',highlight:null},{highlight:'UNLISTED'}]){
    const review=click('gemma');
    requests.at(-1).resolve(result('gemma',invalid));
    await review;
    assert.equal(list.children.length,0);
    assert.match(status.textContent,/unavailable/);
  }
  for(const model of ['gemma','deepseek']){
    for(const fault of ['duplicate','blank','unexpected']){
      const review=click(model);
      const reply=result(model);
      if(fault==='duplicate')reply.research_queue.push({...reply.research_queue[0]});
      if(fault==='blank')reply.research_queue[0].instruction='  ';
      if(fault==='unexpected')reply.local_review.extra='untrusted';
      requests.at(-1).resolve(reply);
      await review;
      assert.equal(list.children.length,0);
      assert.match(status.textContent,/unavailable/);
    }
  }
  for(const reason of ['stop','edit','status']){
    const pending=click('gemma');
    if(reason==='stop')click('stop');
    if(reason==='edit')byId('review-age').handlers.input();
    if(reason==='status')vm.runInContext('recheckLocalReview(false)',context);
    assert.equal(requests.at(-1).options.signal.aborted,true);
    requests.at(-1).resolve(result('gemma'));
    await pending;
    assert.equal(list.children.length,0);
    assert.doesNotMatch(status.textContent,/agrees/);
  }
  context.halted=true;
  const cut=click('deepseek');
  assert.equal(JSON.parse(requests.at(-1).options.body).emergency_halt,true);
  requests.at(-1).resolve(result('deepseek',{status:'blocked',highlight:null}));
  await cut;
  assert.match(status.textContent,/blocked/);
  assert.equal(list.children.length,1);
  assert.equal(list.children[0].children.length,0);
  console.log('Local review freshness, stop, settings, and response validation passed.');
})().catch(error=>{console.error(error);process.exitCode=1});

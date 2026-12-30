const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(require('node:path').join(__dirname,'../dashboard/portal_preview.html'),'utf8');
const script=html.split('// BEGIN TRIAL READINESS')[1].split('// END TRIAL READINESS')[0];
const nodes={},calls=[];let resolve,reject;
class Element {
 constructor(){this.value='72';this.children=[]}
 set textContent(value){this.children=[String(value)]}
 get textContent(){return this.children.map(child=>typeof child==='string'?child:child.textContent).join('')}
 replaceChildren(...children){this.children=children}
 append(...children){this.children.push(...children)}
}
const byId=id=>nodes[id]||(nodes[id]=new Element());
const flags=['source_attested','market_realism_authenticated','account_reconciled','broker_paper_accepted','strategy_validated','sustained_forward_accepted','release_approved','live_orders_enabled','money_movement_enabled','automatic_start','external_owner_checked'];
const fixture=()=>({mode:'READ_ONLY_PAPER_TRIAL_READINESS',read_only:true,hours:72,status:'NO_RETAINED_HISTORY',history_present:false,review:null,after:'2026-01-01T00:00:00Z',until:'2026-01-04T00:00:00Z',capacity_horizon:{cycles:500,span_seconds:2495,limiting_factors:['order_ids'],command_shortfall:613095,intent_shortfall:102682,requested_window_fits:false},quote_capacity:{policy_interval_seconds:5,retained:0,limit:100000,remaining:100000,estimated_additional_observations:51841,room_for_additional_requested_window:true},event_capacity:{retained:0,limit:203000,remaining:203000,estimated_additional_events:103685,room_for_additional_requested_window:true},exchange_admission_capacity:{retained:0,limit:100000,remaining:100000,estimated_additional_admissions:51841,room_for_additional_requested_window:true},session_capacity:{retained:0,limit:1000,remaining:1000,additional_sessions_required:1,room_for_additional_session:true},independent_emergency_cut:{status:'CLEAR',requested:false,stable:true,canonical:false,record_sha256:null,read_only:true},order_capacity:{journal_present:false,retained_position:false,lifecycle_intake_allowed:true,ordinary_commands_remaining:8999,intents_remaining:1000,ordinary_intents_remaining:1000,exit_intent_reserve_active:false,exit_intents_remaining:0,total_commands_remaining:10000,control_commands_reserved:1001,required_control_command_reserve:1001,emergency_control_reserve_clear:true,commands_per_cycle_upper_bound:12,intents_per_cycle_upper_bound:2,next_cycle_commands_required:14,next_cycle_intents_required:2,estimated_cycle_observations:51841,estimated_upper_bound_commands:622094,estimated_upper_bound_intents:103682,next_cycle_reserve_clear:true,room_for_conservative_requested_window:false},local_owner_quiescence:{checked:true,state:'OWNER_PATH_ABSENCE_BOUND',retained_history_requires_owner_lock:true,active_owner_detected:false,cross_host_or_distributed_owner_checked:false,owner_file_created:false},...Object.fromEntries(flags.map(k=>[k,false]))});
const context={byId,document:{createElement:()=>new Element()},Number,Math,Object,JSON,show:(id,s)=>byId(id).textContent=s,api:async(path,options)=>{calls.push({path,options});return new Promise((yes,no)=>{resolve=yes;reject=no})}};
vm.createContext(context);vm.runInContext(script,context);
(async()=>{
 if(process.argv[2]==='--retained'){
  const read=byId('trial-review').onclick();
  resolve(JSON.parse(fs.readFileSync(0,'utf8')));await read;
  console.log(byId('trial-result').textContent);
  return;
 }
 assert.equal(calls.length,0);const read=byId('trial-review').onclick();await byId('trial-review').onclick();assert.equal(calls.length,1);assert.equal(calls[0].options,undefined);assert.equal(calls[0].path,'/api/paper/forward/trial-readiness?hours=72');
 resolve(fixture());await read;assert.match(byId('trial-result').textContent,/No retained observations/);assert.match(byId('trial-result').textContent,/51841/);assert.match(byId('trial-result').textContent,/100000 durable exchange-admission/);assert.match(byId('trial-result').textContent,/immediate cycle requires 14 commands/);assert.match(byId('trial-result').textContent,/622094/);assert.equal(byId('trial-review').disabled,false);
 assert.match(byId('trial-result').textContent,/500 cycles spanning 41 min 35 s/);
 assert.match(byId('trial-result').textContent,/First limit — order IDs/);
 assert.match(byId('trial-result').textContent,/613095 ordinary commands and 102682 order IDs/);
 const panel=byId('trial-result');
 assert.match(panel.textContent,/72-hour estimate exceeds local capacity/);
 byId('trial-hours').value='24';byId('trial-hours').onchange();
 assert.doesNotMatch(panel.textContent,/500 cycles|613095/);
 assert.match(panel.textContent,/Review the selected window/);
 assert.equal(calls.length,1);
 byId('trial-hours').value='72';
 const stale=byId('trial-review').onclick();
 assert.equal(byId('trial-hours').disabled,true);
 byId('trial-hours').value='24';resolve(fixture());await stale;
 assert.doesNotMatch(panel.textContent,/500 cycles/);
 assert.match(panel.textContent,/could not be verified/);
 byId('trial-hours').value='72';
 let r=fixture();r.status='REVIEW_REQUIRED';r.history_present=true;r.review={mode:'RETAINED_FORWARD_OPERATIONAL_COVERAGE_REVIEW',
  status:'REVIEW_REQUIRED',read_only:true,after:r.after,until:r.until,window_seconds:'259200',
  minimum_trial_seconds:259200,maximum_covered_gap_seconds:10,required_coverage_fraction:'0.95',
  unreconciled_modeled_execution_events_in_window:0,exchange_admission_incidents_in_window:0,
  coverage_fraction:'0.999942',event_trace_complete:false,retained_event_records:0,events_in_window:0,legacy_unbound_observations_in_window:3,quote_outcome_disagreements_in_window:0,event_incident_records_in_window:0,declared_coverage_target_met:true,incident_free_coverage_target_met:false,operational_incidents_present:true,clean_manual_stop_sessions:0,other_stopped_sessions:1,paused_sessions:0,running_sessions:0,sessions_with_quote_errors:1,quote_error_observations:2,rejected_observations_in_window:3,over_limit_coverage_gaps:1,over_limit_coverage_gap_seconds:'15',review_reasons:['DURABLE_EVENT_TRACE_INCOMPLETE','COVERAGE_GAP_EXCEEDS_MAXIMUM','QUOTE_ERRORS_RETAINED_IN_WINDOW','REJECTED_OBSERVATIONS_RETAINED_IN_WINDOW','SESSION_TERMINATION_REQUIRES_REVIEW'],...Object.fromEntries(flags.map(k=>[k,false]))};
 const full=byId('trial-review').onclick();assert.doesNotMatch(panel.textContent,/500 cycles/);resolve(r);await full;assert.match(byId('trial-result').textContent,/independent acceptance is still required/);
 assert.match(byId('trial-result').textContent,/retained incident flags require review/);assert.match(byId('trial-result').textContent,/Quote errors: 2/);
 assert.match(byId('trial-result').textContent,/Retained rejected observations: 3/);
 assert.match(byId('trial-result').textContent,/Over-limit feed gaps: 1 covering 15 seconds/);
 const missing={...r,review:{...r.review,declared_coverage_target_met:false,
  exchange_admission_incidents_in_window:1,review_reasons:[...r.review.review_reasons,'EXCHANGE_ADMISSION_OUTCOME_MISSING']}};
 const incomplete=byId('trial-review').onclick();resolve(missing);await incomplete;
 assert.match(panel.textContent,/admission records have no matching outcome/);
 const cut=fixture();cut.independent_emergency_cut={status:'CANONICAL_REQUESTED',requested:true,stable:true,canonical:true,record_sha256:'a'.repeat(64),read_only:true};cut.order_capacity={...cut.order_capacity,next_cycle_reserve_clear:false,room_for_conservative_requested_window:false};
 cut.capacity_horizon={...cut.capacity_horizon,cycles:0,span_seconds:0,limiting_factors:['emergency_cut']};
 const cutRead=byId('trial-review').onclick();resolve(cut);await cutRead;assert.match(byId('trial-result').textContent,/Independent emergency cut: REQUESTED OR CHANGED/);
 assert.match(byId('trial-result').textContent,/0 cycles.*emergency cut/);
 assert.match(panel.textContent,/^Emergency cut requested or changed/);
 const retained=fixture();retained.order_capacity={...retained.order_capacity,retained_position:true,intents_remaining:0,ordinary_intents_remaining:0,exit_intent_reserve_active:true,exit_intents_remaining:0,next_cycle_commands_required:4,next_cycle_intents_required:1,estimated_upper_bound_commands:622084,estimated_upper_bound_intents:103681,next_cycle_reserve_clear:false,room_for_conservative_requested_window:false};
 retained.capacity_horizon={...retained.capacity_horizon,cycles:0,span_seconds:0,command_shortfall:613085,intent_shortfall:103681};
 const retainedRead=byId('trial-review').onclick();resolve(retained);await retainedRead;assert.match(byId('trial-result').textContent,/next-cycle reserve is not clear/);
 const excessiveImmediate=fixture();excessiveImmediate.order_capacity={...excessiveImmediate.order_capacity,next_cycle_intents_required:1001,estimated_upper_bound_intents:104681,next_cycle_reserve_clear:true};
 const impossibleExitPartition=fixture();impossibleExitPartition.order_capacity={...impossibleExitPartition.order_capacity,ordinary_intents_remaining:998,exit_intent_reserve_active:true,exit_intents_remaining:2};
 const falseExitReserve=fixture();falseExitReserve.order_capacity={...falseExitReserve.order_capacity,exit_intent_reserve_active:true,exit_intents_remaining:0,ordinary_intents_remaining:1000,next_cycle_reserve_clear:false,room_for_conservative_requested_window:false};
 const forged=[{cycles:501},{span_seconds:2500},{limiting_factors:['PRIVATE_ERROR']},{command_shortfall:0},{intent_shortfall:0},{requested_window_fits:true}].map(change=>({...fixture(),capacity_horizon:{...fixture().capacity_horizon,...change}}));
 for(const bad of [...forged,
  {...r,review:{...r.review,after:r.until}}, {...r,review:{...r.review,coverage_fraction:'0.91'}},
  {...r,review:{...r.review,read_only:false}}, {...r,review:{...r.review,operational_incidents_present:false,incident_free_coverage_target_met:true}},
  {...missing,review:{...missing.review,review_reasons:r.review.review_reasons}},
  {...fixture(),after:'PRIVATE_ERROR'},{...fixture(),until:'2026-01-05T00:00:00Z'},
  {...fixture(),after:'2026-02-30T00:00:00Z',until:'2026-03-05T00:00:00Z'}, {...r,review:{...r.review,review_reasons:[['DURABLE_EVENT_TRACE_INCOMPLETE']]}},
  {...fixture(),capacity_horizon:null},{...fixture(),quote_capacity:{...fixture().quote_capacity,policy_interval_seconds:1}},{...fixture(),order_capacity:{...fixture().order_capacity,ordinary_commands_remaining:10000}},{...fixture(),live_orders_enabled:true},{...fixture(),quote_capacity:{...fixture().quote_capacity,remaining:1}},{...fixture(),exchange_admission_capacity:{...fixture().exchange_admission_capacity,remaining:1}},{...fixture(),order_capacity:{...fixture().order_capacity,estimated_upper_bound_commands:1}},{...fixture(),order_capacity:{...fixture().order_capacity,control_commands_reserved:1000}},excessiveImmediate,impossibleExitPartition,falseExitReserve,{...fixture(),order_capacity:{...fixture().order_capacity,lifecycle_intake_allowed:false}},{...fixture(),independent_emergency_cut:{...fixture().independent_emergency_cut,requested:true}},{...fixture(),local_owner_quiescence:{...fixture().local_owner_quiescence,checked:false}},{...r,review:{...r.review,review_reasons:['PRIVATE_ERROR']}}]){
  const read=byId('trial-review').onclick();resolve(bad);await read;assert.match(byId('trial-result').textContent,/could not be verified/);assert.doesNotMatch(byId('trial-result').textContent,/PRIVATE|500 cycles|next-cycle reserve/);
 }
 const failed=byId('trial-review').onclick();reject(Error('PRIVATE'));await failed;assert.doesNotMatch(byId('trial-result').textContent,/PRIVATE/);assert.ok(calls.every(c=>c.options===undefined));
 console.log('Trial readiness: explicit/coalesced read, no-history guidance, capacity scope, no coverage-to-acceptance promotion, false-authority validation and private-error isolation passed.');
})().catch(e=>{console.error(e);process.exitCode=1});

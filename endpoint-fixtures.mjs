// Standalone synthetic contract test. No device, network, or file access.
import assert from 'node:assert/strict';
const rules = {
  inventory: 'present', config: 'configured', launch: 'running',
  sdk_dependency: 'present', ci_callsite: 'potential', discovery: 'discovery',
  provider_attempt: 'attempt', blocked: 'blocked', explicit_prompt: 'interaction',
  tool_call: 'tool_attempt', tool_success: 'tool_completed'
};
function reduce(events) {
  const observations=new Set(), completed=new Set();
  for (const e of events) {
    if (!e.trusted) { observations.add('unverified'); continue; }
    if (e.kind === 'response') {
      if (e.final === true && e.success === true && Number.isSafeInteger(e.tokens) &&
          e.tokens > 0 && e.logicalId && e.scope && e.tenant) {
        completed.add(JSON.stringify([e.tenant,e.scope,e.logicalId]));
        observations.add('generation');
      } else observations.add('unresolved');
    } else observations.add(Object.hasOwn(rules,e.kind) ? rules[e.kind] : 'unknown');
  }
  return [[...observations],completed.size];
}
const event=(kind,extra={})=>({kind,trusted:true,tenant:'demo',scope:'synthetic',...extra});
const response=(extra)=>event('response',{final:true,success:true,tokens:4,logicalId:'x',...extra});
const cases=[
  [[event('inventory'),event('launch')],['present','running'],0],
  [[event('sdk_dependency'),event('ci_callsite')],['present','potential'],0],
  [[event('config'),event('discovery')],['configured','discovery'],0],
  [[event('tool_call'),event('tool_success')],['tool_attempt','tool_completed'],0],
  [[event('provider_attempt'),event('blocked')],['attempt','blocked'],0],
  [[event('explicit_prompt')],['interaction'],0],
  [[response({final:false}),response({tokens:0}),response({success:false})],['unresolved'],0],
  [[response({trusted:false})],['unverified'],0],
  [[response({logicalId:null})],['unresolved'],0],
  [[response(),response(),response({tenant:'other'})],['generation'],2],
  [[response({scope:'local'}),response({scope:'cloud'})],['generation'],2],
  [[event('unknown_version')],['unknown'],0]
];
for (const [input,labels,count] of cases) assert.deepEqual(reduce(input),[labels,count]);
console.log(cases.length+' synthetic contract tests passed');

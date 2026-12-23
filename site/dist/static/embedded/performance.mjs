// A single accounting path for the on-screen readout and the offline copy.
// A cached worksheet and a repeated segment can still contain old model logs.
// Never count them as new work. Unknown measurements stay null.
const value=x=>Number.isFinite(x)&&x>=0?Math.round(x*100)/100:null;
const flag=x=>typeof x==='boolean'?x:null;
function sum(rows,key) {
  if(!rows.length || rows.some(r=>value(r[key])===null))return null;
  return value(rows.reduce((n,r)=>n+r[key],0));
}
export function usage(p={}) {
  const calls=p.fromCache?0:value(p.calls);
  const batches=p.fromCache?[]:(p.stats||[]).filter(Boolean);
  const attempts=batches.flatMap(s=>[...(s.previousAttempts||[]),...(s.attempted?[s]:[])]);
  const actual=attempts.filter(s=>s.executed);
  // A failed dispatch can be missing counters. A partial sum would be
  // misleading, so the per-call view still shows any known measurements.
  const total=key=>calls===0?0:attempts.length===calls?sum(attempts,key):null;
  const setup=key=>batches.length?sum(batches,key):calls===0&&!p.partial?0:null;
  return {attempts,device:actual.at(-1),totals:{calls,executions:actual.length,
    cacheCheckMs:setup('cacheCheckMs'),initializationMs:setup('initializationMs'),
    downloadMs:setup('downloadElapsedMs'),inputTokens:total('inputTokens'),
    computedTokens:total('computedTokens'),reusedTokens:total('reusedTokens'),
    outputTokens:total('outputTokens'),prefillMs:total('prefillMs'),decodeMs:total('decodeMs')}};
}

// Strict fixed scalar schema. No prompt, identity, model name, URLs, free-form
// errors, row text, user settings, knowledge, or platform identifiers.
export function diagnosticCopy(p={},caps={}) {
  const {device:m,totals}=usage(p);
  const embedded=p.mode==='embedded';
  const active=embedded && m?.executed===true;
  const result={app:'MTM Converter 2.0',mode:embedded?'embedded':p.mode==='local'?'local':
      p.mode==='recode'?'recode':p.mode?'external':'none',
    crossOriginIsolated:flag(caps.isolated),sharedArrayBuffer:flag(caps.sab),
    worker:flag(caps.worker),sharedMemory:flag(caps.shared),wasmThreads:flag(caps.wasmThreads),
    logicalProcessors:value(caps.logical),plannedThreads:value(m?.plannedThreads??caps.threads),
    device:active?(m.layers>0?'WebGPU':'CPU'):null,
    requestedDevice:active&&m.selectedMode?(m.selectedMode==='hybrid'?'hybrid':'cpu'):null,
    requestedThreads:active?value(m.selectedThreads):null,
    requestedGpuLayers:active?value(m.selectedLayers):null,
    plannedGpuLayers:active?value(m.requestedLayers):null,
    gpuFallback:active?flag(m.gpuFallback):null,alreadyLoaded:active?flag(m.resident):null,
    cpuThreads:active?value(m.threads):null,threadPool:active?value(m.poolThreads):null,
    gpuLayers:active?value(m.layers):null,batch:active?value(m.batch):null,
    microBatch:active?value(m.ubatch):null,threadFallback:active?flag(m.threadFallback):null,
    resultCache:flag(p.fromCache),incomplete:flag(p.partial),review:flag(p.review),
    segments:value(p.segments),rows:value(p.rows),blocked:value(p.blocked),unfinished:value(p.failed),
    ruleSegments:value(p.route?.local),caseSegments:value(p.route?.learned),
    modelSegments:value(p.route?.model),requestedSegments:value(p.requested),
    executedSegments:value(p.inferred),modelEvents:value(p.modelEvents),restoredSegments:value(p.restored),
    localMs:value(p.localMs),firstGeneratedMs:value(p.firstGeneratedMs),firstFrameMs:value(p.firstMs),
    validationMs:value(p.validationMs),fusionMs:value(p.combineMs),
    elapsedMs:value(p.totalMs),completeMs:p.partial?null:value(p.totalMs),exportMs:value(p.exportMs),
    ...(embedded?totals:{calls:value(p.calls)})};
  return JSON.stringify(result,null,2);
}

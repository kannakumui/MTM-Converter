// One lock spans the lifetime of the loaded weights, including verified reads.
import {detect,observeLoad,requireDevice} from './device.mjs?v=191';
import {getWeights,clearCache,cacheSize} from './storage.mjs';
import model from './manifest.mjs';
import {Inference} from './inference.mjs?v=191';
import {policy,samePolicy,configure,plansFor,checkPlacement} from './config.mjs';
import {localWeights} from './local-weights.mjs';
let selected,benchCaps,llm,blob,caps,active=false,consent,release,controller;
let disk={},loaded={},metrics={},plans=[],failures=[],pendingSetup;
// The planner normally loads the model while measuring source lengths.
// Charge that cost once, to the first inference in the same analysis. Keep
// the original per-instance verifyMs/initMs separately for device inspection.
const newSetup=()=>({cacheCheckMs:0,initializationMs:0,downloadElapsedMs:0,
  resident:!!llm?.device});
const event=(stage,extra={})=>self.postMessage({event:{stage,...extra}});
const safeErrors={
  QuotaExceededError:'浏览器可用空间不足，无法继续保存模型。',
  NotAllowedError:'浏览器拒绝了本机存储访问，请检查站点权限。',
  NoModificationAllowedError:'本机缓存正被占用，请关闭其他分析任务后重试。',
  SecurityError:'当前浏览器策略禁止内置模型所需的本机能力。'
};
async function acquire(){
  if(release)return;
  if(!navigator.locks?.request)throw Error('无法使用浏览器的跨标签页锁，已暂停内置模型。');
  await new Promise((resolve,reject)=>{
    navigator.locks.request('mtm-embedded-4b',{ifAvailable:true},async lock=>{
      if(!lock)return reject(Error('另一标签页正在使用内置模型。请先在该页卸载模型或关闭该页。'));
      await new Promise(done=>{release=done;resolve()});
    }).catch(reject);
  });
}
function failure(error,phase){
  // Never forward native errors, blobs or prompt text to UI or logs.
  const text=error?.message||'';
  return llm?.failure || (/grammar|schema/i.test(text)?'结构约束无效':
    /context (?:size|length|window)|exceed.*context/i.test(text)?'输入超出上下文窗口':
    /memory|alloc/i.test(text)?'内存分配失败':
    /worker|thread|sharedarraybuffer/i.test(text)?'线程或 Worker 不可用':
    /未报告 GPU/.test(text)?'未报告实际卸载层数':
    /device lost/i.test(text)?'设备断开':/WebGPU/i.test(text)?'WebGPU 后端不可用':
    phase+'失败，运行库未提供可验证的原因');
}
function failed(plan,reason){
  const label=plan.layerTarget?'GPU '+plan.layerTarget+' 层':'CPU '+plan.threads+' 线程';
  failures.push(label+' · '+reason);
  if(plan.layerTarget && /设备断开|后端不可用|未报告|驱动/.test(reason))
    plans=plans.filter(p=>!p.layerTarget);
}
async function load(setup){
  while(plans.length){
    const plan=plans.shift(),gpu=plan.layerTarget>0;
    if(!gpu&&caps.gpu&&failures.length)event('cpu');
    event('initialize',{gpu,metrics:disk,threads:plan.threads});
    const start=performance.now();
    llm=new Inference();
    try{
      const device=await llm.open(blob,plan,gpu);
      checkPlacement(selected,device);
      const threadReason=device.threads!==plan.threads?'运行库未启用请求的线程数':
        !gpu&&device.threads<caps.threads?'多线程后端不可用，已回退单线程':caps.threadReason;
      const fallback=[caps.gpuReason,...failures,threadReason].filter(Boolean).join(' / ');
      loaded={...disk,...device,selectedMode:selected.mode,selectedThreads:selected.threads,
        selectedLayers:selected.layers,plannedThreads:caps.threads,cpuOnly:!device.layers,preferGPU:caps.preferGPU,threadReason,
        gpuFallback:selected.mode==='hybrid'&&!device.layers,gpuReduced:gpu&&device.layers<(selected.layers||caps.layerTarget),
        fallbackReason:fallback,threadFallback:device.threads!==(selected.threads||caps.threads)||caps.pressureLimited===true,
        priorAttempts:failures.length};
      metrics=loaded;
      event('ready',{metrics,caps});
      return;
    }catch(e){
      if(/模型设备不一致|模型实际设备/.test(e.message)){
        await llm.close().catch(()=>{});llm=null;
        throw e;
      }
      failed(plan,failure(e,'初始化'));
      await llm.close().catch(()=>{});
      llm=null;
    }finally{
      setup.initializationMs+=Math.round(performance.now()-start);
    }
  }
  throw Error('WASM 模型未能初始化。'+failures.join(' / '));
}
function report(stage,bytes){event(stage,{bytes,total:model.size})}
async function releaseModel(){
  const previous=llm;
  llm=null;loaded={};metrics={};pendingSetup=null;plans=[];failures=[];selected=null;
  await previous?.close();
}
async function weights(setup,offline){
  await acquire();
  if(blob)return;
  const result=offline ? await localWeights(report) :
    await getWeights(report,need=>new Promise(resolve=>{consent=resolve;event('authorize',{need,total:model.size})}));
  blob=result.blob;
  disk=result.metrics;
  setup.cacheCheckMs=disk.verifyMs;
  setup.downloadElapsedMs=disk.downloadMs;
}
async function ensure(config,setup){
  if(llm?.device && samePolicy(config,selected)){
    checkPlacement(config,llm.device);
    return;
  }
  if(benchCaps)throw Error('模型检测配置已变化，已停止本组。');
  await releaseModel();
  setup.resident=false;
  selected=config;
  event('probe');
  caps=configure(await detect(config.mode==='hybrid'),config);
  requireDevice(caps);
  const stopObserving=observeLoad(caps,config.threads>0);
  try{await weights(setup,false)}finally{stopObserving()}
  event('capabilities',{caps});
  plans=plansFor(caps);
  await load(setup);
}
async function startSeries(config){
  await releaseModel();
  // One lock, one verified file. No model is shared between benchmark trials.
  const hybrid=config.mode==='hybrid';
  const available=await detect(hybrid);
  requireDevice(available);
  const setup=newSetup();
  await weights(setup,true);
  benchCaps=available;
  return {available,verifyMs:setup.cacheCheckMs};
}
async function startTrial(config){
  if(!benchCaps)throw Error('模型检测会话已结束，请重新检测。');
  await releaseModel();
  selected=config;
  caps=configure(benchCaps,config);
  if(caps.threads!==config.threads || (caps.preferGPU&&!caps.gpu))
    return {error:'本机无法执行此配置',recoverable:true};
  plans=plansFor(caps,{strict:true});
  const setup=newSetup();
  try{
    await load(setup);
    if(loaded.threads!==config.threads || (!!loaded.layers)!==caps.preferGPU || loaded.gpuReduced)
      throw Error('实际设备与测试配置不符');
    return {metrics:loaded};
  }catch(error){
    await releaseModel();
    return {error:error.message,recoverable:true};
  }
}
async function run(job){
  if(job.op==='clear'||job.op==='unload'){
    if(job.op==='clear')await acquire();
    try{
      await llm?.close();
      llm=null;blob=null;
      if(job.op==='unload')return {unloaded:true};
      await clearCache();
      return {cleared:true};
    }finally{release?.();release=null}
  }
  const config=policy(job.devicePolicy);
  if(job.op==='benchStart')return startSeries(config);
  if(job.op==='benchTrial')return startTrial(config);
  if(job.op==='inspect'){
    if(llm?.device && !samePolicy(config,selected))await releaseModel();
    return {bytes:await cacheSize(),caps:llm?.device?caps:configure(await detect(false),config),
      metrics,resident:!!llm?.device};
  }
  if(Boolean(benchCaps)!==Boolean(job.benchmark))throw Error('模型检测状态不一致，请重新检测。');
  if(!['prepare','infer','lengths'].includes(job.op))throw Error('本机模型请求无效。');
  const setup=job.op==='infer'&&pendingSetup?pendingSetup:newSetup();
  pendingSetup=null;
  await ensure(config,setup);
  if(job.op==='prepare')return {metrics,...setup};
  const previousAttempts=[];
  const finish=result=>{
    if(result.stats){
      // Start from immutable load facts, never carry usage over from an older job.
      result.stats={...loaded,...result.stats,...setup,
        attempts:previousAttempts.length+Number(result.stats.attempted),
        ...(previousAttempts.length?{previousAttempts}:{})};
      if(result.stats.attempted)metrics=result.stats;
      if(!result.error||result.recoverable)event('ready',{metrics,error:result.cancelled?'':result.error});
    }
    return result;
  };
  const signal=controller.signal;
  const onStart=device=>event('analyzing',{device});
  while(llm){
    try{
      const result=await llm.execute(job,{signal,onStart});
      if(job.op==='lengths'){
        pendingSetup=setup;
        Object.assign(result,setup);
      }
      return finish(result);
    }catch(e){
      const stats=e.stats;
      if(signal.aborted)return finish({error:'已取消本机任务',cancelled:true,stats,recoverable:!llm.lost});
      const plan={layerTarget:llm.device.layers,threads:llm.device.threads};
      const reason=failure(e,'推理');
      if(/结构约束|上下文窗口/.test(reason)&&!llm.lost)
        return finish({error:'本机模型'+reason+'。',stats,recoverable:true});
      failed(plan,reason);
      // A malformed response or prompt cannot benefit from reloading 2.5 GB.
      // Allow one re-dispatch, on CPU, only for a confirmed hardware fault.
      const hardware=llm.lost||/内存分配失败|线程或 Worker|设备断开|WebGPU/.test(reason);
      if(benchCaps||!hardware||previousAttempts.length||(!plan.layerTarget&&plan.threads===1)||stats?.executed)
        return finish({error:'本机模型执行失败。'+failures.join(' / '),stats});
      plans=plans.filter(p=>!p.layerTarget);
      if(!plans.length)return finish({error:'本机模型执行失败。'+failures.join(' / '),stats});
      await llm.close().catch(()=>{});
      llm=null;
      try{await load(setup)}catch(error){return {error:error.message,
        stats:stats&&{...stats,...setup,attempts:Number(stats.attempted)}}}
      if(stats?.attempted)previousAttempts.push({...stats,error:reason});
    }
  }
}
self.onmessage=async ({data})=>{
  if('consent' in data){consent?.(data.consent);consent=null;return}
  if(data.cancel){controller?.abort();return}
  if(active)return;
  active=true;
  controller=new AbortController();
  try{self.postMessage({result:await run(data)})}
  catch(e){
    const error=safeErrors[e.name]||(/^(模型|资源|当前|浏览器|下载|WASM|已暂缓|缓存|本机|无法使用|另一标签页)/.test(e.message)?e.message:'本机缓存或推理环境不可用，请检查站点存储权限。');
    self.postMessage({result:{error}});
  }finally{active=false;controller=null}
};

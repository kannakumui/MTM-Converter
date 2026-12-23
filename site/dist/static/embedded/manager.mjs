// The existing Pyodide Worker owns the only model-worker handle in this tab.
import {policy,samePolicy,checkPlacement} from './config.mjs';
let residentPolicy,worker,pending,idle,budget,ready=false,idleMinutes=10,idleDeadline=0;
const minutes=n=>n*60000;
const state=(stage,fields={})=>self.postMessage({modelState:{stage,...fields}});
const cancelledMessage='已取消本机任务';
function watchdog(ms){
  clearTimeout(budget);
  if(ms)budget=setTimeout(()=>stop('内置模型在限定时间内未返回，已释放计算资源。'),ms);
}
function dispose(){
  clearTimeout(budget);clearTimeout(idle);
  worker?.terminate();worker=null;residentPolicy=null;ready=false;idleDeadline=0;
}
function stop(error,cancelled=false){
  const call=pending;pending=null;
  dispose();
  if(call){
    const result={error,cancelled};
    if(call.op==='infer'){
      // If the worker was blocked, elapsed wall time and the dispatch count
      // are the only available evidence. Never reuse earlier token counters.
      result.stats={...call.device,attempted:call.attempts>0,attempts:call.attempts,
        executed:false,backend:'尚未验证',ms:Math.round(performance.now()-call.start)};
    }
    call.resolve(result);
  }
  state(error&&!cancelled?'fallback':'idle',{error});
}
function armIdle(inspect){
  // Reading diagnostics or checking availability must not keep a multi-GB
  // model resident forever. Renew only on use or explicit preparation.
  if(!inspect||!idleDeadline)idleDeadline=performance.now()+minutes(idleMinutes);
  idle=setTimeout(()=>stop(),Math.max(0,idleDeadline-performance.now()));
}
export function hasWorker(){return !!worker}
export function cancel(){
  if(!pending||pending.cancelling)return;
  if(!pending.benchmark&&ready&&pending.op==='infer'&&pending.attempts){
    // wllama checks abortSignal between native calls and frees the slot.
    // Bound the wait for a long prefill or an unresponsive native worker.
    pending.cancelling=true;
    clearTimeout(budget);
    budget=setTimeout(()=>stop(cancelledMessage,true),750);
    try{worker.postMessage({cancel:true});return}catch{/* terminate below */}
  }
  stop(cancelledMessage,true);
}
export function consent(value){if(pending)worker?.postMessage({consent:value})}
function receive(data){
  if(!pending)return;
  if(data.event){
    if(pending.cancelling)return;
    const e=data.event;
    if(e.stage==='ready'||e.stage==='analyzing'){
      try{checkPlacement(pending.config,e.device||e.metrics)}
      catch(error){stop(error.message);return}
      ready=true;
    }
    if(e.stage==='initialize')ready=false;
    if(e.caps)idleMinutes=e.caps.ram&&e.caps.ram<=4?5:10;
    if(e.stage==='authorize')watchdog(0);
    else if(e.stage==='analyzing'){
      pending.attempts++;
      pending.device=e.device;
      watchdog(minutes(pending.benchmark?4:16));
    }
    else if(e.stage==='initialize'||e.stage==='cpu')watchdog(minutes(3));
    else if(['verify','download'].includes(e.stage))watchdog(105000);
    if(e.stage==='authorize'&&pending.benchmark){stop('检测只读取本机模型，已停止下载。');return}
    if(!pending.benchmark&&e.stage!=='authorize')state(e.stage,e);
    pending.progress?.(e);
    return;
  }
  if(!data.result)return stop('内置模型 Worker 返回了无效的响应。');
  const call=pending;pending=null;
  clearTimeout(budget);
  let result=data.result;
  if(result.stats?.executed){
    try{checkPlacement(call.config,result.stats)}
    catch(error){dispose();state('fallback',{error:error.message});call.resolve({error:error.message});return}
  }
  if(call.cancelling){
    // A completion already in transit when the user clicked cancel must not
    // be accepted as analysis. Keep any actual counters it did return.
    result={cancelled:true,error:cancelledMessage,stats:result.stats,
      recoverable:ready&&(!result.error||result.recoverable)};
  }
  if((result.error&&!result.recoverable)||call.op==='clear'||call.op==='unload'){
    dispose();
    if(call.op!=='inspect')state(result.error&&!result.cancelled?'fallback':'idle',{error:result.error,cleared:result.cleared});
  }else if(call.benchmark){
    // The series owns the file and web lock until the final unload.
    armIdle(false);
  }else if(!ready)dispose();
  else{
    if(call.cancelling)state('ready');
    armIdle(call.op==='inspect');
  }
  call.resolve(result);
}
export async function handle(job,progress,settings,benchmark=false){
  if(pending)return {error:'内置模型正在执行另一项任务。'};
  if(ready&&idleDeadline&&performance.now()>=idleDeadline)stop();
  const config=policy(settings);
  if(worker && !benchmark && job.op!=='unload' && !samePolicy(config,residentPolicy))stop();
  if(job.op==='unload'&&!worker){stop();return {unloaded:true}}
  clearTimeout(idle);
  return new Promise(resolve=>{
    pending={resolve,progress,config,benchmark,op:job.op,start:performance.now(),attempts:0};
    try{
      if(!worker){
        const w=worker=new Worker(new URL('./model.worker.mjs?v=191',import.meta.url),{type:'module',name:'MTM Qwen 4B'});
        w.onmessage=({data})=>{if(worker===w)receive(data)};
        w.onmessageerror=()=>{if(worker===w)stop('内置模型 Worker 消息读取失败。')};
        w.onerror=()=>{if(worker===w)stop('内置模型 Worker 启动或运行失败，请核对浏览器兼容性、内存和站点策略。')};
      }
      watchdog(job.op==='unload'?3000:minutes(2));
      residentPolicy=config;
      worker.postMessage({...job,devicePolicy:config,benchmark});
    }catch{stop('浏览器无法启动独立模型 Worker。')}
  });
}

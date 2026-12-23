import {policy,threadLimit} from './config.mjs';

// This routine runs inside the serial engine Worker, not in the UI. It never
// accepts user text, transmits results or changes the user's active worksheet.
export function candidates(input,caps){
  const base=policy(input);
  const limit=threadLimit(caps);
  const list=[];
  const add=(mode,threads)=>list.push({...base,mode,threads,layers:0});
  const cpu=limit===1?[1]:[2,4,8];
  if(base.threads && !cpu.includes(base.threads))cpu.push(base.threads);
  for(const n of cpu.sort((a,b)=>a-b))if(n<=limit)add('cpu',n);
  if(base.mode==='hybrid' && caps.gpu && caps.preferGPU){
    const hybrid=limit===1?[1]:[2,4,6,8];
    if(base.threads===1 && limit>1)hybrid.unshift(1);
    for(const n of hybrid)if(n<=limit)add('hybrid',n);
  }
  return list;
}
const measured=n=>Number.isFinite(n)&&n>0;
export function assess(config,report,elapsedMs){
  const t=report?.runtime||{};
  const row={config,elapsedMs:Math.round(elapsedMs),threads:t.threads,layers:t.layers,
    prefillMs:t.prefillMs,decodeMs:t.decodeMs,initMs:t.initMs,input:t.inputTokens,
    output:t.outputTokens,reused:t.reusedTokens,segments:report?.segments,
    events:report?.events,rows:report?.rows};
  if(t.threads!==config.threads || (t.layers>0)!==(config.mode==='hybrid') ||
     !Number.isInteger(t.layers) || t.gpuFallback || t.threadFallback ||
     (t.threads>1 && !t.multi) || t.attempts!==1)
    return {...row,error:'未按指定设备执行'};
  if(!report.complete || !t.executed || t.truncated || t.finishReason!=='stop')
    return {...row,error:'动作或编码未完整返回'};
  if(![t.inputTokens,t.outputTokens,t.prefillMs,t.decodeMs,elapsedMs].every(measured) ||
      t.reusedTokens!==0 || t.computedTokens!==t.inputTokens)
    return {...row,error:'统计缺失或缓存条件不同'};
  return row;
}
export function selectBest(results){
  const valid=results.filter(r=>!r.error);
  if(!valid.length)return null;
  // Use end-to-end wall time after loading, with prefill + decode to break a tie.
  return valid.sort((a,b)=>a.elapsedMs-b.elapsedMs ||
    (a.prefillMs+a.decodeMs)-(b.prefillMs+b.decodeMs) || a.threads-b.threads)[0].config;
}
export async function benchmark(input,{invoke,measure,notify,cancelled,sessionOpen}){
  const begin=performance.now(),results=[];
  const base=policy(input);
  const aborted=()=>({cancelled:true});
  notify({phase:'verify'});
  const start=await invoke('benchStart',base);
  if(cancelled())return aborted();
  if(!start.available)return {error:start.error||'无法检测本机设备，请稍后重试。'};
  const c=start.available;
  const schedule=candidates(base,c);
  const reason=base.mode==='hybrid'&&!c.gpu?(c.gpuReason||'本机无法使用 WebGPU'):'';
  let inputCount,restarted=false,verifyMs=start.verifyMs;
  for(const [i,config] of schedule.entries()){
    if(cancelled())return aborted();
    // A worker terminated after a device fault no longer holds a verified
    // file. Recover once for the NEXT distinct plan. Never retry the failed
    // trial or allow a silent CPU fallback to count as a successful GPU run.
    if(i && !sessionOpen()){
      if(!restarted){
        restarted=true;
        notify({phase:'verify'});
        const resumed=await invoke('benchStart',base);
        if(cancelled())return aborted();
        if(resumed.available)verifyMs+=resumed.verifyMs;
      }
      if(!sessionOpen()){
        for(const remaining of schedule.slice(i))
          results.push({config:remaining,error:'检测进程中断，未执行此配置'});
        break;
      }
    }
    const detail={index:i+1,total:schedule.length,config};
    notify({...detail,phase:'load'});
    const ready=await invoke('benchTrial',config);
    if(cancelled())return aborted();
    if(ready.error){
      results.push({config,error:ready.error});
      if(!ready.recoverable && sessionOpen())break;
      continue;
    }
    notify({...detail,phase:'measure'});
    const now=performance.now();
    const report=await measure();
    if(cancelled())return aborted();
    const row=assess(config,report,performance.now()-now);
    if(!row.error){
      inputCount??=row.input;
      if(row.input!==inputCount)row.error='输入长度不一致';
    }
    results.push(row);
    notify({...detail,phase:'checked',result:row});
  }
  const winner=selectBest(results);
  return {winner,results,reason,verifyMs,timeMs:Math.round(performance.now()-begin),
    timestamp:Date.now(),...(winner?{}:{error:'没有配置通过完整性检查，已保留原设置。请查看检测结果。'})};
}

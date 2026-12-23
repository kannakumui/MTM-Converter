import {compileGrammar} from './grammar.mjs';
import {reflectionGrammar} from './reflection.mjs';
// Runs in a dedicated worker. Only verified, disk-backed blobs enter wllama.
import {Wllama} from '../../runtime/embedded/wllama.mjs';
import {contextSize} from './device.mjs?v=191';
const path=new URL('../../runtime/embedded/wllama.wasm', import.meta.url).href;
const tokenCount=n=>Number.isSafeInteger(n)&&n>=0?n:undefined;
const duration=n=>Number.isFinite(n)&&n>=0?n:undefined;
const escapeSpecial=text=>text.replaceAll('<|','\\u003c|');

// The pinned server counts the whole prompt in usage and just the evaluated
// suffix in timings.prompt_n. Do not infer hits from matching pieces of text.
function counters(reply){
  const t=reply?.timings||{},usage=reply?.usage||{};
  const reused=tokenCount(t.cache_n)??tokenCount(usage.prompt_tokens_details?.cached_tokens);
  const evaluated=tokenCount(t.prompt_n);
  const input=tokenCount(usage.prompt_tokens)??tokenCount(reused+evaluated);
  const output=tokenCount(usage.completion_tokens)??tokenCount(t.predicted_n);
  const computed=evaluated??tokenCount(input-reused);
  const choice=reply?.choices?.[0];
  return {
    executed:!!choice?.message?.content||evaluated>0||output>0,
    tokens:reply?.usage,inputTokens:input,outputTokens:output,
    reusedTokens:reused,computedTokens:computed,
    prefillMs:duration(t.prompt_ms),decodeMs:duration(t.predicted_ms),
    finishReason:choice?.finish_reason,truncated:choice?.finish_reason==='length'
  };
}

// Tokenizing small lines one by one previously required a nested-worker
// round trip per unique line. Only use a separator that the loaded Qwen
// tokenizer actually reports as EOG. It exists solely for token counting,
// never in a chat prompt. Any special-looking text stays on literal parsing.
async function countLines(llm,lines,signal){
  const unique=[...new Set(lines)],counts=new Map();
  for(let start=0;start<unique.length;){
    signal?.throwIfAborted();
    let end=start+1,size=unique[start].length;
    while(end<unique.length && (size+=unique[end].length)<16384 && end-start<256)end++;
    const group=unique.slice(start,end);
    start=end;
    if(group.length>1 && group.every(s=>s&&!s.includes('<'))){
      const ids=await llm.tokenize(group.join('<|im_end|>'),{parseSpecial:true});
      let last=0;
      const sizes=[];
      for(let i=0;i<ids.length;i++){
        if(llm.isTokenEOG(ids[i])){
          sizes.push(i-last);
          last=i+1;
        }
      }
      sizes.push(ids.length-last);
      if(sizes.length===group.length && sizes.every(n=>n>0)){
        group.forEach((line,i)=>counts.set(line,sizes[i]));
        continue;
      }
    }
    for(const line of group){
      signal?.throwIfAborted();
      counts.set(line,(await llm.tokenize(escapeSpecial(line),{parseSpecial:false})).length);
    }
  }
  return lines.map(line=>counts.get(line));
}

export class Inference {
  constructor(){this.busy=false;}
  async open(blob,caps,gpu){
    if(this.llm)throw Error('已有模型实例');
    let layers=0,weightMiB,poolThreads,nativeThreads;
    const start=performance.now();
    // Consume only device evidence. Never print prompts or native model logs.
    const inspect=(...items)=>{
      for(const s of items) if(typeof s==='string'){
        const m=s.match(/offloaded (\d+)\/\d+ layers to GPU/i);
        if(m)layers=Number(m[1]);
        const pool=s.match(/^Multithread enabled: true, pthreadPoolSize: (\d+)$/);
        if(pool)poolThreads=Number(pool[1]);
        const team=s.match(/llama threadpool init, n_threads = (\d+)/);
        if(team)nativeThreads=Number(team[1]);
        const mem=s.match(/WebGPU\S*\s+model buffer size\s*=\s*([\d.]+)\s*MiB/i);
        if(mem)weightMiB=Number(mem[1]);
        // wllama catches cancellation failures internally and only logs them.
        // An unconfirmed slot must not be reused for a subsequent conversion.
        if(s==='Failed to cancel request')this.failure='运行库未确认释放当前任务';
        if(/out of memory|allocation failed|failed to allocate/i.test(s))this.failure='内存分配失败';
        if(gpu && /device lost|device was lost|GPUDeviceLost/i.test(s))this.failure='GPU 设备断开';
        if(gpu && /ggml_webgpu.*(?:Device error|failed to get)/i.test(s))this.failure='WebGPU 驱动或设备错误';
        if(this.failure)this.lost=true;
      }
    };
    this.lost=false;this.failure='';
    const llm=this.llm=new Wllama({default:path},{
      cacheManager:{}, // OPFS and integrity checks belong to the application.
      logger:{debug:inspect,log:inspect,warn:inspect,error:inspect}
    });
    llm.setCompat(null); // no runtime CDN or secondary model
    const threads=caps.threads||1;
    const requestedLayers=gpu===true && caps.preferGPU===true ? caps.layerTarget : 0;
    if(gpu && (!requestedLayers || !llm.isSupportWebGPU()))throw Error('wllama 无可用的 WebGPU 后端');
    const batch=caps.batch||128;
    const capacity=Math.min(contextSize,caps.capacity||contextSize);
    // One CPU micro-batch can cover 128 prefill tokens on typical hardware.
    // Keep the smaller graph for shared GPU, single-thread or limited memory.
    const ubatch=Math.min(batch,!gpu && threads>1 && !(caps.ram>0&&caps.ram<=4)?128:64);
    await llm.loadModel([blob],{
      n_gpu_layers:requestedLayers,token_embd_on_gpu:false,
      n_threads:threads,n_parallel:1,rpc_workers:0,n_ctx:capacity,n_ctx_checkpoints:0,
      // Keep the single resident slot. Permit exact prefix reuse only. A long
      // request must stop at the context boundary, never evict its instructions.
      cache_idle_slots:false,n_cache_reuse:0,ctx_shift:false,
      // The first real input performs the first evaluation. Skip a separate
      // synthetic warm-up and keep the exact-prefix slot across requests.
      n_batch:batch,n_ubatch:ubatch,warmup:false,seed:1
    });
    const info=llm.getLoadedContextInfo();
    if(info.metadata['general.architecture']!=='qwen3' || info.metadata['general.version']!=='2507')
      throw Error('权重元数据与内置模型不符');
    if(this.lost)throw Error(this.failure);
    if(!gpu && (layers || weightMiB>0))throw Error('模型设备不一致，CPU 模式拒绝 GPU 权重');
    if(gpu && !layers)throw Error('运行库未报告 GPU 层已加载');
    this.capacity=info.n_ctx||capacity;
    this.device={backend:'尚未推理',layers,requestedLayers,threads:llm.getNumThreads(),
      runtimeVersion:Wllama.getLibllamaVersion(),nativeThreads,
      multi:llm.isMultithread(),requestedThreads:threads,poolThreads,weightMiB,
      batch:info.n_batch,ubatch:info.n_ubatch,contextSize:this.capacity,executed:false,
      initMs:Math.round(performance.now()-start)};
    return this.device;
  }
  async execute(job,{signal,onStart}={}){
    if(this.busy)throw Error('当前已有推理任务');
    if(this.lost)throw Error('推理设备已断开');
    if(!this.device)throw Error('模型未加载');
    this.busy=true;
    const start=performance.now();
    let attempted=false,reply;
    const stats=()=>{
      const values=counters(reply);
      return {...this.device,...values,attempted,attempts:Number(attempted),ms:Math.round(performance.now()-start),
        backend:values.executed?(this.device.layers?'WebGPU':'WASM / CPU'):'尚未验证'};
    };
    try{
      if(job.op==='lengths'){
        const counts=await countLines(this.llm,job.lines,signal);
        const {threads,batch,layers}=this.device;
        return {counts,capacity:this.capacity,threads,batch,backend:layers?'WebGPU':'WASM / CPU'};
      }
      if(job.op!=='infer')throw Error('无效的推理请求');
      const system=escapeSpecial(job.system);
      const user=escapeSpecial(job.text??JSON.stringify(job.data));
      // Conservative headroom for the model's chat template and end marker.
      // This estimate is used only for admission, never for usage reporting.
      const size=(await this.llm.tokenize(system+'\n'+user,{parseSpecial:false})).length;
      const budget=this.capacity-size-48;
      const reserve=tokenCount(job.reserveTokens)||Math.max(1,job.effort||1)*48+90;
      if(budget<reserve)return {error:'原文和必要上下文超出内置模型窗口，已保留完整原文，请按工序分段。',
        stats:stats(),recoverable:true};
      const grammar=job.grammar??(job.task==='reflection'?reflectionGrammar(job.options):compileGrammar(job.schema,job.hints));
      if(typeof grammar!=='string'||!grammar.trim())return {error:'内置模型缺少有效的结构约束。',stats:stats(),recoverable:true};
      signal?.throwIfAborted();
      onStart?.(this.device);
      attempted=true;
      reply=await this.llm.createChatCompletion({
        messages:[{role:'system',content:system},{role:'user',content:user}],
        temperature:0,cache_prompt:true,max_tokens:budget,grammar,abortSignal:signal
      });
      if(this.lost)throw Error('推理设备已断开');
      signal?.throwIfAborted();
      if(!reply?.choices?.[0]?.message)return {error:'内置模型未返回可读取的响应。',stats:stats(),recoverable:true};
      // Preserve finish_reason and any complete items for the evidence audit,
      // even if generation reached a limit. No automatic semantic retry here.
      return {reply:{choices:reply.choices,usage:reply.usage},stats:stats()};
    }catch(error){
      if(job.op==='infer')error.stats=stats();
      throw error;
    }finally{this.busy=false}
  }
  async close(){
    const llm=this.llm;
    this.llm=this.device=null;
    await llm?.exit();
  }
}

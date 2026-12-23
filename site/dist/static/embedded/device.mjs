// The verified Q4_K_M has 36 repeating blocks. Largest repeating weight
// (ffn_down) is 20,428,800 bytes, largest whole block 63,888,384 bytes.
// Keep tied embedding/output (319,065,600 bytes) on host. Adapter limits
// describe individual allocations, not available shared video memory.
const MiB=1024**2;
export const contextSize=3072;
function check(bytes){
  try{return WebAssembly.validate(new Uint8Array(bytes))}catch{return false}
}
function canShare(){
  if(typeof SharedArrayBuffer!=='function'||typeof MessageChannel!=='function')return false;
  let ports;
  try{
    ports=new MessageChannel();
    ports.port1.postMessage(new SharedArrayBuffer(4));
    return true;
  }catch{return false}
  finally{ports?.port1.close();ports?.port2.close()}
}
function sharedWasm(){
  try{
    const mem=new WebAssembly.Memory({initial:1,maximum:1,shared:true});
    return mem.buffer instanceof SharedArrayBuffer;
  }catch{return false}
}
// A CPU pressure sample is optional. Observe only during the existing cache
// read, never delay startup for a reading or rebuild a warm model for it.
export function observeLoad(caps,explicit=false){
  let observer,pressure;
  if(caps.threads>1 && typeof PressureObserver==='function'){
    try{
      observer=new PressureObserver(entries=>{pressure=entries.at(-1)?.state});
      observer.observe('cpu').catch(()=>{});
    }catch{/* Unsupported or denied by the site's permissions policy. */}
  }
  return ()=>{
    observer?.disconnect();
    if(!pressure)return;
    caps.pressure=pressure;
    // An explicit or measured count wins over normal load fluctuations.
    if(explicit && pressure!=='critical')return;
    const limit={fair:3,serious:2,critical:1}[pressure];
    if(limit && limit<caps.threads){
      caps.threads=limit;
      caps.pressureLimited=true;
      if(limit<=2)caps.batch=64;
      caps.threadReason='启动时 CPU 负载较高，已限制线程数';
    }
  };
}
function plan(c){
  const budget=c.ram?Math.min(2816,c.ram*1024*0.32):1280;
  // Conservative headroom for browser/shared memory and non-layer graph buffers.
  const scratch=192*MiB+c.batch*9728*4*12;
  const perLayer=63888384+contextSize*8*128*2*2;
  const maxLayers=Math.floor((budget*MiB-scratch)/perLayer);
  c.layerTarget=Math.max(0,Math.min(36,maxLayers));
  c.estimatedMiB=Math.ceil((c.layerTarget*perLayer+scratch)/MiB);
}
export async function detect(preferGPU=false){
  const wasm=check([0,97,115,109,1,0,0,0]);
  const simd=check([0,97,115,109,1,0,0,0,1,5,1,96,0,1,123,3,2,1,0,10,10,1,8,0,65,0,253,15,253,98,11]);
  const relaxed=check([0,97,115,109,1,0,0,0,1,5,1,96,0,1,123,3,2,1,0,10,15,1,13,0,65,0,253,15,65,0,253,15,253,128,2,11]);
  const isolated=globalThis.crossOriginIsolated===true,sab=typeof SharedArrayBuffer==='function';
  const worker=typeof Worker==='function',share=canShare();
  const wasmThreads=check([0,97,115,109,1,0,0,0,1,4,1,96,0,0,3,2,1,0,5,4,1,3,1,1,10,11,1,9,0,65,0,254,16,2,0,26,11]);
  const shared=share && wasmThreads && sharedWasm();
  const threaded=isolated && shared && worker;
  const logical=navigator.hardwareConcurrency||0,ram=navigator.deviceMemory||0;
  const limited=ram>0&&ram<=4;
  const threads=threaded?Math.max(1,Math.min(limited?2:4,Math.floor(logical/2))):1;
  const c={wasm,simd,relaxed,jspi:!!globalThis.WebAssembly?.Suspending,threaded,
    logical,ram,worker,isolated,sab,share,wasmThreads,shared,threads,
    threadReason:!isolated?'页面未跨源隔离':!sab?'无 SharedArrayBuffer':!share?'共享内存无法传给 Worker':
      !worker?'无 Worker':!wasmThreads?'WASM 原子指令不可用':!shared?'WASM 共享内存不可用':
      !logical?'浏览器未报告可用并发度':threads===1?'保留系统余量后仅可用单线程':limited?'低内存设备限制线程数':'',
    preferGPU,webgpu:!!navigator.gpu,adapter:false,device:false,gpu:false,
    batch:limited?64:128,capacity:limited?2304:contextSize,
    storage:!!(navigator.storage?.getDirectory && navigator.storage?.estimate && globalThis.crypto?.subtle)};
  if(c.storage){
    try{
      const {quota,usage}=await navigator.storage.estimate();
      if(Number.isFinite(quota-usage))c.available=quota-usage;
    }catch{/* A quota estimate is not required to read an existing cache. */}
  }
  // No adapter request, device allocation or GPU warm-up on the CPU path.
  if(preferGPU!==true)return c;
  if(!c.webgpu)return {...c,gpuReason:'当前浏览器或策略未提供 WebGPU API'};
  if(!c.jspi)return {...c,gpuReason:'缺少此版 wllama WebGPU 所需的 WASM JSPI'};
  if(!c.relaxed||!c.simd)return {...c,gpuReason:'缺少 WASM SIMD 支持'};
  let device,buffer,step='申请适配器';
  try{
    const a=await navigator.gpu.requestAdapter();
    if(!a)return {...c,gpuReason:'未取得 WebGPU 适配器'};
    c.adapter=true;
    c.adapterName=[a.info?.vendor,a.info?.architecture,a.info?.description].filter(Boolean).join(' · ');
    c.f16=a.features.has('shader-f16');
    c.maxBuffer=a.limits.maxBufferSize;
    c.maxBinding=a.limits.maxStorageBufferBindingSize;
    if(a.info?.isFallbackAdapter||a.isFallbackAdapter)return {...c,gpuReason:'仅检测到软件适配器'};
    if(Math.min(c.maxBuffer,c.maxBinding)<20428800)return {...c,gpuReason:'单个权重张量超出设备绑定上限'};
    step='创建设备';
    device=await a.requestDevice({requiredFeatures:c.f16?['shader-f16']:[],
      requiredLimits:{maxBufferSize:c.maxBuffer,maxStorageBufferBindingSize:c.maxBinding}});
    c.device=true;
    step='分配权重缓冲区';
    device.pushErrorScope('out-of-memory');
    device.pushErrorScope('validation');
    buffer=device.createBuffer({size:20428800,usage:GPUBufferUsage.STORAGE|GPUBufferUsage.COPY_DST});
    const validation=await device.popErrorScope(),oom=await device.popErrorScope();
    c.allocated=!(validation||oom);
    if(!c.allocated)return {...c,gpuReason:oom?'GPU 试分配内存不足':'GPU 存储缓冲区验证失败'};
    plan(c);
    if(!c.layerTarget)c.gpuReason='共享内存预算不足';
    else c.gpu=true;
  }catch(e){
    c.gpuReason=step+'失败'+(e.name?'（'+e.name+'）':'');
  }finally{buffer?.destroy();device?.destroy()}
  return c;
}
export function requireDevice(c){
  if(!c.wasm || !c.simd || !c.relaxed)throw Error('当前浏览器缺少内置模型需要的 WASM SIMD 能力，请使用新版 Chrome 或 Edge。');
  if(!c.worker)throw Error('浏览器未提供运行模型所需的 Worker。');
  if(!c.storage)throw Error('浏览器未提供私有文件存储或安全校验能力。请使用支持 OPFS 的 HTTPS 页面。');
  if(!globalThis.navigator.locks)throw Error('无法使用浏览器的跨标签页锁，已暂停内置模型。');
}

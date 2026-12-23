// Only this device-local record can request hybrid inference. Never read a
// workbook, sync payload, a legacy GPU toggle or an inferred navigator flag.
export const schema='mtm-device/1.9.1';
export const threadOptions=[0,1,2,4,6,8];
export function policy(input){
  const valid=input?.schema===schema && threadOptions.includes(input.threads) &&
    ['cpu','hybrid'].includes(input.mode) && Number.isInteger(input.layers) &&
    input.layers>=0 && input.layers<=36;
  const hybrid=valid && input.mode==='hybrid';
  return {schema,mode:hybrid?'hybrid':'cpu',threads:valid?input.threads:0,
    layers:hybrid?input.layers:0};
}
export function samePolicy(a,b){
  return a?.schema===schema && b?.schema===schema &&
    a.mode===b.mode && a.threads===b.threads && a.layers===b.layers;
}
export function threadLimit(caps){
  if(!caps.threaded || !caps.logical)return 1;
  return Math.min(caps.logical,8,caps.ram>0&&caps.ram<=2?2:8);
}
export function configure(caps,input){
  const config=policy(input), c={...caps};
  const limit=threadLimit(c);
  if(config.threads){
    c.threads=Math.min(config.threads,limit);
    c.threadReason=c.threads===config.threads?'':limit===1&&caps.threadReason?
      caps.threadReason:'本机并发或内存限制，已降低线程数';
  }
  c.preferGPU=config.mode==='hybrid';
  // An adapter capability is not an authorization to place any layers on it.
  c.gpu=c.preferGPU && caps.preferGPU===true && caps.gpu===true && caps.layerTarget>0;
  if(!c.gpu)c.layerTarget=0;
  else if(config.layers){
    c.layerTarget=Math.min(config.layers,caps.layerTarget);
    if(c.layerTarget<config.layers)c.gpuReason='显卡可用内存预算较小，已降低层数';
  }
  return c;
}
export function plansFor(caps,{strict=false}={}){
  const cpu={...caps,gpu:false,layerTarget:0};
  const plans=[];
  if(caps.preferGPU && caps.gpu && caps.layerTarget>0){
    plans.push({...caps});
    if(!strict && caps.layerTarget>=6)
      plans.push({...caps,layerTarget:Math.floor(caps.layerTarget/2),batch:64});
  }
  if(!strict || !caps.preferGPU)plans.push(cpu);
  if(!strict && caps.threads>1)plans.push({...cpu,threads:1,batch:64});
  return plans;
}
export function checkPlacement(config,device){
  if(!device||!Number.isInteger(device.layers)||device.layers<0||
     (config.mode!=='hybrid' && (device.layers!==0 || device.requestedLayers!==0))||
     !Number.isInteger(device.requestedLayers) || device.layers>device.requestedLayers ||
    device.requestedLayers>(config.layers||36))
    throw Error('模型实际设备与配置冲突，已停止。请刷新页面后重试。');
}

// Keep only the counters for this dispatch. A preview can include a large
// worksheet, so never retain the event object after rendering its status.
export function liveProgress(){
  let seen=0,planned=0,rawCount=0,failed=0,batches=0,completed=0,previewed=false;
  function show(p){
    if(p.stage==='preview'){
      rawCount=p.total;
      planned=p.pendingIds?.length||0;
      previewed=!!p.sheet?.rows?.length;
    }else if(p.stage==='embedded'){
      seen=p.processed;
      planned=p.total;
      failed=p.failedIds?.length||0;
    }
    if(p.modelTotal)planned=p.modelTotal;
    if(p.batchTotal){
      batches=p.batchTotal;
      completed=p.batchDone??0;
    }
    if(!['preview','embedded','loading','model'].includes(p.stage)
      && !(p.stage==='validation'&&p.phase===3))return null;

    const info=p.event||{};
    const step=info.stage||p.stage;
    const name={
      preview:previewed?'已生成初步候选':'初步解析完成',
      probe:'检测本机设备',authorize:'等待下载确认',capabilities:'准备模型',
      verify:'校验模型缓存',download:'下载并校验模型',initialize:'初始化模型',
      cpu:'切换至 CPU',ready:info.error?'本批分析异常':'模型已就绪',
      analyzing:'模型推理中',validation:'核对动作证据',
      model:p.batchTotal?'准备分析当前批次':'准备本地推理',
      embedded:failed?'部分片段待复核':'核验分析结果'
    }[step]||'准备本地 AI';

    const meta=[batches?'已处理 '+completed+' / '+batches+' 批':'',
      planned?'模型片段 '+seen+' / '+planned:rawCount?'原文 '+rawCount+' 段':'',
      failed?failed+' 段待复核':''].filter(Boolean).join(' · ');
    let detail='',range;
    if(['verify','download'].includes(step)&&info.total>0&&info.bytes>=0&&info.bytes<=info.total){
      detail=(info.bytes/1e9).toFixed(2)+' / '+(info.total/1e9).toFixed(2)+' GB · '+Math.floor(100*info.bytes/info.total)+'%';
      range=[info.bytes,info.total,detail];
    }else if(step==='initialize'){
      detail=[info.gpu?'WebGPU':'CPU',info.threads?info.threads+' 线程':''].filter(Boolean).join(' · ');
    }else if(step==='analyzing'){
      const device=info.device;
      detail=[device?.layers>0?'WebGPU '+device.layers+' 层':device?.layers===0?'CPU':'',
        device?.threads?device.threads+' 线程':'',previewed?'下方为初步候选':''].filter(Boolean).join(' · ');
    }else if(['embedded','validation'].includes(step)&&planned>0&&seen>0){
      range=[seen,planned,'已处理 '+seen+' / '+planned+' 个模型片段'];
    }
    // Never give a previous batch's fraction to an ongoing token generation.
    return {name,detail:info.error||detail,meta,range};
  }
  return {show};
}

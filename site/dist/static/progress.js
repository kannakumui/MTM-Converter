import {liveProgress} from './embedded/live.js';
import { $ } from './common.js';

export const stageNames={
  baseline:'本地基准分析',comparison:'模型方案独立审核',read:'读取原文',terms:'检索工业术语',cases:'检索已审核案例',retrieval:'检索专业边界',
  events:'提取语义事件',objects:'追踪物料状态',units:'拆分与合并',rules:'执行计码规则',
  model:'AI 首轮请求',review:'局部复核请求',parse:'解析模型响应',fusion:'事实融合及状态推理',combine:'规则融合与最终复算',
  validation:'校验证据与参数',audit:'独立审核',details:'生成动作明细',timing:'计算工时',render:'呈现结果'
};

const modeNames={local:'快速转换',embedded:'本地 AI',hybrid:'外部 AI · 按需',ai:'外部 AI · 全量'};
function update(el,text){
  if(el.textContent!==text)el.textContent=text;
}
function stageInfo(p){
  const waiting=p.stage==='model'||p.stage==='review';
  const name=p.error?'本批请求异常':p.stage==='model'?'等待模型响应':
    p.stage==='review'?'等待模型复核':stageNames[p.stage]||'正在转换';
  const batches=p.batchTotal?'已处理 '+(p.batchDone??0)+' / '+p.batchTotal+' 批':'';
  const actions=p.actionsTotal?'已处理 '+(p.actions??0)+' / '+p.actionsTotal+' 个动作':
    p.actions?'已处理 '+p.actions+' 个动作':'';
  const units=p.stage==='rules'&&p.unitTotal?'已审核 '+p.units+' / '+p.unitTotal+' 行':'';
  const segments=p.total?'原文 '+p.total+' 段':'';
  const meta=[batches,actions,units,segments].filter(Boolean).join(' · ');
  let range;
  if(!waiting){
    if(units)range=[p.units,p.unitTotal,units];
    else if(p.batchTotal&&p.batchDone<p.batchTotal)range=[p.batchDone,p.batchTotal,batches];
    else if(p.actionsTotal&&p.actions<p.actionsTotal)range=[p.actions,p.actionsTotal,actions];
    else if(p.total&&p.processed<p.total)range=[p.processed,p.total,'已处理 '+p.processed+' / '+p.total+' 段'];
  }
  return {name,detail:waiting&&!p.error?p.detail||'':'',meta,range};
}
function showRange(bar,range){
  if(range&&Number.isFinite(range[0])&&range[0]>=0&&range[1]>0&&range[0]<=range[1]){
    if(bar.max!==range[1])bar.max=range[1];
    if(!bar.hasAttribute('value')||bar.value!==range[0])bar.value=range[0];
    bar.setAttribute('aria-valuetext',range[2]);
  }else if(bar.hasAttribute('value')){
    bar.removeAttribute('value');
    bar.removeAttribute('aria-valuetext');
  }
}

export function resetProgress(){
  $('model-help').hidden=true;
  $('conversion-progress').hidden=true;
  $('progress-error').hidden=true;
  $('progress-log').hidden=true;
  $('retry').hidden=true;
}
export function startProgress(controller,mode){
  const {signal}=controller;
  const live=mode==='embedded'?liveProgress():null;
  const section=$('conversion-progress'),bar=$('progress-track'),error=$('progress-error');
  const cancel=$('progress-cancel'),history=$('progress-log'),time=$('progress-clock');
  const heading=$('progress-stage'),details=$('progress-detail'),meta=$('progress-meta');
  const source=modeNames[mode]||'转换';
  const start=performance.now();
  // Wall time is the only time-based indicator; no timer drives the bar.
  const clock=(final=false)=>{
    if(final||(!document.hidden&&!section.closest('[hidden]')))
      update(time,'已用 '+((performance.now()-start)/1000).toFixed(1)+' 秒');
  };
  resetProgress();
  section.dataset.state='running';
  section.hidden=bar.hidden=false;
  history.open=false;
  history.lastElementChild.textContent='';
  cancel.disabled=cancel.hidden=false;
  cancel.onclick=()=>controller.abort();
  clock(true);
  const timer=setInterval(clock,500);
  let ended=false;
  const log=new Set();
  function record(keys){
    const count=log.size;
    for(const key of keys)if(stageNames[key])log.add(stageNames[key]);
    if(log.size!==count){
      history.lastElementChild.textContent=[...log].join('、');
      history.hidden=false;
    }
  }
  function focusResults(){
    const title=$('result-heading');
    if(!title.closest('[hidden]'))title.focus({preventScroll:true});
  }
  function stopping(){
    if(document.activeElement===cancel)focusResults();
    cancel.disabled=true;
    update(heading,'正在取消');
    update(details,'停止未完成的处理');
    showRange(bar,null);
    error.hidden=true;
  }
  function show(p){
    if(ended||signal.aborted)return;
    const info=live?.show(p)||stageInfo(p);
    update(heading,source+' · '+info.name);
    update(details,info.detail);
    update(meta,info.meta);
    record(p.finished||[]);
    showRange(bar,p.error?null:info.range);
    if(p.error){update(error,p.error);error.hidden=false}
  }

  signal.addEventListener('abort',stopping,{once:true});
  show({stage:'read'});
  return {
    show,
    finish(d,problem){
      if(ended)return;
      ended=true;
      signal.removeEventListener('abort',stopping);
      clearInterval(timer);
      clock(true);
      const failed=d?.failedIds?.length||0;
      const stopped=signal.aborted||d?.cancelled;
      const partial=failed||d?.fallback||d?.partialFallback||d?.success===false||d?.status?.includes('AI 分析部分成功');
      const outcome=stopped?'cancelled':problem?'failed':partial?'partial':'done';
      section.dataset.state=outcome;
      const restoreFocus=document.activeElement===cancel;
      bar.hidden=cancel.hidden=true;
      cancel.onclick=null;
      if(!stopped&&!problem)record(['render']);
      const result=stopped?'已取消':problem?'转换中断':partial?'部分完成':d?.status==='部分语义待复核'?d.status:'转换完成';
      update(heading,result);
      update(details,stopped||problem?'':failed?failed+' 段未完成':d?.cached?'复用上次结果':'');
      update(meta,[source,Number.isInteger(d?.callCount)?'模型调用 '+d.callCount+' 次':''].filter(Boolean).join(' · '));
      // A successful conversion is summarized by the workbar. Failures and
      // cancellation survive page changes until the next input or action.
      section.hidden=outcome==='done';
      if(restoreFocus)queueMicrotask(focusResults);
      const reason=problem||(partial&&(d?.batches?.find(b=>b.error)?.error||(!error.hidden&&error.textContent)));
      error.hidden=stopped||!reason;
      if(reason&&!stopped)update(error,reason);
      $('retry').hidden=!!(stopped||problem||!failed||d?.localRetry||d?.mode==='recode');
      $('retry').textContent='仅重试 '+failed+' 段';
    }
  };
}
